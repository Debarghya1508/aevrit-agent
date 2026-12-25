"""Local OCR for user-provided images; no screen access or disk persistence."""
import base64
import binascii
import io
import json
import os
from pathlib import Path
import subprocess

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000


def extract_image(encoded: str) -> dict:
    if os.name != "nt":
        raise RuntimeError("Windows OCR is available only on Windows")
    if len(encoded) > ((MAX_BYTES + 2) // 3) * 4:
        raise ValueError("Image exceeds 8 MB")
    try:
        data = base64.b64decode(encoded, validate=True)
        if not data or len(data) > MAX_BYTES:
            raise ValueError("Image is empty or exceeds 8 MB")
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"PNG", "JPEG", "BMP"}:
                raise ValueError("Use a PNG, JPEG or BMP image")
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("Image dimensions exceed the limit")
            image.verify()
    except (binascii.Error, UnidentifiedImageError, OSError) as exc:
        raise ValueError("Unsupported or invalid image") from exc
    script = Path(__file__).with_name("windows_ocr.ps1")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            input=encoded, capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Local OCR timed out") from exc
    if result.returncode:
        raise RuntimeError("Local Windows OCR failed or English OCR is unavailable")
    try:
        output = json.loads(result.stdout)
        return {"text": output["text"], "confidence": None, "engine": "Windows.Media.Ocr"}
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Local OCR returned an invalid response") from exc
