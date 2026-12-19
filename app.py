import ref_helper
import json
import random
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any
import gradio as gr
import requests

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_ROOT = BASE_DIR / "outputs"
CHAR_DIR = BASE_DIR / "characters"
OUTPUT_ROOT.mkdir(exist_ok=True)
CHAR_DIR.mkdir(exist_ok=True)

WORKFLOW_DIR = BASE_DIR / "workflows"
WORKFLOW_DIR.mkdir(exist_ok=True)

def _list_workflows() -> list[str]:
    return sorted(str(f) for f in WORKFLOW_DIR.glob("*.json"))

def _refresh_workflows():
    items = _list_workflows()
    return gr.Dropdown(choices=items, value=items[0] if items else "")



def _list_characters() -> list[str]:
    return sorted(p.name for p in CHAR_DIR.iterdir() if p.is_dir())


def _save_character(name: str, traits: str, image_file) -> tuple[str, list[str], Any]:
    clean_name = "".join(c for c in name.strip() if c.isalnum() or c in ("_", "-", " ")).strip()
    if not clean_name:
        raise gr.Error("Enter a character name first.")
    cdir = CHAR_DIR / clean_name
    cdir.mkdir(parents=True, exist_ok=True)

    meta = {"name": clean_name, "traits": traits.strip()}
    (cdir / "character.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    saved_images = []
    if image_file is not None:
        files = image_file if isinstance(image_file, list) else [image_file]
        for idx, f in enumerate(files, start=1):
            src = Path(f)
            dest = cdir / f"ref_{int(time.time())}_{idx}{src.suffix}"
            shutil.copy2(src, dest)
            saved_images.append(str(dest))

    all_chars = _list_characters()
    gallery_imgs = sorted(str(p) for p in cdir.glob("ref_*.*"))
    return (
        f"Saved character '{clean_name}' ({len(gallery_imgs)} reference image(s)).",
        gallery_imgs,
        gr.CheckboxGroup(choices=all_chars, value=[clean_name]),
    )


def _load_character_gallery(selected_chars: list[str]) -> tuple[list[str], str]:
    imgs = []
    combined_traits = []
    for cname in selected_chars or []:
        cdir = CHAR_DIR / cname
        if not cdir.exists():
            continue
        meta_path = cdir / "character.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("traits"):
                combined_traits.append(f"[{cname}]: {meta['traits']}")
        imgs.extend(sorted(str(p) for p in cdir.glob("ref_*.*")))
    return imgs, "\n".join(combined_traits)


def _load_workflow(json_path: str) -> dict[str, Any]:
    path = Path(json_path.strip().strip('"'))
    if not path.exists():
        raise gr.Error(f"Workflow JSON not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "prompt" in data and isinstance(data["prompt"], dict):
        return data["prompt"]
    return data


def _find_text_nodes(workflow: dict[str, Any]) -> list[str]:
    matches = []
    for node_id, node in workflow.items():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        if any(k in inputs and isinstance(inputs[k], str) for k in ("text", "prompt", "string")):
            matches.append(f"{node_id} ({node.get('class_type', 'Node')})")
    return matches


def _inject_prompt_and_seed(workflow: dict[str, Any], prompt_text: str, node_id_override: str, seed: int) -> dict[str, Any]:
    wf = json.loads(json.dumps(workflow))
    target_id = node_id_override.split(" ")[0].strip() if node_id_override else ""
    injected_text = False
    for nid, node in wf.items():
        if not isinstance(node, dict):
            continue
        inputs = node.setdefault("inputs", {})
        if target_id and nid == target_id:
            for key in ("text", "prompt", "string"):
                if key in inputs:
                    inputs[key] = prompt_text
                    injected_text = True
                    break
        elif not target_id and not injected_text:
            cls = str(node.get("class_type", "")).lower()
            if "clip" in cls or "text" in cls:
                for key in ("text", "prompt", "string"):
                    if key in inputs and isinstance(inputs[key], str):
                        inputs[key] = prompt_text
                        injected_text = True
                        break
        for seed_key in ("seed", "noise_seed"):
            if seed_key in inputs and isinstance(inputs[seed_key], (int, float)):
                inputs[seed_key] = seed
    if not injected_text:
        raise gr.Error("Could not auto-detect a text prompt node. Enter the exact Node ID in 'Text Node ID'.")
    return wf


def _free_vram(server_url: str, unload_models: bool) -> None:
    try:
        requests.post(
            f"{server_url.rstrip('/')}/free",
            json={"unload_models": unload_models, "free_memory": True},
            timeout=15,
        )
    except Exception:
        pass


def _submit_and_wait(server_url: str, workflow: dict[str, Any], client_id: str, timeout_sec: int = 900) -> dict[str, Any]:
    base = server_url.rstrip("/")
    resp = requests.post(f"{base}/prompt", json={"prompt": workflow, "client_id": client_id}, timeout=30)
    resp.raise_for_status()
    prompt_id = resp.json()["prompt_id"]
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        hist = requests.get(f"{base}/history/{prompt_id}", timeout=15)
        if hist.status_code == 200:
            payload = hist.json()
            if prompt_id in payload:
                entry = payload[prompt_id]
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI error on prompt {prompt_id}: {status}")
                if entry.get("outputs"):
                    return entry
        time.sleep(2.0)
    raise TimeoutError(f"Timed out waiting for ComfyUI prompt {prompt_id}")


def _download_outputs(server_url: str, entry: dict[str, Any], out_dir: Path, prefix: str) -> list[str]:
    base = server_url.rstrip("/")
    saved: list[str] = []
    for _, node_out in entry.get("outputs", {}).items():
        for bucket in ("images", "gifs", "videos"):
            for item in node_out.get(bucket, []):
                filename = item.get("filename")
                if not filename:
                    continue
                r = requests.get(
                    f"{base}/view",
                    params={"filename": filename, "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")},
                    timeout=60,
                )
                r.raise_for_status()
                dest = out_dir / f"{prefix}_{filename}"
                dest.write_bytes(r.content)
                saved.append(str(dest))
    return saved


def run_batch(
    mode: str,
    server_url: str,
    workflow_path: str,
    node_id_override: str,
    selected_chars: list[str],
    prompts_text: str,
    prompt_file,
    base_seed: int,
    flush_between_jobs: bool,
    unload_models_between_jobs: bool,
    cooldown_sec: float,
):
    lines: list[str] = []
    if prompt_file is not None:
        lines.extend(l.strip() for l in Path(prompt_file).read_text(encoding="utf-8").splitlines() if l.strip())
    if prompts_text and prompts_text.strip():
        lines.extend(l.strip() for l in prompts_text.splitlines() if l.strip())
    if not lines:
        raise gr.Error("Paste at least one prompt or upload a .txt file.")

    # Auto-prepend saved character consistency traits to every scene prompt
    _, char_traits = _load_character_gallery(selected_chars)
    base_workflow = _load_workflow(workflow_path)
    run_dir = OUTPUT_ROOT / f"{mode.lower()}_{time.strftime('%Y%m%d_%H%M%S')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    client_id = str(uuid.uuid4())
    collected_files: list[str] = []
    logs: list[str] = []

    for idx, raw_line in enumerate(lines, start=1):
        full_prompt = f"{char_traits} | Scene: {raw_line}" if char_traits else raw_line
        seed = base_seed + idx - 1 if base_seed >= 0 else random.randint(1, 2**31 - 1)
        logs.append(f"[{idx}/{len(lines)}] Queuing ({mode}, seed={seed}): {raw_line[:80]}")
        yield collected_files, "\n".join(logs)
        try:
            wf = _inject_prompt_and_seed(base_workflow, full_prompt, node_id_override, seed)
            entry = _submit_and_wait(server_url, wf, client_id)
            downloaded = _download_outputs(server_url, entry, run_dir, f"{idx:03d}")
            collected_files.extend(downloaded)
            logs.append(f"[{idx}/{len(lines)}] Saved {len(downloaded)} file(s) -> {run_dir}")
        except Exception as exc:
            logs.append(f"[{idx}/{len(lines)}] ERROR: {exc}")

        if flush_between_jobs and idx < len(lines):
            _free_vram(server_url, unload_models=unload_models_between_jobs)
            if cooldown_sec > 0:
                time.sleep(cooldown_sec)
        yield collected_files, "\n".join(logs)


def stitch_story_video(files, sec_per_image: float):
    if not shutil.which("ffmpeg"):
        raise gr.Error("FFmpeg not found on PATH. Install FFmpeg to stitch videos.")
    if not files:
        raise gr.Error("Upload or select images/clips to stitch.")

    file_paths = [Path(f) for f in (files if isinstance(files, list) else [files])]
    out_mp4 = OUTPUT_ROOT / f"story_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
    list_txt = OUTPUT_ROOT / f"concat_{int(time.time())}.txt"

    img_exts = {".png", ".jpg", ".jpeg", ".webp"}
    if all(p.suffix.lower() in img_exts for p in file_paths):
        lines = []
        for p in file_paths:
            safe = str(p).replace("\\", "/")
            lines.append(f"file '{safe}'\nduration {sec_per_image:.2f}")
        lines.append(f"file '{str(file_paths[-1]).replace(chr(92), '/')}'")
        list_txt.write_text("\n".join(lines), encoding="utf-8")
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_txt),
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
            "-r", "30", "-c:v", "libx264", str(out_mp4),
        ]
    else:
        lines = [f"file '{str(p).replace(chr(92), '/')}'" for p in file_paths]
        list_txt.write_text("\n".join(lines), encoding="utf-8")
        cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c", "copy", str(out_mp4)]

    subprocess.run(cmd, check=True)
    return str(out_mp4), f"Stitched {len(file_paths)} file(s) -> {out_mp4}"


def inspect_workflow(workflow_path: str):
    try:
        wf = _load_workflow(workflow_path)
        nodes = _find_text_nodes(wf)
        msg = "Detected text nodes: " + ", ".join(nodes) if nodes else "No obvious text node found; enter Node ID manually."
        return gr.Dropdown(choices=nodes, value=nodes[0] if nodes else ""), msg
    except Exception as exc:
        return gr.Dropdown(choices=[], value=""), f"Error: {exc}"


with gr.Blocks(title="ComfyUI Story & Batch Studio") as demo:
    gr.Markdown("# 🎬 ComfyUI Story & Sequential Batch Studio (VRAM-Safe)")

    with gr.Tab("1. Batch Queue (Image / Video)"):
        with gr.Row():
            with gr.Column(scale=2):
                mode = gr.Radio(["Image", "Video"], value="Image", label="Batch Mode")
                server_url = gr.Textbox(value="http://127.0.0.1:8188", label="ComfyUI API URL")
                with gr.Row():
                    workflow_path = gr.Dropdown(
                        label="Choose Model / Workflow JSON",
                        choices=_list_workflows(),
                        value=(_list_workflows()[0] if _list_workflows() else ""),
                        allow_custom_value=True,
                        scale=4,
                    )
                    refresh_wf_btn = gr.Button("Refresh List", scale=1)
                with gr.Row():
                    inspect_btn = gr.Button("Detect Text Nodes")
                    node_id_override = gr.Dropdown(label="Text Node ID", choices=[], value="", allow_custom_value=True)
                node_status = gr.Textbox(label="Workflow Inspection", interactive=False)

                active_chars = gr.CheckboxGroup(
                    label="Lock Characters for This Story (Auto-injected into every prompt)",
                    choices=_list_characters(),
                )
                prompts_text = gr.Textbox(
                    label="Scene Prompts (one per line)",
                    placeholder="Scene 1: Standing near the misty banyan tree...\nScene 2: Looking up at the golden sky...",
                    lines=7,
                )
                prompt_file = gr.File(label="Or Upload .txt Prompts File", file_types=[".txt"])
                with gr.Row():
                    base_seed = gr.Number(value=-1, precision=0, label="Base Seed (-1 = random)")
                    cooldown_sec = gr.Number(value=1.5, minimum=0, label="Cooldown (sec)")
                with gr.Row():
                    flush_between_jobs = gr.Checkbox(value=True, label="Flush VRAM (/free) after each job")
                    unload_models_between_jobs = gr.Checkbox(value=False, label="Unload models (safest)")
                start_btn = gr.Button("Start Sequential Queue", variant="primary")

            with gr.Column(scale=1):
                gallery = gr.Gallery(label="Completed Outputs", columns=2, height=400)
                log_box = gr.Textbox(label="Queue Progress Log", lines=14, interactive=False)

    with gr.Tab("2. Character Library"):
        gr.Markdown("Save each character once with their reference images and exact visual traits. Reuse them across any story.")
        with gr.Row():
            with gr.Column(scale=1):
                char_name = gr.Textbox(label="Character Name", placeholder="e.g. Jamvanta, Raghav, Dundubhi")
                char_traits = gr.Textbox(
                    label="Locked Appearance & Outfit Traits",
                    placeholder="3D realistic older warrior bear, brown fur, golden armor shoulder pads, calm wise eyes...",
                    lines=4,
                )
                char_images = gr.File(label="Upload Reference Images (Multiple Allowed)", file_count="multiple", file_types=["image"])
                save_char_btn = gr.Button("Save Character to Library", variant="primary")
                char_status = gr.Textbox(label="Status", interactive=False)
            with gr.Column(scale=1):
                char_gallery = gr.Gallery(label="Saved Reference Images", columns=2, height=380)

    with gr.Tab("3. Story Stitcher (Images / Clips -> MP4)"):
        gr.Markdown("Select multiple generated images of the same or multiple characters and stitch them into a single story video.")
        stitch_files = gr.File(label="Select Images or MP4 Clips in Story Order", file_count="multiple")
        sec_per_img = gr.Number(value=3.0, minimum=0.5, label="Seconds per Image (ignored for MP4 clips)")
        stitch_btn = gr.Button("Stitch Story Video (MP4)", variant="primary")
        stitch_output = gr.Video(label="Final Story Video")
        stitch_status = gr.Textbox(label="Stitch Status", interactive=False)

    refresh_wf_btn.click(_refresh_workflows, [], [workflow_path])
    inspect_btn.click(inspect_workflow, [workflow_path], [node_id_override, node_status])
    save_char_btn.click(_save_character, [char_name, char_traits, char_images], [char_status, char_gallery, active_chars])
    start_btn.click(
        run_batch,
        [mode, server_url, workflow_path, node_id_override, active_chars, prompts_text, prompt_file, base_seed, flush_between_jobs, unload_models_between_jobs, cooldown_sec],
        [gallery, log_box],
    )
    stitch_btn.click(stitch_story_video, [stitch_files, sec_per_img], [stitch_output, stitch_status])

    with gr.Tab("4. Image Merger Studio"):
        gr.Markdown("Tick only the fusion stages you want for this image, then preview or send to ComfyUI.")
        with gr.Row():
            m_files = gr.Dropdown(
                label="Select Images (characters)",
                choices=ref_helper.list_character_images(),
                multiselect=True,
                scale=4,
            )
            m_refresh = gr.Button("Refresh", scale=1)

        with gr.Row():
            m_use_rembg = gr.Checkbox(label="1. Background Removal + Feather (rembg 3.12)", value=False)
            m_use_ai_pass = gr.Checkbox(label="2. Low-Denoise AI Fusion Pass (ComfyUI)", value=False)
            m_use_ip = gr.Checkbox(label="3. IP-Adapter Conditioning", value=False)

        with gr.Row():
            m_mode = gr.Radio(
                choices=["Feathered Cutout Composite", "Alpha Blend / Crossfade", "Lighten / Screen"],
                value="Feathered Cutout Composite",
                label="Merge Mode",
            )
            m_alpha = gr.Slider(0.1, 1.0, value=0.55, step=0.05, label="Blend / Feather Strength")
            m_feather = gr.Slider(0, 48, value=12, step=2, label="Edge Feather Radius")

        m_out_name = gr.Textbox(value="fused_ref.png", label="Output Filename")

        with gr.Row():
            m_btn_merge = gr.Button("Merge Preview Only", variant="primary")

        m_preview = gr.Image(label="Result Preview", type="filepath")
        m_status = gr.Textbox(label="Status", interactive=False)

        def _m_refresh():
            return gr.Dropdown(choices=ref_helper.list_character_images())

        def _m_preview_only(files, use_rembg, mode, alpha, feather, out_name):
            if not files:
                return None, "Select at least one image from characters."
            out_name = (out_name or "fused_ref.png").strip()
            if not out_name.lower().endswith(".png"):
                out_name += ".png"
            try:
                path = ref_helper.build_composite(
                    files,
                    use_rembg=use_rembg,
                    mode=mode,
                    alpha=alpha,
                    feather_radius=int(feather),
                    out_name=out_name,
                )
                return str(path), f"Merged -> {path}"
            except Exception as e:
                return None, f"Error: {e}"

        m_refresh.click(_m_refresh, [], [m_files])
        m_btn_merge.click(
            _m_preview_only,
            [m_files, m_use_rembg, m_mode, m_alpha, m_feather, m_out_name],
            [m_preview, m_status],
        )


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1)
    try:
        from install_shortcut import ensure_desktop_shortcut
        ensure_desktop_shortcut()
    except Exception:
        pass

    demo.launch(inbrowser=True, theme=gr.themes.Soft())
