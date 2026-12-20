from gradio_multi_model import build_multi_model_tab
import ref_helper
import copy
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



# --- CRUD_HELPERS_START ---
TRAITS_FILENAME = 'traits'

def _read_traits(name: str) -> str:
    if not name:
        return ""
    tpath = CHAR_DIR / name / TRAITS_FILENAME
    if tpath.exists():
        return tpath.read_text(encoding="utf-8", errors="ignore").strip()
    return ""

def _load_character_for_edit(name: str):
    if not name or not (CHAR_DIR / name).exists():
        return "", [], "Select a saved character to inspect or edit."
    cdir = CHAR_DIR / name
    imgs = sorted(
        str(x) for x in cdir.iterdir()
        if x.is_file() and x.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    return _read_traits(name), imgs, f"Loaded '{name}' ({len(imgs)} reference image(s))."

def _update_character(old_name: str, new_name: str, traits: str, image_files):
    target = (new_name or old_name or "").strip()
    if not target:
        chars = _list_characters()
        return "Enter or select a character name.", [], gr.update(choices=chars, value=None), gr.update(choices=chars)
    clean_old = (old_name or "").strip()
    clean_new = re.sub(r'[<>:"/\\|?*]+', "_", target).strip()
    old_dir = CHAR_DIR / clean_old if clean_old else None
    new_dir = CHAR_DIR / clean_new

    if old_dir and old_dir.exists() and old_dir != new_dir:
        if new_dir.exists():
            shutil.rmtree(new_dir)
        shutil.move(str(old_dir), str(new_dir))
    new_dir.mkdir(parents=True, exist_ok=True)
    (new_dir / TRAITS_FILENAME).write_text((traits or "").strip(), encoding="utf-8")

    if image_files:
        files = image_files if isinstance(image_files, list) else [image_files]
        existing = len(list(new_dir.glob("ref_*")))
        for idx, f in enumerate(files, start=existing + 1):
            src_path = Path(getattr(f, "name", f))
            if src_path.exists():
                shutil.copy2(src_path, new_dir / f"ref_{idx}{src_path.suffix.lower() or '.png'}")

    chars = _list_characters()
    _, imgs, _ = _load_character_for_edit(clean_new)
    return (
        f"Updated '{clean_new}'.",
        imgs,
        gr.update(choices=chars, value=clean_new),
        gr.update(choices=chars),
    )

def _delete_character(name: str, current_locked):
    clean = (name or "").strip()
    if not clean:
        chars = _list_characters()
        return "No character selected to delete.", [], gr.update(choices=chars, value=None), gr.update(choices=chars, value=current_locked or [])
    cdir = CHAR_DIR / clean
    if cdir.exists():
        shutil.rmtree(cdir)
    chars = _list_characters()
    next_val = chars[0] if chars else None
    locked = [c for c in (current_locked or []) if c in chars]
    traits, imgs, _ = _load_character_for_edit(next_val) if next_val else ("", [], "")
    return (
        f"Deleted '{clean}'.",
        imgs,
        gr.update(choices=chars, value=next_val),
        gr.update(choices=chars, value=locked),
    )
# --- CRUD_HELPERS_END ---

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


def _upload_image_to_comfy(server_url: str, img_path: str, overwrite: bool = True) -> str:
    import json, mimetypes, urllib.request, uuid
    if not img_path or not Path(img_path).exists():
        return ""
    path = Path(img_path)
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data = path.read_bytes()
    crlf = b"\r\n"
    header = (
        f"--{boundary}".encode("utf-8") + crlf
        + f'Content-Disposition: form-data; name="image"; filename="{path.name}"'.encode("utf-8") + crlf
        + f"Content-Type: {mime}".encode("utf-8") + crlf + crlf
    )
    mid = (
        crlf + f"--{boundary}".encode("utf-8") + crlf
        + b'Content-Disposition: form-data; name="overwrite"' + crlf + crlf
        + (b"true" if overwrite else b"false") + crlf
        + f"--{boundary}--".encode("utf-8") + crlf
    )
    body = header + data + mid
    url = server_url.rstrip("/") + "/upload/image"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("name") or path.name



def _apply_flf2v_end_frame(workflow: dict, wf_path: str, end_image_path, comfy_url: str):
    """If using wan22_flf2v_2to3s_api.json, upload end_frame and bind it to the End Frame LoadImage node."""
    if not workflow or "flf2v" not in (wf_path or "").lower():
        return workflow
    uploaded_name = None
    if end_image_path:
        uploaded_name = _upload_image_to_comfy(end_image_path, comfy_url)
    target_name = uploaded_name or "end_frame.png"
    for nid, node in workflow.items():
        if isinstance(node, dict) and node.get("class_type") == "LoadImage":
            meta_title = (node.get("_meta") or {}).get("title", "").lower()
            cur_img = str((node.get("inputs") or {}).get("image", "")).lower()
            if "end frame" in meta_title or "end_frame" in cur_img:
                node.setdefault("inputs", {})["image"] = target_name
    return workflow

def _flf2v_prepare_workflow(workflow: dict, wf_path: str, start_image_path, end_image_path, comfy_url: str, seed: int):
    """Upload start/end frames when present, bind FLF2V LoadImage nodes, and coerce seed safely."""
    if not isinstance(workflow, dict):
        return workflow
    safe_seed = int(float(seed)) if seed is not None and str(seed).strip() != "" else 42
    for nid, node in workflow.items():
        if isinstance(node, dict) and node.get("class_type") == "KSampler":
            node.setdefault("inputs", {})["seed"] = safe_seed

    if "flf2v" not in (wf_path or "").lower():
        return workflow

    start_name = _upload_image_to_comfy(start_image_path, comfy_url) if start_image_path else None
    end_name = _upload_image_to_comfy(end_image_path, comfy_url) if end_image_path else None

    load_nodes = [
        (nid, node) for nid, node in workflow.items()
        if isinstance(node, dict) and node.get("class_type") == "LoadImage"
    ]
    for nid, node in load_nodes:
        inp = node.setdefault("inputs", {})
        meta_title = str((node.get("_meta") or {}).get("title", "")).lower()
        cur_img = str(inp.get("image", "")).lower()
        if "end frame" in meta_title or "end_frame" in cur_img:
            if end_name:
                inp["image"] = end_name
        elif start_name:
            inp["image"] = start_name
    return workflow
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
    negative_prompts_text: str = "",
    neg_node_id_override: str = "",
    ref_image=None,
    end_image=None,
):
    try:
        cooldown_sec = float(cooldown_sec) if cooldown_sec not in (None, "") else 1.5
    except (TypeError, ValueError):
        cooldown_sec = 1.5

    try:
        parsed_base_seed = int(base_seed) if base_seed not in (None, "") else -1
    except (TypeError, ValueError):
        parsed_base_seed = -1

    lines: list[str] = []
    if prompt_file is not None:
        lines.extend(l.strip() for l in Path(prompt_file).read_text(encoding="utf-8").splitlines() if l.strip())
    if prompts_text and prompts_text.strip():
        lines.extend(l.strip() for l in prompts_text.splitlines() if l.strip())
    if not lines:
        raise gr.Error("Paste at least one prompt or upload a .txt file.")

    neg_lines: list[str] = []
    if negative_prompts_text and negative_prompts_text.strip():
        neg_lines = [l.strip() for l in negative_prompts_text.splitlines() if l.strip()]

    _, char_traits = _load_character_gallery(selected_chars)
    base_workflow = _load_workflow(workflow_path)

    load_image_nodes = [
        nid for nid, node in base_workflow.items()
        if isinstance(node, dict) and node.get("class_type") == "LoadImage"
    ]

    ref_path = ""
    if isinstance(ref_image, dict):
        ref_path = ref_image.get("path") or ref_image.get("name") or ""
    elif ref_image is not None:
        ref_path = str(ref_image)

    end_path = ""
    if isinstance(end_image, dict):
        end_path = end_image.get("path") or end_image.get("name") or ""
    elif end_image is not None:
        end_path = str(end_image)

    uploaded_name = ""
    uploaded_end_name = ""
    if ref_path:
        uploaded_name = _upload_image_to_comfy(server_url, ref_path, overwrite=True)
    if end_path:
        uploaded_end_name = _upload_image_to_comfy(server_url, end_path, overwrite=True)
    elif load_image_nodes:
        raise gr.Error(
            f"Workflow has LoadImage node(s) {load_image_nodes}, but no Start / Reference Image was provided."
        )

    run_dir = OUTPUT_ROOT / f"{mode.lower()}_{time.strftime('%Y%m%d_%H%M%S')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    client_id = str(uuid.uuid4())
    collected_files: list[str] = []
    logs: list[str] = []

    if uploaded_name:
        logs.append(f"[UPLOAD] Reference image ready in ComfyUI input: {uploaded_name}")
        yield collected_files, "\n".join(logs)

    for idx, raw_line in enumerate(lines, start=1):
        full_prompt = f"{char_traits} | Scene: {raw_line}" if char_traits else raw_line
        seed = parsed_base_seed + idx - 1 if parsed_base_seed >= 0 else random.randint(1, 2**31 - 1)
        logs.append(f"[{idx}/{len(lines)}] Queuing ({mode}, seed={seed}): {raw_line[:80]}")
        yield collected_files, "\n".join(logs)
        try:
            wf = copy.deepcopy(base_workflow)
            if uploaded_name:
                for nid in load_image_nodes:
                    wf[nid].setdefault("inputs", {})["image"] = uploaded_name
            neg_line = neg_lines[(idx - 1) % len(neg_lines)] if neg_lines else ""
            try:
                wf = _inject_prompt_and_seed(wf, full_prompt, node_id_override, seed, neg_line, neg_node_id_override)
            except TypeError:
                wf = _inject_prompt_and_seed(wf, full_prompt, node_id_override, seed)
            entry = _submit_and_wait(server_url, wf, client_id)
            downloaded = _download_outputs(server_url, entry, run_dir, f"{idx:03d}")
            collected_files.extend(downloaded)
            logs.append(f"[{idx}/{len(lines)}] Saved {len(downloaded)} file(s) -> {run_dir}")
        except Exception as exc:
            logs.append(f"[{idx}/{len(lines)}] ERROR: {exc}")
        yield collected_files, "\n".join(logs)
        if cooldown_sec > 0 and idx < len(lines):
            time.sleep(cooldown_sec)

    return collected_files, "\n".join(logs)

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


def inspect_workflow(wf_path):
    import json
    if not wf_path or not Path(wf_path).exists():
        empty = gr.update(choices=[], value="")
        return empty, empty, "Select a workflow JSON first."

    data = json.loads(Path(wf_path).read_text(encoding="utf-8"))
    graph = data.get("prompt", data) if isinstance(data, dict) else {}
    if not isinstance(graph, dict):
        empty = gr.update(choices=[], value="")
        return empty, empty, "Invalid workflow JSON structure."

    text_classes = {
        "CLIPTextEncode",
        "CLIPTextEncodeSDXL",
        "CLIPTextEncodeFlux",
        "TextEncodeQwenImageEdit",
    }
    candidates = []
    for nid, node in graph.items():
        if not isinstance(node, dict):
            continue
        ctype = str(node.get("class_type", ""))
        inputs = node.get("inputs", {}) if isinstance(node.get("inputs"), dict) else {}
        if ctype in text_classes or ("text" in inputs and isinstance(inputs["text"], str)):
            candidates.append((str(nid), ctype, str(inputs.get("text", "")).lower()))

    ids = [c[0] for c in candidates]
    neg_keywords = ("blurry", "watermark", "deformed", "sticker", "halo", "low quality", "bad anatomy", "nsfw")

    pos_id, neg_id = "", ""
    for nid, _, txt in candidates:
        if any(k in txt for k in neg_keywords) and not neg_id:
            neg_id = nid
        elif not pos_id:
            pos_id = nid

    if not pos_id and ids:
        pos_id = ids[0]
    if not neg_id:
        neg_id = next((i for i in ids if i != pos_id), (ids[-1] if ids else ""))

    status = f"Detected {len(ids)} text node(s) -> pos: {pos_id or '?'} | neg: {neg_id or '?'}"
    return (
        gr.update(choices=ids, value=pos_id),
        gr.update(choices=ids, value=neg_id),
        status,
    )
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
                neg_node_id_override = gr.Dropdown(label="Neg Text Node ID (auto)", choices=[], value="", allow_custom_value=True)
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
                negative_prompts_text = gr.Textbox(
                    label="Negative Prompts (one per line; repeats if fewer than positive lines)",
                    lines=3,
                    value="blurry, low quality, deformed, watermark, text, sticker cutout, white halo",
                )
                ref_image = gr.Image(label="Start / Reference Image (auto-uploads to ComfyUI)", type="filepath")
                end_frame_image = gr.Image(label="End Frame (Last Image - FLF2V, interactive=True)", type="filepath")
                end_image = gr.Image(label="End / Last Frame Image (optional, for FLF2V)", type="filepath")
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

                char_select = gr.Dropdown(label="Saved Characters (View / Edit / Delete)", choices=_list_characters(), interactive=True)
                with gr.Row():
                    load_char_btn = gr.Button("Load Selected")
                    update_char_btn = gr.Button("Update / Save Changes")
                    delete_char_btn = gr.Button("Delete Character", variant="stop")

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
    inspect_btn.click(inspect_workflow, [workflow_path], [node_id_override, neg_node_id_override, node_status])
    save_char_btn.click(_save_character, [char_name, char_traits, char_images], [char_status, char_gallery, active_chars])

    load_char_btn.click(_load_character_for_edit, [char_select], [char_traits, char_gallery, char_status])
    char_select.change(_load_character_for_edit, [char_select], [char_traits, char_gallery, char_status])
    update_char_btn.click(_update_character, [char_select, char_name, char_traits, char_images], [char_status, char_gallery, char_select, active_chars])
    delete_char_btn.click(_delete_character, [char_select, active_chars], [char_status, char_gallery, char_select, active_chars])
    start_btn.click(
        run_batch,
        [mode, server_url, workflow_path, node_id_override, active_chars, prompts_text, prompt_file, base_seed, flush_between_jobs, unload_models_between_jobs, cooldown_sec, negative_prompts_text, neg_node_id_override, ref_image, end_image],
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

    with demo:
        build_multi_model_tab()
    demo.launch(inbrowser=True, theme=gr.themes.Soft())


def _collect_comfy_outputs(history_outputs: dict, comfy_output_dir: str):
    found = []
    base = pathlib.Path(comfy_output_dir)
    for _, out in (history_outputs or {}).items():
        if not isinstance(out, dict):
            continue
        for key in ("videos", "gifs", "images"):
            for item in out.get(key, []) or []:
                fname = item.get("filename")
                sub = item.get("subfolder", "")
                if not fname:
                    continue
                candidate = base / sub / fname if sub else base / fname
                if candidate.exists():
                    found.append(str(candidate))
    return found
