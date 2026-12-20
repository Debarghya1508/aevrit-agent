"""Local voice API tests use in-memory synthetic audio and a mocked process."""
import base64
import io
import wave
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.voice import transcription


def audio(rate=16000, frames=1600, silence=False):
    data = io.BytesIO()
    with wave.open(data, 'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(rate)
        wav.writeframes((b'\0\0' if silence else b'\x00\x10') * frames)
    return base64.b64encode(data.getvalue()).decode('ascii')


def test_voice_validation_and_local_process(monkeypatch, tmp_path):
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    monkeypatch.setattr(transcription, 'WHISPER_MODEL', tmp_path / 'missing-model')
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'synthetic recognized words', stderr=b'')
    monkeypatch.setattr(transcription.subprocess, 'run', run)
    with TestClient(app) as client:
        result = client.post('/api/voice/transcribe', json={'audio_base64': audio()})
        assert result.status_code == 200
        assert result.json()['text'] == 'synthetic recognized words'
        assert result.json()['audio_retained'] is False
        assert calls[0][1]['input'].startswith(b'RIFF')
        assert 'powershell.exe' in calls[0][0][0]
        assert client.post('/api/voice/transcribe', json={'audio_base64': 'not-base64!'}).status_code == 400
        assert client.post('/api/voice/transcribe', json={'audio_base64': audio(rate=8000)}).status_code == 400
        assert len(calls) == 1


def test_installed_whisper_is_used_locally(monkeypatch, tmp_path):
    model = tmp_path / 'model'
    runtime = tmp_path / 'runtime'
    model.mkdir()
    (model / 'model.bin').touch()
    (runtime / 'faster_whisper').mkdir(parents=True)
    monkeypatch.setattr(transcription, 'WHISPER_MODEL', model)
    monkeypatch.setattr(transcription, 'WHISPER_RUNTIME', runtime)
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'What is two plus two?', stderr=b'')
    monkeypatch.setattr(transcription.subprocess, 'run', run)
    result = transcription.transcribe_audio(audio())
    assert result['text'] == 'What is two plus two?'
    assert result['engine'] == 'Faster Whisper small.en (local)'
    assert calls[0][0][1:3] == ['-I', str(transcription.WHISPER_WORKER)]
    assert calls[0][1]['input'].startswith(b'RIFF')


def test_status_reports_configuration_without_loading_models(monkeypatch, tmp_path):
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    model = tmp_path / 'model'
    runtime = tmp_path / 'runtime'
    monkeypatch.setattr(transcription, 'WHISPER_MODEL', model)
    monkeypatch.setattr(transcription, 'WHISPER_RUNTIME', runtime)
    assert transcription.voice_status()['recognition_engine'] == 'Windows System.Speech'
    model.mkdir()
    (model / 'model.bin').touch()
    (runtime / 'faster_whisper').mkdir(parents=True)
    with TestClient(app) as client:
        status = client.get('/api/voice/status').json()
    assert status['recognition_engine'] == 'Faster Whisper small.en'
    assert status['recognition_status'] == 'configured'
    assert status['processing'] == 'local'
    assert status['wake_word'] == 'unavailable'


def test_engine_unavailable_is_honest(monkeypatch):
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    def unavailable(*args, **kwargs):
        raise FileNotFoundError('synthetic')
    monkeypatch.setattr(transcription.subprocess, 'run', unavailable)
    with pytest.raises(RuntimeError, match='unavailable'):
        transcription.transcribe_audio(audio())


def test_silence_does_not_invoke_recognizer(monkeypatch):
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    monkeypatch.setattr(transcription.subprocess, 'run', lambda *args, **kwargs: pytest.fail('silence must not invoke the model'))
    result = transcription.transcribe_audio(audio(silence=True))
    assert result['text'] == ''
    assert result['audio_retained'] is False


def test_speech_output_is_local_bounded_and_not_cached(monkeypatch):
    monkeypatch.setattr(transcription.sys, 'platform', 'win32')
    calls = []
    def run(args, **kwargs):
        calls.append(kwargs['input'])
        return SimpleNamespace(returncode=0, stdout=b'RIFFsynthetic-wave', stderr=b'')
    monkeypatch.setattr(transcription.subprocess, 'run', run)
    with TestClient(app) as client:
        response = client.post('/api/voice/speak', json={'text': 'synthetic response'})
        assert response.status_code == 200
        assert response.headers['content-type'] == 'audio/wav'
        assert response.headers['cache-control'] == 'no-store'
        assert calls == [b'synthetic response']
        assert client.post('/api/voice/speak', json={'text': 'x' * 1501}).status_code == 422
