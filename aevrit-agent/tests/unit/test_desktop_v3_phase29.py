"""Unit tests for Phase 29: Desktop user-data separation, startup toggle, shortcuts & health latency."""
import os
import time
from pathlib import Path

from desktop import aevrit_desktop
from scripts import install_desktop_shortcut


def test_user_data_separation(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("AEVRIT_DESKTOP_ISOLATED", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    d = aevrit_desktop.resolve_user_data_dir()
    assert d == tmp_path / "AEVRIT"
    assert d.exists()


def test_startup_registry_toggle_and_restore(monkeypatch):
    from types import SimpleNamespace
    values = {}
    class Key:
        def __enter__(self): return self
        def __exit__(self, *args): pass
    def query(key, name):
        if name not in values: raise FileNotFoundError(name)
        return values[name], 1
    def delete(key, name):
        if name not in values: raise FileNotFoundError(name)
        del values[name]
    fake = SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=2, KEY_SET_VALUE=4, REG_SZ=1,
        OpenKey=lambda *a: Key(), QueryValueEx=query,
        SetValueEx=lambda key, name, reserved, kind, value: values.update({name: value}),
        DeleteValue=delete)
    monkeypatch.setattr(aevrit_desktop, "winreg", fake)
    assert aevrit_desktop.is_startup_enabled() is False
    assert aevrit_desktop.set_startup_enabled(True) is True
    assert "desktop.aevrit_desktop" in values[aevrit_desktop.RUN_REG_VALUE]
    assert aevrit_desktop.set_startup_enabled(False) is False


def test_shortcut_install_and_backend_readiness(monkeypatch, tmp_path):
    paths = [tmp_path / "Desktop" / "AEVRIT Studio.lnk", tmp_path / "Start" / "AEVRIT Studio.lnk"]
    calls = []
    monkeypatch.setattr(install_desktop_shortcut, "_shortcut_paths", lambda: paths)
    monkeypatch.setattr(install_desktop_shortcut, "ensure_icon_files", lambda _: tmp_path / "icon.ico")
    monkeypatch.setattr(install_desktop_shortcut.subprocess, "run", lambda command, **kwargs: calls.append(command))
    assert install_desktop_shortcut.create_desktop_shortcut() == paths
    assert len(calls) == 2
    for path, command in zip(paths, calls):
        assert str(path) in command[-1]
        assert "-m desktop.aevrit_desktop" in command[-1]
    class Client:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, url):
            assert url == aevrit_desktop.HEALTH_URL
            return type("Response", (), {"status_code": 200, "json": lambda self: {"ok": True}})()
    monkeypatch.setattr(aevrit_desktop.httpx, "Client", Client)
    assert aevrit_desktop.is_backend_healthy(0.5)
