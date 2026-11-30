"""Streamlit demo application for live word-by-word shopping agent visualisation."""
import html
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from demo.helpers import (  # noqa: E402
    EXAMPLE_REQUESTS,
    FieldView,
    RunTrace,
    StepSnapshot,
    load_summary_numbers,
    run_trace,
)
from demo.voice import (  # noqa: E402
    WHISPER_MODEL_SIZES,
    TimedWord,
    detect_asr_backend,
    transcribe_audio_with_timestamps,
)


def _format_row_card(row: Optional[Dict[str, Any]], pid: Optional[str]) -> str:
    if not pid:
        return "None"
    if not row:
        return f"`{pid}`"
    size_part = f"Size {row['size']}" if row.get("size") else "One size"
    return (
        f"**{row.get('title', pid)}** (`{pid}`)  \n"
        f"Brand: `{row.get('brand', '-')}` | Category: `{row.get('category', '-')}` | "
        f"Colour: `{row.get('colour', '-')}` | {size_part} | Price: **₹{row.get('price', '-')}**"
    )


def _render_highlighted_words(words_so_far: List[str]) -> str:
    chips: List[str] = []
    n = len(words_so_far)
    for i, w in enumerate(words_so_far):
        safe_w = html.escape(w)
        if i == n - 1:
            chips.append(
                "<span style='background:#ffd54f;color:#111;padding:2px 7px;"
                "border-radius:6px;font-weight:700;border:1px solid #f59e0b;'>"
                f"{safe_w}</span>"
            )
        else:
            chips.append(
                "<span style='background:#eef2f7;color:#1f2937;padding:2px 6px;"
                f"border-radius:6px;'>{safe_w}</span>"
            )
    return " ".join(chips)


def _render_step_panel(
    our_box: Any,
    base_box: Any,
    step: StepSnapshot,
    trace: RunTrace,
    is_final_step: bool = False,
) -> None:
    with our_box.container():
        st.markdown(f"**Streamed words ({step.t}/{step.total_words}):**")
        st.markdown(_render_highlighted_words(list(step.words_so_far)), unsafe_allow_html=True)

        if trace.committed_at_word is not None and step.t >= trace.committed_at_word:
            saved = step.total_words - trace.committed_at_word
            st.success(
                f"COMMITTED at word **{trace.committed_at_word} of {step.total_words}** "
                f"(shopper still had **{saved}** word(s) to say)\n\n"
                + _format_row_card(trace.committed_row, trace.committed_pid)
            )

        if step.notices:
            for note in step.notices:
                st.warning(note)

        m1, m2 = st.columns(2)
        m1.metric("Counted searches so far", step.searches_so_far)
        m2.metric("Catalogue rows matching", step.matching_rows_label)

        rows_table: List[Dict[str, str]] = []
        for field_name in ("category", "colour", "size", "brand", "max_price"):
            fv: FieldView = step.fields[field_name]
            if fv.value is not None:
                val_str = f"<= ₹{fv.value}" if field_name == "max_price" else str(fv.value)
            elif fv.candidates:
                val_str = "{" + ", ".join(fv.candidates) + "}"
            else:
                val_str = "—"

            flags: List[str] = []
            if fv.corrected:
                flags.append("CORRECTED")
            elif fv.value_changed:
                flags.append("CHANGED")
            if fv.pending:
                flags.append("pending")
            if fv.conflict:
                flags.append("CONFLICT")

            rows_table.append(
                {
                    "Filter": field_name,
                    "Value": val_str,
                    "Confidence": fv.confidence if (fv.value is not None or fv.candidates) else "—",
                    "Status": ", ".join(flags) if flags else ("ok" if fv.value is not None else "—"),
                }
            )
        st.table(rows_table)

        if is_final_step:
            st.markdown("---")
            st.markdown("**Final Verification (`finish()`)**")
            st.info(
                f"Total searches: **{trace.total_searches}**  \n"
                + _format_row_card(trace.final_row, trace.final_pid)
            )
            if trace.committed_pid is not None:
                if trace.matches_committed:
                    st.success("Final answer matches the early commit.")
                else:
                    st.error(
                        f"Final answer (`{trace.final_pid}`) differs from earlier commit (`{trace.committed_pid}`)."
                    )
            else:
                st.caption("No early commit was issued; answered safely at `finish()`.")

    with base_box.container():
        st.markdown(f"**Baseline status at word {step.t}/{step.total_words}:**")
        if not is_final_step:
            st.info("Waiting for the full request (`BaselineAgent` never searches or commits early).")
            st.metric("Baseline searches so far", 0)
        else:
            st.warning(f"Answered only after final word ({step.total_words}/{step.total_words}).")
            st.metric("Baseline total searches", trace.baseline_searches)
            st.markdown(_format_row_card(trace.baseline_row, trace.baseline_pid))
            if trace.baseline_filters_preview is not None:
                st.caption(f"Baseline parsed filters: `{trace.baseline_filters_preview}`")


def _play_trace(
    trace: RunTrace,
    delay_sec: float,
    word_timings: Optional[List[TimedWord]] = None,
) -> None:
    if not trace.steps:
        st.warning("Enter at least one word to replay.")
        return

    col_ours, col_base = st.columns(2)
    with col_ours:
        st.subheader("Anticipatory Agent (Ours)")
        our_box = st.empty()
    with col_base:
        st.subheader("Starter Baseline Agent")
        base_box = st.empty()

    t_start = time.monotonic()
    for idx, step in enumerate(trace.steps):
        if word_timings and idx < len(word_timings):
            target_t = t_start + max(0.0, word_timings[idx].start_sec)
            wait_s = target_t - time.monotonic()
            if wait_s > 0:
                time.sleep(wait_s)
        elif idx > 0 and delay_sec > 0:
            time.sleep(delay_sec)

        is_final = idx == len(trace.steps) - 1
        _render_step_panel(our_box, base_box, step, trace, is_final_step=is_final)


def _render_benchmark_table() -> None:
    summary = load_summary_numbers()
    if not summary:
        st.info(
            "Run `python scripts/summarize_run.py --log outputs/dev_run.jsonl "
            "--out outputs/dev_results_summary.md` to populate `outputs/summary_numbers.json`."
        )
        return

    st.subheader("Benchmark Results (`outputs/summary_numbers.json`)")
    rows: List[Dict[str, Any]] = []
    for split_key in ("dev", "tune", "validation"):
        entry = summary.get(split_key)
        if not entry:
            continue
        for agent_key in ("baseline", "ours"):
            m = entry.get(agent_key)
            if not m:
                continue
            rows.append(
                {
                    "Split": split_key,
                    "Agent": agent_key,
                    "Requests": m["requests"],
                    "Accuracy": f"{m['accuracy']:.3f}",
                    "Wrong Commits": m["wrong_commits"],
                    "Earliness": f"{m['early_pct']:.1f}% ({m['early_words']:.2f}w)",
                    "Searches/Req": f"{m['searches']:.2f}",
                    "SCORE": f"{m['score']:.1f}",
                }
            )
    st.table(rows)


def _render_text_tab() -> None:
    labels = ["Custom request..."] + [ex["label"] for ex in EXAMPLE_REQUESTS]
    choice = st.selectbox("Choose an invented example or type your own:", labels)
    default_text = EXAMPLE_REQUESTS[0]["text"]
    for ex in EXAMPLE_REQUESTS:
        if ex["label"] == choice:
            default_text = ex["text"]
            break

    request_text = st.text_input("Shopper request", value=default_text if choice != "Custom request..." else "")
    wps = st.slider("Replay speed (words per second)", min_value=0.5, max_value=10.0, value=2.5, step=0.5)

    if st.button("Play", type="primary"):
        trace = run_trace(request_text, request_id="text-demo")
        _play_trace(trace, delay_sec=1.0 / wps)


def _render_voice_tab() -> None:
    st.markdown(
        "Record speech or upload an audio clip to transcribe word timestamps locally "
        "(zero cloud API calls) and replay the spoken words into the same streaming agent."
    )
    backend = detect_asr_backend()
    if backend is None:
        st.info(
            "Local speech-to-text is optional and not installed in this environment. "
            "The Text Demo tab works without any extra dependencies.\n\n"
            "To enable voice transcription locally, run one of:\n"
            "- `pip install faster-whisper` (recommended; CPU `int8`, first run downloads selected Whisper weights: "
            "`tiny` ~75 MB, `base` ~145 MB, or `small` ~465 MB)\n"
            "- `pip install openai-whisper` (requires `ffmpeg` + PyTorch)"
        )
        return

    st.caption(f"Detected local ASR backend: `{backend}`")
    model_size = st.selectbox(
        "Select Whisper model size (downloaded once to local cache on first run)",
        list(WHISPER_MODEL_SIZES.keys()),
        index=1,
        format_func=lambda k: f"{k} ({WHISPER_MODEL_SIZES[k]})",
    )
    confirm_download = st.checkbox(
        f"I confirm using/downloading local Whisper `{model_size}` model ({WHISPER_MODEL_SIZES[model_size]})"
    )
    strip_punct = st.checkbox("Strip ASR punctuation (simulate raw unpunctuated speech)", value=True)

    audio_bytes: Optional[bytes] = None
    suffix = ".wav"
    if hasattr(st, "audio_input"):
        rec = st.audio_input("Record your shopping request")
        if rec is not None:
            audio_bytes = rec.getvalue()
            suffix = ".wav"
    else:
        st.caption("`st.audio_input` is unavailable in this Streamlit version; upload an audio file instead.")

    uploaded = st.file_uploader("Or upload an audio file (.wav, .mp3, .m4a, .ogg)", type=["wav", "mp3", "m4a", "ogg"])
    if uploaded is not None:
        audio_bytes = uploaded.getvalue()
        suffix = Path(uploaded.name).suffix or ".wav"

    if audio_bytes is not None:
        st.audio(audio_bytes)
        if st.button("Transcribe & Replay with Real Audio Timing", disabled=not confirm_download):
            with st.spinner("Transcribing locally with word timestamps..."):
                timed_words = transcribe_audio_with_timestamps(
                    audio_bytes,
                    suffix=suffix,
                    model_size=model_size,
                    strip_punct=strip_punct,
                )
            if not timed_words:
                st.warning("No speech tokens detected in the audio.")
                return
            transcript = " ".join(w.word for w in timed_words)
            st.markdown(f"**Transcript ({len(timed_words)} words):** `{transcript}`")
            st.audio(audio_bytes, autoplay=True)
            trace = run_trace(transcript, request_id="voice-demo")
            _play_trace(trace, delay_sec=0.0, word_timings=timed_words)


def main() -> None:
    st.set_page_config(page_title="Anticipatory Commerce Agent Demo", layout="wide")
    st.title("Anticipatory Commerce Streaming Agent")
    st.caption(
        "Word-by-word filter extraction, counted early catalogue search, correction gating, "
        "and subset-safe product commitment (zero LLM calls)."
    )

    tab_text, tab_voice = st.tabs(["Text Demo", "Voice Demo (Optional)"])
    with tab_text:
        _render_text_tab()
    with tab_voice:
        _render_voice_tab()

    st.markdown("---")
    _render_benchmark_table()


if __name__ == "__main__":
    main()
