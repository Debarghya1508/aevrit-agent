"""Transcribe an in-memory WAV with a preinstalled, local-only Whisper model."""
import io
import sys


def main() -> None:
    runtime, model_dir = sys.argv[1:3]
    sys.path.insert(0, runtime)
    from faster_whisper import WhisperModel

    audio = sys.stdin.buffer.read(1_000_045)
    if len(audio) > 1_000_044:
        raise ValueError('Audio exceeds limit')
    model = WhisperModel(model_dir, device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)
    segments, _ = model.transcribe(io.BytesIO(audio), language='en', beam_size=5, condition_on_previous_text=False)
    sys.stdout.buffer.write(' '.join(segment.text.strip() for segment in segments).encode('utf-8'))


if __name__ == '__main__':
    main()
