import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

COMFY_URL = "http://127.0.0.1:8188"
WORK_DIR = r"D:\comfy image to video"
PROJECT_DIR = os.path.join(WORK_DIR, "sher_aur_khargosh")
COMFY_ROOT = r"C:\Users\parve\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI (1)\ComfyUI"
WAN_JSON_PATH = os.path.join(WORK_DIR, "wan2_2_ti2v_5b_api.json")

SCENES = [
    {
        "name": "scene_01_arrogant_lion",
        "image_prompt": "3D cinematic animation style, an arrogant muscular lion standing proudly on a sunlit jungle rock, golden sunbeams filtering through tall trees, rich fur detail, dramatic rim lighting, vertical 9:16",
        "motion_prompt": "slow cinematic camera push in, lion breathing and looking around proudly, wind moving grass and leaves, smooth motion",
    },
    {
        "name": "scene_02_clever_rabbit",
        "image_prompt": "3D cinematic animation style, a small clever white and brown rabbit sitting near lush forest bushes with an intelligent thoughtful expression, soft golden sunlight, detailed fur, vertical 9:16",
        "motion_prompt": "gentle camera zoom in, rabbit twitching its ears and blinking thoughtfully, soft breeze in leaves, smooth natural motion",
    },
    {
        "name": "scene_03_lion_roaring",
        "image_prompt": "3D cinematic animation style, a small rabbit standing bravely in front of a fierce roaring lion in a sunlit jungle clearing, dramatic tension, cinematic lighting, vertical 9:16",
        "motion_prompt": "lion roaring fiercely with mane swaying, rabbit standing calm, dramatic camera movement, smooth animation",
    },
    {
        "name": "scene_04_well_reflection",
        "image_prompt": "3D cinematic animation style, an enraged lion leaning over an old stone well in the jungle, looking down at its own reflection in the water below, dramatic shadows and sunlight, vertical 9:16",
        "motion_prompt": "camera tilting slightly over the stone well, water rippling with lion reflection, lion snarling downward, smooth motion",
    },
    {
        "name": "scene_05_forest_saved",
        "image_prompt": "3D cinematic animation style, happy jungle animals including a small rabbit, deer, and birds gathered safely in a bright sunlit green forest clearing, joyful warm atmosphere, vertical 9:16",
        "motion_prompt": "slow upward camera pan across happy forest animals celebrating in warm sunbeams, gentle breeze, smooth cinematic motion",
    },
]

Z_IMAGE_TURBO_WORKFLOW = {
    "1": {
        "class_type": "UnetLoaderGGUF",
        "inputs": {"unet_name": "z_image_turbo-Q4_K_M.gguf"},
    },
    "2": {
        "class_type": "CLIPLoaderGGUF",
        "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"},
    },
    "3": {
        "class_type": "VAELoader",
        "inputs": {"vae_name": "ae.safetensors"},
    },
    "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": "", "clip": ["2", 0]},
    },
    "5": {
        "class_type": "CLIPTextEncode",
        "inputs": {
            "text": "blurry, low quality, extra limbs, distorted face, watermark, text, deformed",
            "clip": ["2", 0],
        },
    },
    "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": 480, "height": 832, "batch_size": 1},
    },
    "7": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 101,
            "steps": 8,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
            "model": ["1", 0],
            "positive": ["4", 0],
            "negative": ["5", 0],
            "latent_image": ["6", 0],
        },
    },
    "8": {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["7", 0], "vae": ["3", 0]},
    },
    "9": {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": "SherKhargosh_Scene", "images": ["8", 0]},
    },
}


def http_json(path: str, payload: dict | None = None) -> dict:
    url = f"{COMFY_URL}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} on {path}: {body}") from e


def upload_image_to_comfy(local_img_path: str) -> str:
    boundary = f"----ComfyBoundary{uuid.uuid4().hex}"
    filename = os.path.basename(local_img_path)
    with open(local_img_path, "rb") as f:
        img_bytes = f.read()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode("utf-8") + img_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        f"{COMFY_URL}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res.get("name", filename)
    except Exception:
        pass

    for candidate_dir in (
        os.path.join(COMFY_ROOT, "input"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Comfy-Desktop", "ComfyUI-Shared", "input"),
    ):
        if candidate_dir and os.path.isdir(candidate_dir):
            shutil.copy2(local_img_path, os.path.join(candidate_dir, filename))
    return filename


def get_available_vaes() -> list[str]:
    try:
        info = http_json("/object_info/VAELoader")
        vae_list = info["VAELoader"]["input"]["required"]["vae_name"][0]
        if isinstance(vae_list, list):
            return vae_list
    except Exception:
        pass
    return []


def free_vram() -> None:
    try:
        http_json("/free", {"unload_models": True, "free_memory": True})
        time.sleep(2)
    except Exception:
        pass


def queue_and_wait(prompt_graph: dict, timeout_sec: int = 1200) -> dict:
    client_id = str(uuid.uuid4())
    res = http_json("/prompt", {"prompt": prompt_graph, "client_id": client_id})
    if "node_errors" in res and res["node_errors"]:
        raise RuntimeError(f"ComfyUI node_errors: {json.dumps(res['node_errors'], indent=2)}")
    prompt_id = res["prompt_id"]
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        time.sleep(3)
        hist = http_json(f"/history/{prompt_id}")
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error" or any(
                m[0] == "execution_error" for m in status.get("messages", []) if isinstance(m, list) and m
            ):
                raise RuntimeError(f"ComfyUI execution failed:\n{json.dumps(entry, indent=2)}")
            if status.get("completed") or entry.get("outputs"):
                return entry
    raise TimeoutError(f"Timed out waiting for prompt {prompt_id}")


def download_output_file(history_entry: dict, extensions: tuple[str, ...], dest_path: str) -> str:
    outputs = history_entry.get("outputs", {})
    for node_out in outputs.values():
        for key in ("images", "videos", "gifs", "files"):
            for item in node_out.get(key, []):
                if isinstance(item, dict):
                    fname = item.get("filename", "")
                    sub = item.get("subfolder", "")
                    ftype = item.get("type", "output")
                    if fname.lower().endswith(extensions):
                        qs = urllib.parse.urlencode({"filename": fname, "subfolder": sub, "type": ftype})
                        view_url = f"{COMFY_URL}/view?{qs}"
                        out_file = dest_path + os.path.splitext(fname)[1]
                        with urllib.request.urlopen(view_url, timeout=120) as resp, open(out_file, "wb") as out_f:
                            shutil.copyfileobj(resp, out_f)
                        return out_file
    raise FileNotFoundError(
        f"No output item matching {extensions} found.\nHistory outputs:\n{json.dumps(outputs, indent=2)}"
    )


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for root in (r"C:\Program Files", r"C:\Users\parve\AppData\Local", r"D:"):
        if not os.path.exists(root):
            continue
        for dirpath, _, filenames in os.walk(root):
            if "ffmpeg.exe" in filenames:
                return os.path.join(dirpath, "ffmpeg.exe")
            if dirpath.count(os.sep) > root.count(os.sep) + 4:
                filenames.clear()
    raise FileNotFoundError("ffmpeg.exe was not found on PATH or common folders.")


def stitch_clips(clip_paths: list[str], out_mp4: str) -> None:
    ffmpeg_bin = find_ffmpeg()
    list_file = os.path.join(PROJECT_DIR, "clips_concat.txt")
    with open(list_file, "w", encoding="utf-8") as f:
        for p in clip_paths:
            escaped = p.replace("\\", "/").replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        list_file,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        out_mp4,
    ]
    subprocess.run(cmd, check=True)


def main() -> None:
    os.makedirs(PROJECT_DIR, exist_ok=True)

    with open(WAN_JSON_PATH, "r", encoding="utf-8-sig") as f:
        base_wan = json.load(f)

    available_vaes = get_available_vaes()
    if available_vaes and base_wan.get("3", {}).get("inputs", {}).get("vae_name") not in available_vaes:
        fallback_vae = "wan2.2_vae.safetensors" if "wan2.2_vae.safetensors" in available_vaes else available_vaes[0]
        print(f"Using available VAE '{fallback_vae}' instead of missing 'wan2.2_vae.safetensors'.")
        base_wan["3"]["inputs"]["vae_name"] = fallback_vae

    prepared_scenes = []
    print(f"=== STAGE 1: Generating / Reusing {len(SCENES)} Scene Images (480x832) ===")
    for idx, scene in enumerate(SCENES, start=1):
        existing_img = os.path.join(PROJECT_DIR, f"{scene['name']}.png")
        if os.path.exists(existing_img) and os.path.getsize(existing_img) > 0:
            local_img = existing_img
            print(f"[{idx}/{len(SCENES)}] Reusing existing image: {local_img}")
        else:
            wf = json.loads(json.dumps(Z_IMAGE_TURBO_WORKFLOW))
            wf["4"]["inputs"]["text"] = scene["image_prompt"]
            wf["7"]["inputs"]["seed"] = 1000 + idx
            wf["9"]["inputs"]["filename_prefix"] = scene["name"]

            entry = queue_and_wait(wf)
            base_img_target = os.path.join(PROJECT_DIR, scene["name"])
            local_img = download_output_file(entry, (".png", ".jpg", ".jpeg", ".webp"), base_img_target)
            print(f"[{idx}/{len(SCENES)}] Image saved: {local_img}")

        comfy_img_name = upload_image_to_comfy(local_img)
        prepared_scenes.append((idx, scene, comfy_img_name))

    print("\n=== Unloading Image Models from 6 GB VRAM ===")
    free_vram()

    clip_paths = []
    print(f"\n=== STAGE 2: Animating {len(prepared_scenes)} Clips with Wan 2.2 (480x832, 41 frames) ===")
    for idx, scene, comfy_img_name in prepared_scenes:
        wf = json.loads(json.dumps(base_wan))
        wf["4"]["inputs"]["image"] = comfy_img_name
        wf["5"]["inputs"]["text"] = scene["motion_prompt"]
        wf["9"]["inputs"]["seed"] = 2000 + idx
        wf["12"]["inputs"]["filename_prefix"] = f"clip_{idx:02d}_{scene['name']}"

        entry = queue_and_wait(wf)
        base_clip_target = os.path.join(PROJECT_DIR, f"clip_{idx:02d}")
        local_clip = download_output_file(entry, (".mp4", ".webm", ".mov"), base_clip_target)

        clip_paths.append(local_clip)
        print(f"[{idx}/{len(prepared_scenes)}] Clip saved: {local_clip}")
        free_vram()

    final_draft = os.path.join(PROJECT_DIR, "sher_aur_khargosh_draft.mp4")
    print("\n=== STAGE 3: Stitching All Clips Into One Motion Video ===")
    stitch_clips(clip_paths, final_draft)
    print(f"\nSUCCESS! Stitched draft video ready at:\n{final_draft}")


if __name__ == "__main__":
    main()