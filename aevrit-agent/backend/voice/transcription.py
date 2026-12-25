"""Bounded Windows speech transcription using an in-memory WAV stream."""
import base64
import binascii
from array import array
import io
from pathlib import Path
import subprocess
import sys
import wave

MAX_WAV_BYTES = 1_000_044
SCRIPT = Path(__file__).with_name('windows_dictation.ps1')
SPEECH_SCRIPT = Path(__file__).with_name('windows_speech.ps1')
WHISPER_WORKER = Path(__file__).with_name('whisper_worker.py')
VOICE_DIR = Path(__file__).resolve().parents[2] / 'data' / 'voice'
WHISPER_MODEL = VOICE_DIR / 'small.en'
WHISPER_RUNTIME = VOICE_DIR / 'runtime'


def voice_status() -> dict:
    """Report configured local engines without loading a model or opening a microphone."""
    windows = sys.platform == 'win32'
    whisper = windows and (WHISPER_MODEL / 'model.bin').is_file() and (WHISPER_RUNTIME / 'faster_whisper').is_dir()
    return {
        'recognition_engine': 'Faster Whisper small.en' if whisper else 'Windows System.Speech' if windows else None,
        'recognition_status': 'configured' if windows else 'unavailable',
        'synthesis_engine': 'Windows System.Speech' if windows else None,
        'processing': 'local',
        'wake_word': 'unavailable',
    }


def transcribe_audio(encoded: str) -> dict:
    if not isinstance(encoded, str) or len(encoded) > 1_400_000:
        raise ValueError('Audio exceeds the 30-second limit')
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_WAV_BYTES:
            raise ValueError('Audio exceeds the 30-second limit')
        with wave.open(io.BytesIO(data), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise ValueError('Audio format is not supported')
            if not 0 < wav.getnframes() <= 480000:
                raise ValueError('Audio is empty or too long')
            samples = wav.readframes(wav.getnframes())
            if len(samples) != wav.getnframes() * 2:
                raise ValueError('Audio is incomplete')
    except (binascii.Error, wave.Error, EOFError) as exc:
        raise ValueError('Invalid audio') from exc
    if sys.platform != 'win32':
        raise RuntimeError('Local Windows speech recognition is unavailable')
    whisper_available = (WHISPER_MODEL / 'model.bin').is_file() and (WHISPER_RUNTIME / 'faster_whisper').is_dir()
    engine = 'Faster Whisper small.en (local)' if whisper_available else 'Windows System.Speech (local)'
    amplitudes = array('h', samples)
    if sys.byteorder != 'little':
        amplitudes.byteswap()
    if max((abs(sample) for sample in amplitudes), default=0) <= 64:
        return {'text': '', 'engine': engine, 'audio_retained': False}
    command = ([sys.executable, '-I', str(WHISPER_WORKER), str(WHISPER_RUNTIME), str(WHISPER_MODEL)]
               if whisper_available else
               ['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
                '-ExecutionPolicy', 'Bypass', '-File', str(SCRIPT)])
    try:
        result = subprocess.run(command,
                                input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=45, check=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('Local speech recognition is unavailable or timed out') from exc
    if result.returncode != 0:
        raise RuntimeError('Local speech recognition is unavailable')
    text = result.stdout.decode('utf-8', errors='replace').strip()[:4000]
    return {'text': text, 'engine': engine, 'audio_retained': False}


def synthesize_speech(text: str) -> bytes:
    if not isinstance(text, str) or not text.strip() or len(text) > 1500:
        raise ValueError('Speech text must be 1–1500 characters')
    if sys.platform != 'win32':
        raise RuntimeError('Local Windows speech output is unavailable')
    try:
        result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
                                 '-ExecutionPolicy', 'Bypass', '-File', str(SPEECH_SCRIPT)],
                                input=text.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=45, check=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('Local speech output is unavailable or timed out') from exc
    if result.returncode != 0 or not result.stdout.startswith(b'RIFF') or len(result.stdout) > 20_000_000:
        raise RuntimeError('Local speech output is unavailable')
    return result.stdout
