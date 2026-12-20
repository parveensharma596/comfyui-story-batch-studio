import argparse
import os
import shutil
import subprocess
import urllib.request
import json

COMFY_URL = "http://127.0.0.1:8188"
DEFAULT_INPUT = r"D:\comfy image to video\sher_aur_khargosh\sher_aur_khargosh_draft.mp4"
OUT_DIR = r"D:\comfy image to video\sher_aur_khargosh"


def free_vram() -> None:
    try:
        req = urllib.request.Request(
            f"{COMFY_URL}/free",
            data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30):
            pass
    except Exception:
        pass


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for root in (
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages"),
        r"C:\Program Files",
        r"D:",
    ):
        if root and os.path.exists(root):
            for dirpath, _, filenames in os.walk(root):
                if "ffmpeg.exe" in filenames:
                    return os.path.join(dirpath, "ffmpeg.exe")
    raise FileNotFoundError("ffmpeg.exe not found.")


def upscale_and_interpolate(input_mp4: str, output_mp4: str, target_fps: int, use_nvenc: bool) -> None:
    if not os.path.exists(input_mp4):
        raise FileNotFoundError(f"Input video not found: {input_mp4}")

    free_vram()
    ffmpeg_bin = find_ffmpeg()

    # Scale to fit inside 1080x1920 cleanly using Lanczos, then pad/crop exact 1080x1920,
    # and interpolate motion to target_fps (30 or 60) with low memory footprint.
    vf_chain = (
        f"scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
        f"format=yuv420p"
    )

    if use_nvenc:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            input_mp4,
            "-vf",
            vf_chain,
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p5",
            "-cq",
            "19",
            "-r",
            str(target_fps),
            output_mp4,
        ]
    else:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            input_mp4,
            "-vf",
            vf_chain,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-r",
            str(target_fps),
            output_mp4,
        ]

    print("Running FFmpeg upscale + frame interpolation:")
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"Saved: {output_mp4}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--fps", type=int, choices=[30, 60], default=30)
    parser.add_argument("--output", default=None)
    parser.add_argument("--cpu-x264", action="store_true")
    args = parser.parse_args()

    out_path = args.output or os.path.join(
        OUT_DIR, f"sher_aur_khargosh_1080p_{args.fps}fps.mp4"
    )
    upscale_and_interpolate(args.input, out_path, args.fps, use_nvenc=not args.cpu_x264)


if __name__ == "__main__":
    main()