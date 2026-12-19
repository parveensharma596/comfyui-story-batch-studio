from pathlib import Path
from PIL import Image

COMFY_INPUT = Path(
    r"C:\Users\parve\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI (1)\ComfyUI\input"
)
CHAR_DIR = Path(r"D:\AI_Studios\ComfyUI_Batch_GUI\characters")
CHAR_DIR.mkdir(parents=True, exist_ok=True)


def list_character_images() -> list[str]:
    exts = ("*.png", "*.jpg", "*.jpeg", "*.webp")
    files = []
    for ext in exts:
        files.extend(CHAR_DIR.glob(ext))
    return sorted(f.name for f in files)


def stage_single_image(filename: str) -> str:
    r"""Copies one image from characters\ into ComfyUI\input and returns its filename.r"""
    src = CHAR_DIR / filename
    if not src.exists():
        raise FileNotFoundError(f"Character image not found: {src}")
    COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    dst = COMFY_INPUT / filename
    dst.write_bytes(src.read_bytes())
    return filename


def merge_images_side_by_side(filenames: list[str], out_name: str = "merged_ref.png", target_h: int = 832) -> str:
    r"""Merges 2+ character images side-by-side and saves directly to ComfyUI\input.r"""
    if not filenames:
        raise ValueError("Select at least one image.")
    if len(filenames) == 1:
        return stage_single_image(filenames[0])

    imgs = []
    for name in filenames:
        im = Image.open(CHAR_DIR / name).convert("RGB")
        ratio = target_h / im.height
        new_w = max(1, int(im.width * ratio))
        imgs.append(im.resize((new_w, target_h), Image.LANCZOS))

    total_w = sum(i.width for i in imgs)
    canvas = Image.new("RGB", (total_w, target_h), (255, 255, 255))
    x = 0
    for im in imgs:
        canvas.paste(im, (x, 0))
        x += im.width

    COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    out_path = COMFY_INPUT / out_name
    canvas.save(out_path, format="PNG")
    # Also save a preview copy in characters\ so you can inspect it
    canvas.save(CHAR_DIR / out_name, format="PNG")
    return out_name


def inject_load_image(workflow: dict, image_filename: str) -> dict:
    r"""Finds every LoadImage node in an API workflow and sets its image input.r"""
    for node_id, node in workflow.items():
        if isinstance(node, dict) and node.get("class_type") == "LoadImage":
            node.setdefault("inputs", {})["image"] = image_filename
    return workflow
