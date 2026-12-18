"""Unit tests for Phase 18: Desktop icon generation, single-instance mutex, and SPA serving."""
import ctypes
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from desktop import aevrit_desktop, icon


def test_icon_generation(tmp_path: Path):
    """Icon generator creates valid .ico and .png files."""
    ico = icon.ensure_icon_files(tmp_path)
    assert ico.exists()
    assert ico.stat().st_size > 1000
    assert (tmp_path / "aevrit.png").exists()


def test_single_instance_mutex():
    """Windows named mutex blocks duplicate desktop instances."""
    h1 = aevrit_desktop.acquire_single_instance_mutex()
    assert h1 is not None
    try:
        h2 = aevrit_desktop.acquire_single_instance_mutex()
        assert h2 is None
    finally:
        ctypes.windll.kernel32.CloseHandle(h1)


def test_loopback_and_spa_serving():
    """Backend serves built SPA on / and keeps /api/* 404s distinct."""
    assert aevrit_desktop.BACKEND_HOST == "127.0.0.1"
    with TestClient(app) as client:
        dist_index = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "index.html"
        if dist_index.exists():
            root = client.get("/")
            assert root.status_code == 200
            assert "text/html" in root.headers.get("content-type", "")
        missing_api = client.get("/api/does-not-exist-phase18")
        assert missing_api.status_code == 404
