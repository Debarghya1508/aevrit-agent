"""Optional local keyword spotting on caller-supplied, bounded audio only."""
import base64
import binascii
import io
import sys
import wave
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'data' / 'voice' / 'wake_runtime'


def check_wake(encoded, decoder_factory=None):
    if not isinstance(encoded, str) or len(encoded) > 1_400_000:
        return {'error': 'Invalid wake audio'}
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > 1_000_044:
            raise ValueError('Audio too long')
        with wave.open(io.BytesIO(data), 'rb') as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                raise ValueError('Unsupported audio')
            count = audio.getnframes()
            if not 0 < count <= 480000:
                raise ValueError('Invalid audio length')
            pcm = audio.readframes(count)
            if len(pcm) != count * 2:
                raise ValueError('Incomplete audio')
    except (ValueError, binascii.Error, wave.Error, EOFError):
        return {'error': 'Invalid wake audio'}
    try:
        if decoder_factory is None:
            if not RUNTIME.is_dir():
                return {'error': 'Local wake detector is not installed'}
            if str(RUNTIME) not in sys.path:
                sys.path.insert(0, str(RUNTIME))
            from pocketsphinx import Decoder
            decoder_factory = Decoder
        detector = decoder_factory(lm=None, samprate=16000, kws_threshold=1e-10, loglevel='ERROR')
        detector.add_word('aevrit', 'AE V R IH T')
        detector.add_keyphrase('wake', 'hey aevrit')
        detector.activate_search('wake')
        detector.start_utt()
        detector.process_raw(pcm, False, True)
        detector.end_utt()
        return {'detected': bool(detector.hyp())}
    except (ImportError, OSError, RuntimeError, ValueError):
        return {'error': 'Local wake detector is unavailable'}
