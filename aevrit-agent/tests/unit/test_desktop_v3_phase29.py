"""Unit tests for Phase 29: Desktop user-data separation, startup toggle, shortcuts & health latency."""
import os
import time
from pathlib import Path

from desktop import aevrit_desktop
from scripts import install_desktop_shortcut


def test_studio_launch_url_changes_with_installed_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr(aevrit_desktop, 'REPO_ROOT', tmp_path)
    assert aevrit_desktop.studio_launch_url() == aevrit_desktop.STUDIO_URL
    index = tmp_path / 'frontend' / 'dist' / 'index.html'
    index.parent.mkdir(parents=True)
    index.write_text('first bundle', encoding='utf-8')
    first = aevrit_desktop.studio_launch_url()
    assert first.startswith(aevrit_desktop.STUDIO_URL + '?bundle=')
    assert first == aevrit_desktop.studio_launch_url()
    index.write_text('second bundle', encoding='utf-8')
    assert aevrit_desktop.studio_launch_url() != first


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


def test_desktop_constructs_menu_before_tray(monkeypatch, tmp_path):
    """Exercise startup with synthetic desktop objects and no real OS effects."""
    import sys
    from types import SimpleNamespace
    from PIL import Image

    class Supervisor:
        def ensure_running(self): return True
        def monitor_loop(self, *args): pass
        def shutdown(self): pass
    class ClosingEvent:
        def __iadd__(self, callback): return self
    class Window:
        events = SimpleNamespace(closing=ClosingEvent())
        def hide(self): pass
        def show(self): pass
        def restore(self): pass
        def destroy(self): pass
    class Menu:
        SEPARATOR = object()
        def __init__(self, *items): self.items = items
    class Icon:
        def __init__(self, name, image, title, menu):
            assert isinstance(menu, Menu)
        def run(self): pass
    fake_tray = SimpleNamespace(Icon=Icon, Menu=Menu, MenuItem=lambda *a, **kw: (a, kw))
    fake_webview = SimpleNamespace(create_window=lambda *a, **kw: Window(), start=lambda **kw: None)
    monkeypatch.setitem(sys.modules, "pystray", fake_tray)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(aevrit_desktop, "acquire_single_instance_mutex", lambda: 1)
    monkeypatch.setattr(aevrit_desktop, "BackendSupervisor", Supervisor)
    monkeypatch.setattr(aevrit_desktop, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(aevrit_desktop, "ensure_icon_files", lambda path: path / "fixture.ico")
    monkeypatch.setattr(Image, "open", lambda path: object())
    monkeypatch.setattr(aevrit_desktop.threading, "Thread", lambda **kw: SimpleNamespace(start=lambda: None))
    assert aevrit_desktop.run_desktop_app() == 0


def test_managed_backend_uses_one_worker(monkeypatch):
    from types import SimpleNamespace
    health = iter([False, True])
    observed = []
    monkeypatch.setattr(aevrit_desktop, 'is_backend_healthy', lambda *args: next(health))
    monkeypatch.setattr(aevrit_desktop.subprocess, 'Popen', lambda args, **kwargs: observed.append(args) or SimpleNamespace(poll=lambda: None))
    assert aevrit_desktop.BackendSupervisor().ensure_running(timeout_seconds=1)
    assert observed[0][-2:] == ['--workers', '1']
