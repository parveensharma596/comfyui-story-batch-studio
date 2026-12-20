
---

## Recent Updates (December 2026)

### 1. ComfyUI Desktop IP-Adapter Shared Path Fix
- ComfyUI Desktop indexes IP-Adapter weights from **`%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Shared\models\ipadapter`**.
- Place `ip-adapter-plus_sdxl_vit-h.safetensors` inside `ComfyUI-Shared\models\ipadapter` (and verify via `http://127.0.0.1:8188/object_info/IPAdapterModelLoader`).

### 2. Pose-Flexible IP-Adapter Settings (`05_sdxl_ipadapter_api.json`)
- Updated Node `12` (`IPAdapterAdvanced`) to preserve character identity while allowing new action poses (running, drinking, berry picking, sniffing, jumping):
  - `weight`: `0.50`
  - `weight_type`: `"weak input"`
  - `start_at`: `0.22`
  - `end_at`: `0.85`
  - `embeds_scaling`: `"V only"`
- **Tip:** Set the Gradio **IP-Adapter Weight** slider to `0.50` so it doesn't overwrite the JSON.

### 3. Character Library CRUD & Sync (`app.py`)
- Added **View / Load**, **Update / Save Changes**, and **Delete Character** controls in **2. Character Library**.
- Edits and deletions sync immediately to **Lock Characters for This Story** (`active_chars`) on Tab 1.

### 4. New Prompt Files
- `prompts_rabbit_actions.txt` — Action-first rabbit prompts for IP-Adapter pose testing.
- `prompts_child_standing.txt` — Full-posture Z-Image-Turbo positive & negative prompt template (`768x1024` or `832x1216`, `4-8` steps, `CFG 1.5-2.0`).

### 5. New PC Installer Suite (`D:\AI_Studios\Setup_Studio_Suite`)
- Updated `Setup_ComfyUI_Workflow.bat` to automatically sync the IP-Adapter weight to `ComfyUI-Shared`, enforce Node `12` pose settings, and verify the Character Library CRUD patch in `app.py`.
