import re
import time
import json
import requests
import streamlit as st
from pathlib import Path

COMFY_URL = "http://127.0.0.1:8188"
OUTPUT_ROOT = Path("D:/AI_Studios/ComfyUI_Batch_GUI/outputs")

# Point these to your exported ComfyUI API-format workflow JSONs
TEMPLATES = {
    "T2I": {
        "sdxl_checkpoint": "workflows/t2i_sdxl_api.json",
        "z_image_turbo":   "workflows/t2i_zimage_api.json",
    },
    "I2I": {
        "sdxl_checkpoint": "workflows/i2i_sdxl_api.json",
    },
    "I2V": {
        "wan22_gguf":      "workflows/wan22_i2v_api.json",
    },
}

def fetch_models(folder: str) -> list[str]:
    try:
        r = requests.get(f"{COMFY_URL}/models/{folder}", timeout=5)
        return sorted(r.json()) if r.ok else []
    except Exception:
        return []

def detect_family(model_name: str) -> str:
    n = model_name.lower()
    if "wan" in n:
        return "wan22_gguf"
    if "z_image" in n or "z-image" in n:
        return "z_image_turbo"
    return "sdxl_checkpoint"

def model_prefix_slug(model_name: str) -> str:
    stem = Path(model_name).stem.lower()
    stem = re.sub(r"(_v\d+|_fp\d+|_q\d+_[a-z0-9_]+|_e\d+m\d+|_lightning|_gguf)", "", stem)
    stem = re.sub(r"[^a-z0-9]+", "_", stem).strip("_")
    return stem or "model"

def build_model_filename(model_name: str, task: str, index: int, seed: int, ext: str) -> str:
    prefix = model_prefix_slug(model_name)
    clean_ext = ext.lstrip(".").lower()
    return f"{prefix}_{task.lower()}_{index:02d}_seed{seed}.{clean_ext}"

def free_vram():
    try:
        requests.post(
            f"{COMFY_URL}/free",
            json={"unload_models": True, "free_memory": True},
            timeout=5,
        )
    except Exception:
        pass

def upload_image(uploaded_file) -> str | None:
    if not uploaded_file:
        return None
    files = {"image": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type or "image/png")}
    r = requests.post(f"{COMFY_URL}/upload/image", files=files, data={"overwrite": "true"}, timeout=15)
    r.raise_for_status()
    return r.json()["name"]

def patch_workflow(template_path: str, model_name: str, prompt: str, negative: str, seed: int, input_img: str | None) -> dict:
    wf = json.loads(Path(template_path).read_text(encoding="utf-8"))
    for node in wf.values():
        ctype = node.get("class_type", "")
        inputs = node.get("inputs", {})
        if ctype == "CheckpointLoaderSimple" and "ckpt_name" in inputs:
            inputs["ckpt_name"] = model_name
        elif ctype in ("UnetLoaderGGUF", "UNETLoader") and "unet_name" in inputs:
            inputs["unet_name"] = model_name
        elif ctype == "LoadImage" and input_img:
            inputs["image"] = input_img
        elif ctype in ("KSampler", "SamplerCustom") and "seed" in inputs:
            inputs["seed"] = seed
        elif ctype == "CLIPTextEncode" and "text" in inputs:
            title = node.get("_meta", {}).get("title", "").lower()
            inputs["text"] = negative if "neg" in title else prompt
    return wf

def wait_for_outputs(prompt_id: str, timeout_s: int = 600) -> list[dict]:
    start = time.time()
    while time.time() - start < timeout_s:
        r = requests.get(f"{COMFY_URL}/history/{prompt_id}", timeout=5)
        if r.ok and prompt_id in r.json():
            entry = r.json()[prompt_id]
            outs = []
            for node_out in entry.get("outputs", {}).values():
                for key in ("images", "gifs", "videos"):
                    for item in node_out.get(key, []):
                        outs.append({"kind": key, **item})
            return outs
        time.sleep(1.5)
    raise TimeoutError(f"Timed out waiting for ComfyUI job {prompt_id}")

def get_media_bytes(item: dict) -> bytes:
    params = {
        "filename": item["filename"],
        "subfolder": item.get("subfolder", ""),
        "type": item.get("type", "output"),
    }
    r = requests.get(f"{COMFY_URL}/view", params=params, timeout=30)
    r.raise_for_status()
    return r.content

def render_multi_model_tab():
    st.subheader("1-to-Many Model Compare")

    task = st.radio("Task", ["T2I", "I2I", "I2V"], horizontal=True)

    col_a, col_b = st.columns([3, 1])
    with col_b:
        if st.button("Refresh Models"):
            st.session_state.pop("all_models_cache", None)

    if "all_models_cache" not in st.session_state:
        ckpts = fetch_models("checkpoints")
        diffs = fetch_models("diffusion_models") + fetch_models("unet")
        st.session_state["all_models_cache"] = sorted(set(ckpts + diffs))

    available = [
        m for m in st.session_state["all_models_cache"]
        if detect_family(m) in TEMPLATES.get(task, {})
    ]

    with col_a:
        selected_models = st.multiselect(
            "Select models to run (in order)",
            options=available,
            default=available[:2],
        )

    prompt = st.text_area("Prompt (shared across all selected models)", height=100)
    negative = st.text_input("Negative Prompt", value="blurry, watermark, low contrast, extra limbs")
    seed = st.number_input("Seed (lock for fair comparison)", value=42, step=1)

    uploaded = None
    if task in ("I2I", "I2V"):
        uploaded = st.file_uploader("Upload input image", type=["png", "jpg", "jpeg", "webp"])

    if st.button("Run All Selected Models", type="primary", disabled=not (selected_models and prompt)):
        input_name = upload_image(uploaded) if uploaded else None
        results = []
        progress = st.progress(0.0)
        run_id = time.strftime("%Y%m%d_%H%M%S")
        save_dir = OUTPUT_ROOT / run_id
        save_dir.mkdir(parents=True, exist_ok=True)
        meta_records = []

        for idx, model_name in enumerate(selected_models):
            fam = detect_family(model_name)
            tpl = TEMPLATES[task][fam]
            if not Path(tpl).exists():
                st.error(f"Missing workflow template: `{tpl}` for `{model_name}`")
                continue

            st.write(f"**Running ({idx+1}/{len(selected_models)}):** `{model_name}` (`{fam}`)")
            free_vram()
            t0 = time.time()
            wf = patch_workflow(tpl, model_name, prompt, negative, int(seed), input_name)
            res = requests.post(f"{COMFY_URL}/prompt", json={"prompt": wf}, timeout=15)
            res.raise_for_status()
            pid = res.json()["prompt_id"]

            outs = wait_for_outputs(pid)
            elapsed = round(time.time() - t0, 1)
            results.append((model_name, elapsed, outs))
            progress.progress((idx + 1) / len(selected_models))

        st.divider()
        if results:
            cols = st.columns(max(1, min(len(results), 3)))
            for i, (m_name, sec, outs) in enumerate(results):
                with cols[i % len(cols)]:
                    st.caption(f"**{m_name}** — {sec}s")
                    for item_idx, item in enumerate(outs, start=1):
                        data = get_media_bytes(item)
                        ext = Path(item["filename"]).suffix.lstrip(".") or "png"
                        out_name = build_model_filename(m_name, task, item_idx, int(seed), ext)
                        (save_dir / out_name).write_bytes(data)
                        meta_records.append({
                            "file": out_name,
                            "model": m_name,
                            "task": task,
                            "seed": int(seed),
                            "seconds": sec,
                            "prompt": prompt,
                            "negative": negative,
                        })
                        st.write(f"`{out_name}`")
                        if ext in ("mp4", "webm"):
                            st.video(data)
                        else:
                            st.image(data, use_container_width=True)
                        st.download_button(
                            label=f"Download {out_name}",
                            data=data,
                            file_name=out_name,
                            mime="video/mp4" if ext == "mp4" else f"image/{'jpeg' if ext in ('jpg','jpeg') else ext}",
                            key=f"dl_{i}_{item_idx}_{out_name}",
                        )
            (save_dir / "metadata.json").write_text(json.dumps(meta_records, indent=2), encoding="utf-8")
            st.success(f"Saved all outputs and metadata.json to `{save_dir}`")