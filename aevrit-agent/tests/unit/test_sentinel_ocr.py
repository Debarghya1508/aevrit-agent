"""Local image validation and OCR failure handling with synthetic images."""
import base64
import io
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from backend.sentinel import ocr
from backend.main import app


def image_base64():
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def test_local_ocr_uses_only_supplied_image():
    response = SimpleNamespace(returncode=0, stdout='{"text":"Synthetic line","confidence":null}')
    with patch.object(ocr.subprocess, "run", return_value=response) as run:
        result = ocr.extract_image(image_base64())
    assert result["text"] == "Synthetic line"
    assert result["confidence"] is None
    assert run.call_args.kwargs["input"] == image_base64()
    assert run.call_args.kwargs["timeout"] == 30


def test_local_ocr_rejects_invalid_and_reports_failure():
    with pytest.raises(ValueError):
        ocr.extract_image("not-image")
    with patch.object(ocr.subprocess, "run", return_value=SimpleNamespace(returncode=1)):
        with pytest.raises(RuntimeError, match="OCR"):
            ocr.extract_image(image_base64())


def test_ocr_api_handles_success_and_unavailable(monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(ocr, "extract_image", lambda data: {"text": "synthetic", "engine": "test", "confidence": None})
    assert client.post("/api/sentinel/ocr", json={"image_base64": "fixture"}).json()["text"] == "synthetic"
    def unavailable(data):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(ocr, "extract_image", unavailable)
    response = client.post("/api/sentinel/ocr", json={"image_base64": "fixture"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Local OCR is unavailable"
