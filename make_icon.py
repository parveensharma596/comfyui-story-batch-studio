from pathlib import Path
import struct

ICO_PATH = Path(__file__).resolve().parent / "comfy_studio.ico"

def create_icon(out_path: Path = ICO_PATH) -> Path:
    try:
        from PIL import Image, ImageDraw
        size = 256
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([16, 16, 240, 240], radius=56, fill=(16, 185, 129, 255))
        draw.polygon([(98, 76), (98, 180), (186, 128)], fill=(255, 255, 255, 255))
        img.save(out_path, format="ICO", sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
        return out_path
    except Exception:
        w = h = 16
        xor_mask = bytearray()
        for _ in range(w * h):
            xor_mask += bytes((129, 185, 16, 255))
        and_mask = bytearray(w * h // 8)
        header = struct.pack("<HHH", 0, 1, 1)
        entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, 40 + len(xor_mask) + len(and_mask), 22)
        bmp = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(xor_mask) + len(and_mask), 0, 0, 0, 0)
        out_path.write_bytes(header + entry + bmp + bytes(xor_mask) + bytes(and_mask))
        return out_path

if __name__ == "__main__":
    print(create_icon())
