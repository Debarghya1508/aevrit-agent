"""Create a Windows Desktop shortcut ('AEVRIT Studio.lnk') with the OBSIDIAN icon.

Does not package or embed any credentials, OAuth tokens, or database files.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desktop.icon import ensure_icon_files


def create_desktop_shortcut() -> Path:
    repo_root = Path(__file__).resolve().parent.parent
    ico_path = ensure_icon_files(repo_root / "desktop" / "assets")
    pythonw = repo_root / ".venv" / "Scripts" / "pythonw.exe"
    target = str(pythonw if pythonw.exists() else (repo_root / ".venv" / "Scripts" / "python.exe"))

    desktop_dir = Path.home() / "Desktop"
    desktop_dir.mkdir(parents=True, exist_ok=True)
    lnk_path = desktop_dir / "AEVRIT Studio.lnk"

    ps_script = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{lnk_path}"); '
        f'$s.TargetPath = "{target}"; '
        f'$s.Arguments = "-m desktop.aevrit_desktop"; '
        f'$s.WorkingDirectory = "{repo_root}"; '
        f'$s.IconLocation = "{ico_path},0"; '
        f'$s.Description = "AEVRIT Studio — Personal Intelligence OS"; '
        f'$s.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return lnk_path


if __name__ == "__main__":
    shortcut = create_desktop_shortcut()
    print(f"Created Windows Desktop shortcut: {shortcut}")
