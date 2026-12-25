import base64
import io
import wave

from desktop.wake_detector import check_wake


def audio():
    out = io.BytesIO()
    with wave.open(out, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\0\0' * 1600)
    return base64.b64encode(out.getvalue()).decode()


def test_invalid_audio_is_rejected():
    assert 'error' in check_wake('not base64!')
    assert 'error' in check_wake('A' * 1_400_001)


def test_valid_audio_calls_only_local_keyword_decoder():
    calls = []
    class FakeDecoder:
        def __init__(self, **kwargs): calls.append(('init', kwargs['samprate']))
        def add_word(self, *args): calls.append(('word', args))
        def add_keyphrase(self, *args): calls.append(('phrase', args))
        def activate_search(self, *args): calls.append(('search', args))
        def start_utt(self): pass
        def process_raw(self, pcm, *args): calls.append(('bytes', len(pcm)))
        def end_utt(self): pass
        def hyp(self): return None
    assert check_wake(audio(), FakeDecoder) == {'detected': False}
    assert ('bytes', 3200) in calls
    assert ('phrase', ('wake', 'hey aevrit')) in calls
