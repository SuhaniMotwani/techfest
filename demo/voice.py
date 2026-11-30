"""Optional local voice-to-text replay helpers for the Streamlit demo."""
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import tempfile
from typing import Dict, List, Optional

WHISPER_MODEL_SIZES: Dict[str, str] = {
    "tiny": "~75 MB (fast CPU test)",
    "base": "~145 MB (recommended balance)",
    "small": "~465 MB (higher accuracy)",
}


@dataclass(frozen=True)
class TimedWord:
    """One ASR transcript token paired with its audio start/end timestamps (seconds)."""

    word: str
    start_sec: float
    end_sec: float


def detect_asr_backend() -> Optional[str]:
    """Return available local Whisper backend ('faster_whisper' or 'whisper'), or None."""
    if importlib.util.find_spec("faster_whisper") is not None:
        return "faster_whisper"
    if importlib.util.find_spec("whisper") is not None:
        return "whisper"
    return None


def strip_asr_punctuation(text: str) -> str:
    """Strip common ASR punctuation so transcripts reflect unpunctuated speech."""
    cleaned = []
    for tok in text.split():
        bare = tok.strip(".,!?;:\"'()[]{}")
        if bare:
            cleaned.append(bare)
    return " ".join(cleaned)


def transcribe_audio_with_timestamps(
    audio_bytes: bytes,
    suffix: str = ".wav",
    model_size: str = "base",
    strip_punct: bool = True,
) -> List[TimedWord]:
    """Transcribe audio bytes locally with word timestamps using faster-whisper or openai-whisper.

    Only called on explicit user action after confirming local model size.
    """
    backend = detect_asr_backend()
    if backend is None:
        raise RuntimeError(
            "Neither 'faster-whisper' nor 'openai-whisper' is installed. "
            "Install one package (e.g. `pip install faster-whisper`) and retry."
        )

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as fh:
            fh.write(audio_bytes)
            tmp_path = fh.name

        timed: List[TimedWord] = []
        if backend == "faster_whisper":
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            model = WhisperModel(model_size, device="cpu", compute_type="int8")
            segments, _ = model.transcribe(tmp_path, word_timestamps=True)
            for seg in segments:
                for w in getattr(seg, "words", None) or []:
                    token = str(getattr(w, "word", "")).strip()
                    if strip_punct:
                        token = strip_asr_punctuation(token)
                    if not token:
                        continue
                    timed.append(
                        TimedWord(
                            word=token,
                            start_sec=float(getattr(w, "start", 0.0) or 0.0),
                            end_sec=float(getattr(w, "end", 0.0) or 0.0),
                        )
                    )
        else:
            import whisper  # type: ignore[import-not-found]

            model = whisper.load_model(model_size)
            res = model.transcribe(tmp_path, word_timestamps=True)
            for seg in res.get("segments", []):
                for w in seg.get("words", []) or []:
                    token = str(w.get("word", "")).strip()
                    if strip_punct:
                        token = strip_asr_punctuation(token)
                    if not token:
                        continue
                    timed.append(
                        TimedWord(
                            word=token,
                            start_sec=float(w.get("start", 0.0) or 0.0),
                            end_sec=float(w.get("end", 0.0) or 0.0),
                        )
                    )
        return timed
    finally:
        if tmp_path and Path(tmp_path).exists():
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
