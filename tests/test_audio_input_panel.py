# tests/test_audio_input_panel.py
"""Painel de áudio do Pipeline (ui/audio_input.py) — fluxo ponta a ponta com
o Deepgram simulado: consentimento → transcrição → nomes dos falantes."""
from streamlit.testing.v1 import AppTest


def _app():
    import streamlit as st
    import ui.audio_input as ai
    from services.audio_transcription import TranscriptionResult, Utterance

    class _Up:
        name = "Reuniao_Aurora.mp3"
        size = 2048

        def getvalue(self):
            return b"fake-audio"

    def _fake(audio, key, mimetype, language):
        st.session_state["_calls"] = st.session_state.get("_calls", 0) + 1
        st.session_state["_mimetype"] = mimetype
        return TranscriptionResult(
            utterances=[Utterance(0.0, 2.0, 0, "Bom dia."), Utterance(3.0, 5.0, 1, "Olá a todos.")],
            duration_s=600,
        )

    ai.transcribe_deepgram = _fake
    # st.page_link precisa de st.navigation(), que o AppTest de função não monta.
    ai.safe_page_link = lambda *a, **k: st.caption("link para Configurações")
    st.session_state.setdefault("transcript_text", "")
    ai.render_audio_panel(_Up())


def _run(at):
    at.run(timeout=30)
    assert not at.exception, at.exception
    return at


def test_without_key_asks_for_settings():
    at = _run(AppTest.from_function(_app))
    assert any("chave do Deepgram" in w.value for w in at.warning)
    assert not at.button


def test_transcribe_requires_consent_then_fills_transcript():
    at = AppTest.from_function(_app)
    at.session_state["deepgram_api_key"] = "dg-key-1234567890"
    _run(at)
    btn = at.button(key="audio_transcribe_btn")
    assert btn.disabled                      # sem consentimento, não envia

    at.checkbox(key="audio_consent").check()
    _run(at)
    at.button(key="audio_transcribe_btn").click()
    _run(at)

    assert at.session_state["_calls"] == 1
    assert at.session_state["_mimetype"] == "audio/mpeg"
    text = at.session_state["transcript_text"]
    assert text.startswith("Reuniao Aurora\n")
    assert "Falante 1   0:00\nBom dia." in text
    assert "Falante 2   0:03\nOlá a todos." in text

    at.text_input(key="audio_spk_0").input("Pedro Soares")
    at.text_input(key="audio_spk_1").input("Maria Lima")
    _run(at)
    at.button(key="audio_apply_names").click()
    _run(at)
    text = at.session_state["transcript_text"]
    assert "Pedro Soares   0:00" in text and "Maria Lima   0:03" in text
    assert at.session_state["_calls"] == 1   # aplicar nomes não reenvia o áudio
