from pathlib import Path
import subprocess
import tempfile
from PIL import Image, ImageChops, ImageFilter

COMFY_INPUT = Path(
    r"C:\Users\parve\AppData\Local\Comfy-Desktop\ComfyUI-Installs\ComfyUI (1)\ComfyUI\input"
)
CHAR_DIR = Path(r"D:\AI_Studios\ComfyUI_Batch_GUI\characters")
CHAR_DIR.mkdir(parents=True, exist_ok=True)

REMBG_PY = Path(r"D:\AI_Studios\rembg_venv\Scripts\python.exe")
REMBG_SCRIPT = Path(r"D:\AI_Studios\rembg_venv\cutout.py")


def list_character_images() -> list[str]:
    exts = ("*.png", "*.jpg", "*.jpeg", "*.webp")
    files = []
    for ext in exts:
        files.extend(CHAR_DIR.glob(ext))
    return sorted(f.name for f in files)


def remove_bg_feathered(im: Image.Image, feather_radius: int = 8, use_rembg: bool = True):
    """Returns (rgba_image, used_ai_rembg) using Python 3.12 rembg_venv with Pillow fallback."""
    if use_rembg and REMBG_PY.exists() and REMBG_SCRIPT.exists():
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_p = tmp_dir / "in.png"
            dst_p = tmp_dir / "out.png"
            im.convert("RGBA").save(src_p, format="PNG")
            proc = subprocess.run(
                [str(REMBG_PY), str(REMBG_SCRIPT), str(src_p), str(dst_p), str(feather_radius)],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if proc.returncode == 0 and dst_p.exists():
                return Image.open(dst_p).convert("RGBA"), True

    rgba = im.convert("RGBA")
    if feather_radius > 0:
        alpha = rgba.getchannel("A").filter(ImageFilter.GaussianBlur(radius=feather_radius))
        rgba.putalpha(alpha)
    return rgba, False


def _fit_rgba(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    w, h = size
    src = im.convert("RGBA")
    scale = min(w / src.width, h / src.height)
    nw = max(1, int(src.width * scale))
    nh = max(1, int(src.height * scale))
    resized = src.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(resized, ((w - nw) // 2, (h - nh) // 2), resized)
    return canvas


def _make_forest_bg(w: int, h: int) -> Image.Image:
    bg = Image.new("RGBA", (w, h), (42, 66, 46, 255))
    draw = ImageDraw.Draw(bg)
    # Vertical depth gradient: sunlit canopy top -> shaded forest floor
    for y in range(h):
        t = y / max(1, h - 1)
        if t < 0.55:
            k = t / 0.55
            r = int(96 * (1 - k) + 54 * k)
            g = int(138 * (1 - k) + 86 * k)
            b = int(92 * (1 - k) + 56 * k)
        else:
            k = (t - 0.55) / 0.45
            r = int(54 * (1 - k) + 34 * k)
            g = int(86 * (1 - k) + 46 * k)
            b = int(56 * (1 - k) + 30 * k)
        draw.line([(0, y), (w, y)], fill=(r, g, b, 255))
    # Soft ground contact shadow under both characters
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.ellipse(
        [int(w * 0.24), int(h * 0.74), int(w * 0.76), int(h * 0.90)],
        fill=(12, 18, 12, 150),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=28))
    return Image.alpha_composite(bg, shadow)


def _trim_alpha_halo(im: Image.Image, feather_radius: int = 4) -> Image.Image:
    rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    # Slight shrink prevents bright cutout halos from bleeding into the scene
    shrunk = alpha.filter(ImageFilter.MinFilter(3))
    if feather_radius > 0:
        shrunk = shrunk.filter(ImageFilter.GaussianBlur(radius=max(1, min(6, feather_radius // 2))))
    rgba.putalpha(shrunk)
    return rgba


def build_composite(
    filenames: list[str],
    use_rembg: bool = False,
    mode: str = "Feathered Cutout Composite",
    alpha: float = 0.55,
    feather_radius: int = 12,
    size: tuple[int, int] = (832, 480),
    out_name: str = "fused_ref.png",
    bg_style: str = "Forest Canvas",
) -> Path:
    if not filenames:
        raise ValueError("Select at least one image.")

    w, h = size
    bg_canvas = _make_forest_bg(w, h) if bg_style == "Forest Canvas" else Image.new("RGBA", (w, h), (0, 0, 0, 0))

    prepared = []
    for name in filenames:
        im = Image.open(CHAR_DIR / name)
        if use_rembg:
            im, _ = remove_bg_feathered(im, feather_radius=feather_radius, use_rembg=True)
        im = _trim_alpha_halo(im, feather_radius=feather_radius)
        prepared.append(_fit_rgba(im, size))

    if mode == "Alpha Blend / Crossfade":
        base = prepared[0]
        for top in prepared[1:]:
            base = Image.blend(base, top, alpha=max(0.0, min(1.0, alpha)))
        final_rgba = Image.alpha_composite(bg_canvas, base)
    elif mode == "Lighten / Screen":
        base = bg_canvas.convert("RGB")
        for top in prepared:
            top_rgb = Image.alpha_composite(bg_canvas, top).convert("RGB")
            blended = ImageChops.screen(base, top_rgb)
            base = Image.blend(base, blended, alpha=max(0.0, min(1.0, alpha)))
        final_rgba = base.convert("RGBA")
    else:
        final_rgba = bg_canvas.copy()
        count = len(prepared)
        for idx, layer in enumerate(prepared):
            if count >= 2:
                shift_x = int((idx - (count - 1) / 2) * (w * 0.16))
                shifted = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                shifted.paste(layer, (shift_x, 0), layer)
                layer = shifted
            final_rgba = Image.alpha_composite(final_rgba, layer)

    COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    comfy_out = COMFY_INPUT / out_name
    char_out = CHAR_DIR / out_name
    if bg_style == "Transparent PNG":
        final_rgba.save(comfy_out, format="PNG")
        final_rgba.save(char_out, format="PNG")
    else:
        out_rgb = final_rgba.convert("RGB")
        out_rgb.save(comfy_out, format="PNG")
        out_rgb.save(char_out, format="PNG")
    return char_out

