import json
import re
import time
from pathlib import Path
import gradio as gr
import requests

COMFY_URL = "http://127.0.0.1:8188"
OUTPUT_ROOT = Path("D:/AI_Studios/ComfyUI_Batch_GUI/outputs")
WF_DIR = Path("D:/AI_Studios/ComfyUI_Batch_GUI/workflows")

TEMPLATES = {
    "T2I": {
        "sdxl_checkpoint": WF_DIR / "t2i_sdxl_api.json",
        "z_image_turbo":   WF_DIR / "03_t2i_z_image_turbo_api.json",
        "wan_ti2v":        WF_DIR / "wan2_2_ti2v_5b_api.json",
    },
    "I2I": {
        "sdxl_checkpoint": WF_DIR / "i2i_sdxl_api.json",
        "z_image_turbo":   WF_DIR / "03_t2i_z_image_turbo_api.json",
    },
    "I2V": {
        "wan22_gguf":      WF_DIR / "04_i2v_wan22_5b_gguf_api.json",
        "wan_ti2v":        WF_DIR / "wan2_2_ti2v_5b_api.json",
        "wan_i2v":         WF_DIR / "wan22_i2v_api.json",
    },
}

def fetch_models(api_url: str) -> list[str]:
    base = (api_url or COMFY_URL).rstrip("/")
    names = []
    for folder in ("checkpoints", "diffusion_models", "unet", "loras"):
        try:
            r = requests.get(f"{base}/models/{folder}", timeout=5)
            if r.ok and isinstance(r.json(), list):
                for item in r.json():
                    if folder == "loras" and "wan" not in item.lower() and "z_image" not in item.lower():
                        continue
                    names.append(item)
        except Exception:
            pass
    return sorted(set(names))

def detect_family(model_name: str) -> str:
    n = model_name.lower()
    if "ti2v" in n:
        return "wan_ti2v"
    if "i2v" in n and n.endswith(".gguf"):
        return "wan22_gguf"
    if "wan" in n:
        return "wan_i2v"
    if "z_image" in n or "z-image" in n or "z_turbo" in n:
        return "z_image_turbo"
    return "sdxl_checkpoint"

def resolve_template(task: str, model_name: str) -> Path | None:
    fam = detect_family(model_name)
    task_map = TEMPLATES.get(task, {})
    candidates = [
        task_map.get(fam),
        WF_DIR / "wan22_i2v_api.json" if task == "I2V" else None,
        WF_DIR / "wan2_2_ti2v_5b_api.json" if task == "I2V" else None,
        WF_DIR / "04_i2v_wan22_5b_gguf_api.json" if task == "I2V" else None,
        WF_DIR / "03_t2i_z_image_turbo_api.json" if task == "T2I" else None,
        WF_DIR / "t2i_sdxl_api.json" if task == "T2I" else None,
    ]
    for p in candidates:
        if p and p.exists():
            return p
    return None

def model_prefix_slug(model_name: str) -> str:
    stem = Path(model_name).stem.lower()
    stem = re.sub(r"(_v\d+|_fp\d+|_q\d+_[a-z0-9_]+|_e\d+m\d+|_lightning|_gguf)", "", stem)
    stem = re.sub(r"[^a-z0-9]+", "_", stem).strip("_")
    return stem or "model"

def build_model_filename(model_name: str, task: str, index: int, seed: int, ext: str) -> str:
    prefix = model_prefix_slug(model_name)
    clean_ext = ext.lstrip(".").lower()
    return f"{prefix}_{task.lower()}_{index:02d}_seed{seed}.{clean_ext}"

def free_vram(base: str):
    try:
        requests.post(f"{base}/free", json={"unload_models": True, "free_memory": True}, timeout=5)
    except Exception:
        pass

def upload_image(base: str, img_path: str | None) -> str | None:
    if not img_path:
        return None
    p = Path(img_path)
    if not p.exists():
        return None
    with p.open("rb") as fh:
        r = requests.post(f"{base}/upload/image", files={"image": (p.name, fh, "image/png")}, data={"overwrite": "true"}, timeout=20)
    r.raise_for_status()
    return r.json()["name"]

def patch_workflow(tpl_path: Path, model_name: str, prompt: str, negative: str, seed: int, input_img: str | None) -> dict:
    wf = json.loads(tpl_path.read_text(encoding="utf-8"))
    for node in wf.values():
        ctype = node.get("class_type", "")
        inputs = node.get("inputs", {})
        if ctype == "CheckpointLoaderSimple" and "ckpt_name" in inputs:
            inputs["ckpt_name"] = model_name
        elif ctype in ("UnetLoaderGGUF", "UNETLoader") and "unet_name" in inputs:
            inputs["unet_name"] = model_name
        elif ctype == "LoadImage" and input_img:
            inputs["image"] = input_img
        elif ctype in ("KSampler", "SamplerCustom", "KSamplerAdvanced") and "seed" in inputs:
            inputs["seed"] = int(seed)
        elif ctype in ("KSampler", "SamplerCustom", "KSamplerAdvanced") and "noise_seed" in inputs:
            inputs["noise_seed"] = int(seed)
        elif ctype == "CLIPTextEncode" and "text" in inputs:
            title = node.get("_meta", {}).get("title", "").lower()
            inputs["text"] = negative if "neg" in title else prompt
    return wf

def wait_for_outputs(base: str, prompt_id: str, timeout_s: int = 600) -> list[dict]:
    start = time.time()
    while time.time() - start < timeout_s:
        r = requests.get(f"{base}/history/{prompt_id}", timeout=5)
        if r.ok and prompt_id in r.json():
            entry = r.json()[prompt_id]
            outs = []
            for node_out in entry.get("outputs", {}).values():
                for key in ("images", "gifs", "videos"):
                    for item in node_out.get(key, []):
                        outs.append({"kind": key, **item})
            return outs
        time.sleep(1.5)
    raise TimeoutError(f"Timed out waiting for job {prompt_id}")


def fetch_gguf_models(api_url: str) -> list[str]:
    base = (api_url or COMFY_URL).rstrip("/")
    try:
        r = requests.get(f"{base}/object_info/UnetLoaderGGUF", timeout=5)
        if r.ok:
            choices = r.json().get("UnetLoaderGGUF", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
            if isinstance(choices, list):
                return choices
    except Exception:
        pass
    return []
def refresh_choices(api_url: str, task: str, show_all: bool = True):
    all_models = fetch_models(api_url) + fetch_gguf_models(api_url)
    if show_all:
        models = all_models
    else:
        models = [m for m in all_models if detect_family(m) in TEMPLATES.get(task, {})]
    return gr.CheckboxGroup(choices=models, value=[])

def run_multi_model(api_url, task, selected_models, prompt, negative, seed, input_image):
    if not selected_models:
        return [], None, "Select at least one model."
    if not (prompt or "").strip():
        return [], None, "Enter a prompt first."

    base = (api_url or COMFY_URL).rstrip("/")
    uploaded_name = upload_image(base, input_image) if task in ("I2I", "I2V") else None

    run_dir = OUTPUT_ROOT / time.strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)

    gallery_files = []
    meta = []
    logs = []

    for idx, model_name in enumerate(selected_models, start=1):
        tpl = resolve_template(task, model_name)
        if not tpl:
            logs.append(f"[{idx}/{len(selected_models)}] SKIP {model_name}: no matching workflow JSON in {WF_DIR}")
            continue
        free_vram(base)
        t0 = time.time()
        wf = patch_workflow(tpl, model_name, prompt, negative, int(seed), uploaded_name)
        res = requests.post(f"{base}/prompt", json={"prompt": wf}, timeout=20)
        res.raise_for_status()
        pid = res.json()["prompt_id"]
        outs = wait_for_outputs(base, pid)
        sec = round(time.time() - t0, 1)

        for item_idx, item in enumerate(outs, start=1):
            params = {"filename": item["filename"], "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")}
            data = requests.get(f"{base}/view", params=params, timeout=30).content
            ext = Path(item["filename"]).suffix.lstrip(".") or "png"
            out_name = build_model_filename(model_name, task, item_idx, int(seed), ext)
            out_path = run_dir / out_name
            out_path.write_bytes(data)
            gallery_files.append(str(out_path))
            meta.append({"file": out_name, "model": model_name, "template": tpl.name, "task": task, "seed": int(seed), "seconds": sec, "prompt": prompt})
        logs.append(f"[{idx}/{len(selected_models)}] OK {model_name} via {tpl.name} ({sec}s, {len(outs)} file(s))")

    (run_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    first_video = next((f for f in gallery_files if f.lower().endswith((".mp4", ".webm"))), None)
    return gallery_files, first_video, "\n".join(logs) + f"\nSaved to: {run_dir}"

def build_multi_model_tab(default_api_url: str = COMFY_URL):
    with gr.Tab("5. 1-to-Many Model Compare"):
        api_url = gr.Textbox(label="ComfyUI API URL", value=default_api_url)
        task = gr.Radio(["T2I", "I2I", "I2V"], value="T2I", label="Task")
        show_all = gr.Checkbox(label="Show all models (do not hide by task filter)", value=True)
        refresh_btn = gr.Button("Refresh Models from ComfyUI")
        model_box = gr.CheckboxGroup(choices=[], label="Select Multiple Models (1 Prompt -> Many Models)")
        prompt = gr.Textbox(label="Shared Prompt", lines=3)
        negative = gr.Textbox(label="Negative Prompt", value="blurry, watermark, low contrast, extra limbs")
        seed = gr.Number(label="Seed (locked for comparison)", value=42, precision=0)
        input_img = gr.Image(label="Input Image (for I2I / I2V)", type="filepath")
        run_btn = gr.Button("Run All Selected Models", variant="primary")
        gallery = gr.Gallery(label="Model-Prefixed Outputs", columns=3)
        video_out = gr.Video(label="Latest Video Output (if I2V)")
        log_box = gr.Textbox(label="Run Log", lines=8)

        refresh_btn.click(refresh_choices, inputs=[api_url, task, show_all], outputs=[model_box])
        task.change(refresh_choices, inputs=[api_url, task, show_all], outputs=[model_box])
        run_btn.click(
            run_multi_model,
            inputs=[api_url, task, model_box, prompt, negative, seed, input_img],
            outputs=[gallery, video_out, log_box],
        )