# ui/audio_input.py
# ─────────────────────────────────────────────────────────────────────────────
# Painel de transcrição de áudio do Pipeline (porta 1 da captura de fala).
#
# Chamado por ui/input_area.py quando o arquivo enviado é áudio. Fluxo:
#   1. usuário confirma que o áudio pode sair da máquina (consentimento)
#   2. Deepgram transcreve com diarização (services/audio_transcription.py)
#   3. texto no formato Teams vai para st.session_state.transcript_text
#   4. usuário dá nome a cada voz ("Falante 1" → "Maria Lima") e reaplica
#
# O título/data da reunião continuam sendo inferidos do cabeçalho por
# ui/project_selector.py, que roda antes desta área no Pipeline.
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

import os

import streamlit as st

from services.audio_transcription import (
    LANGUAGES,
    default_speaker_label,
    mimetype_for,
    speaker_samples,
    to_teams_transcript,
    transcribe_deepgram,
)
from ui.components.safe_page_link import safe_page_link

# Preço público do Deepgram Nova-3 monolíngue, pré-gravado (verificado em
# 20/12/2026 em deepgram.com/pricing). Só para a estimativa exibida na tela.
_USD_PER_MIN = 0.0043

_STATE_RESULT = "audio_result"
_STATE_FILE = "audio_result_file"


def _apply_transcript(text: str) -> None:
    """Coloca a transcrição no campo principal e força o text_area a reler."""
    st.session_state.transcript_text = text
    # O text_area de ui/input_area.py já foi instanciado nesta execução;
    # apagar a chave do widget faz o próximo rerun usar value=transcript_text.
    st.session_state.pop("transcript_input", None)
    for k in ("pp_result", "curated_clean", "hub"):
        st.session_state.pop(k, None)


def _header_fields(file_name: str):
    title = (st.session_state.get("meeting_title_input") or "").strip()
    if not title:
        title = os.path.splitext(file_name)[0].replace("_", " ").strip()
    return title, st.session_state.get("meeting_date_input")


def _speaker_names(result) -> dict[int, str]:
    return {
        spk: (st.session_state.get(f"audio_spk_{spk}") or "").strip()
        for spk in result.speakers
    }


def render_audio_panel(uploaded) -> None:
    file_key = f"{uploaded.name}_{uploaded.size}"
    if st.session_state.get(_STATE_FILE) != file_key:
        # Áudio novo: descarta resultado e nomes de falantes do anterior.
        st.session_state.pop(_STATE_RESULT, None)
        for k in [k for k in st.session_state.keys() if str(k).startswith("audio_spk_")]:
            st.session_state.pop(k, None)

    with st.container(border=True):
        st.markdown(f"#### 🎙️ Transcrever áudio · `{uploaded.name}` ({uploaded.size / 1_048_576:.1f} MB)")

        api_key = st.session_state.get("deepgram_api_key", "")
        if not api_key:
            st.warning("Configure a chave do Deepgram para transcrever áudio.", icon="🔑")
            safe_page_link("pages/Settings.py", label="Configurações → 🎙️ Integrações", icon="⚙️")
            return

        c_lang, c_btn = st.columns([2, 1])
        with c_lang:
            lang_label = st.selectbox("Idioma da reunião", list(LANGUAGES), key="audio_lang")
        consent = st.checkbox(
            "Confirmo que esta reunião é simulada ou que o envio do áudio a um serviço "
            "externo (Deepgram) está autorizado.",
            key="audio_consent",
        )
        with c_btn:
            st.markdown("&nbsp;")
            go = st.button(
                "🎙️ Transcrever", key="audio_transcribe_btn", type="primary",
                disabled=not consent, use_container_width=True,
            )

        if go:
            with st.spinner("Enviando e transcrevendo o áudio… reuniões longas podem levar alguns minutos."):
                result = transcribe_deepgram(
                    uploaded.getvalue(), api_key,
                    mimetype=mimetype_for(uploaded.name),
                    language=LANGUAGES[lang_label],
                )
            if not result.ok:
                st.error(result.error or "Não foi possível transcrever o áudio.")
                return
            st.session_state[_STATE_RESULT] = result
            st.session_state[_STATE_FILE] = file_key
            st.session_state["_last_uploaded_file"] = file_key
            title, mdate = _header_fields(uploaded.name)
            _apply_transcript(to_teams_transcript(result, title=title, meeting_date=mdate))
            st.rerun()

        result = st.session_state.get(_STATE_RESULT)
        if not result or st.session_state.get(_STATE_FILE) != file_key:
            st.caption(
                "O áudio é enviado ao Deepgram (Nova-3) e volta como texto com falantes "
                "identificados, no formato que o pipeline já lê."
            )
            return

        minutes = result.duration_s / 60
        m1, m2, m3 = st.columns(3)
        m1.metric("Duração", f"{int(minutes)} min")
        m2.metric("Falantes", len(result.speakers))
        m3.metric("Custo aprox.", f"US$ {minutes * _USD_PER_MIN:.2f}")

        st.markdown("**Quem é cada voz?** Dê nome aos falantes e aplique na transcrição.")
        samples = speaker_samples(result)
        for spk in result.speakers:
            st.text_input(
                default_speaker_label(spk),
                key=f"audio_spk_{spk}",
                placeholder="Nome do participante",
                help=f"Primeira fala: “{samples.get(spk, '')}”",
            )
            st.caption(f"“{samples.get(spk, '')}”")
        if st.button("✅ Aplicar nomes na transcrição", key="audio_apply_names"):
            title, mdate = _header_fields(uploaded.name)
            _apply_transcript(to_teams_transcript(
                result, speaker_names=_speaker_names(result), title=title, meeting_date=mdate,
            ))
            st.rerun()
        st.caption("Aplicar os nomes regera o texto a partir do áudio e descarta edições manuais feitas no campo acima.")
