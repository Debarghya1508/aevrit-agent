"""Create or cleanly uninstall Windows Desktop & Start Menu shortcuts ('AEVRIT Studio.lnk').

Does not package or embed any credentials, OAuth tokens, or database files.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desktop.aevrit_desktop import set_startup_enabled
from desktop.icon import ensure_icon_files


def _shortcut_paths() -> list[Path]:
    desktop_lnk = Path.home() / "Desktop" / "AEVRIT Studio.lnk"
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    start_menu_lnk = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "AEVRIT Studio.lnk"
    return [desktop_lnk, start_menu_lnk]


def create_desktop_shortcut() -> list[Path]:
    repo_root = Path(__file__).resolve().parent.parent
    ico_path = ensure_icon_files(repo_root / "desktop" / "assets")
    pythonw = repo_root / ".venv" / "Scripts" / "pythonw.exe"
    target = str(pythonw if pythonw.exists() else (repo_root / ".venv" / "Scripts" / "python.exe"))

    created: list[Path] = []
    for lnk_path in _shortcut_paths():
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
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
        created.append(lnk_path)
    return created


def uninstall_shortcuts() -> list[str]:
    """Remove Desktop & Start Menu shortcuts and disable startup-on-login (preserves user DB)."""
    removed: list[str] = []
    for lnk in _shortcut_paths():
        if lnk.exists():
            lnk.unlink()
            removed.append(str(lnk))
    set_startup_enabled(False)
    return removed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if args.uninstall:
        res = uninstall_shortcuts()
        print(f"Uninstalled shortcuts: {res}")
    else:
        res = create_desktop_shortcut()
        print(f"Created shortcuts: {[str(p) for p in res]}")
