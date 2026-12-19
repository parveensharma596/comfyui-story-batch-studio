# ComfyUI Story & Batch Studio — Setup Notes

- **GPU / Mode:** RTX 4050 (6 GB VRAM), sequential batch queue with VRAM flushing.
- **Main GUI:** `app.py` (Python 3.15.3 venv at `venv\`), Gradio 6 (`theme` passed in `demo.launch(...)`).
- **Tabs:**
  1. Batch Queue (Image / Video)
  2. Character Library (`characters\`)
  3. Story Stitcher (Images / Clips -> MP4)
  4. Image Merger Studio (selective checkboxes for rembg/feather, merge modes, AI fusion pass, IP-Adapter)
- **Reference & Fusion Helper:** `ref_helper.py` (stages/merges images into ComfyUI `input\` and injects `LoadImage`).
- **Side-by-Side `rembg` Environment:** Python 3.12.10 at `D:\AI_Studios\rembg_venv` with `cutout.py` (`bria-rmbg-2.0.onnx` cached under `%USERPROFILE%\.rembg`).
