import os
import subprocess
from pathlib import Path
from make_icon import create_icon

PROJECT_DIR = Path(__file__).resolve().parent
SHORTCUT_NAME = "ComfyUI Story Studio.lnk"

def _desktop_dir() -> Path:
    for candidate in [
        Path.home() / "OneDrive" / "Desktop",
        Path.home() / "Desktop",
    ]:
        if candidate.exists():
            return candidate
    return Path.home() / "Desktop"

def _ensure_launcher_bat() -> Path:
    bat_path = PROJECT_DIR / "Start_ComfyUI_Studio.bat"
    content = (
        "@echo off\r\n"
        "cd /d \"%~dp0\"\r\n"
        "if exist venv\\Scripts\\python.exe (\r\n"
        "    venv\\Scripts\\python.exe app.py\r\n"
        ") else (\r\n"
        "    python app.py\r\n"
        ")\r\n"
        "pause\r\n"
    )
    bat_path.write_text(content, encoding="ascii")
    return bat_path

def ensure_desktop_shortcut() -> Path | None:
    if os.name != "nt":
        return None
    if os.environ.get("NO_SHORTCUT", "").strip() in ("1", "true", "yes"):
        return None

    desktop = _desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    shortcut_path = desktop / SHORTCUT_NAME
    if shortcut_path.exists():
        return shortcut_path

    ico_path = create_icon()
    bat_path = _ensure_launcher_bat()

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{shortcut_path}'); "
        f"$s.TargetPath = '{bat_path}'; "
        f"$s.WorkingDirectory = '{PROJECT_DIR}'; "
        f"$s.IconLocation = '{ico_path}'; "
        "$s.Description = 'Launch ComfyUI Story & Batch Studio'; "
        "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return shortcut_path if shortcut_path.exists() else None

if __name__ == "__main__":
    created = ensure_desktop_shortcut()
    print(f"Shortcut: {created}" if created else "Skipped or already exists.")
