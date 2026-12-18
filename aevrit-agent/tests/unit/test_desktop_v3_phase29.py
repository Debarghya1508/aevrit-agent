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


def test_startup_registry_toggle_and_restore():
    orig = aevrit_desktop.is_startup_enabled()
    try:
        assert aevrit_desktop.set_startup_enabled(True) is True
        assert aevrit_desktop.set_startup_enabled(False) is False
    finally:
        aevrit_desktop.set_startup_enabled(orig)


def test_shortcut_install_and_backend_readiness():
    created = install_desktop_shortcut.create_desktop_shortcut()
    assert len(created) == 2
    assert all(p.exists() for p in created)
    # Measure health check latency if backend is running
    t0 = time.perf_counter()
    _ = aevrit_desktop.is_backend_healthy(0.5)
    assert (time.perf_counter() - t0) < 1.0
