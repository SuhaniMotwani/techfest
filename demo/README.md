# Anticipatory Commerce Streamlit Demo

Start the interactive Text & Voice demo from the repository root:

```bash
streamlit run demo/app.py
```

- **Text Demo**: works out of the box using `streamlit` only (no extra installs, zero LLM calls).
- **Voice Demo (Optional)**: uses `st.audio_input` (or audio file upload) with optional local `faster-whisper` / `openai-whisper` (`pip install faster-whisper`).
