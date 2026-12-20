# ui/input_area.py
import streamlit as st
from services.file_ingest import load_transcript
from services.preprocessor_service import preprocess_transcript
from services.audio_transcription import AUDIO_EXTENSIONS, is_audio_filename


def update_transcript():
    st.session_state.transcript_text = st.session_state.transcript_input


def render_input_area():
    with st.container():
        st.markdown("### 📥 Transcrição")
        st.text_area(
            "Cole aqui a transcrição da reunião",
            value=st.session_state.transcript_text,
            height=250,
            key="transcript_input",
            on_change=update_transcript,
            label_visibility="collapsed"
        )
        col_up, col_btn = st.columns([1, 1])
        with col_up:
            uploaded = st.file_uploader(
                "Ou envie um arquivo (texto ou áudio)",
                type=["txt", "docx", "pdf", *AUDIO_EXTENSIONS],
                label_visibility="collapsed",
                help="Texto: .txt, .docx, .pdf. Áudio: .mp3, .m4a, .wav, .ogg, .webm, .flac, .mp4 "
                     "(transcrito com identificação de falantes).",
            )
            # Áudio não vira texto aqui: o painel abaixo das colunas pede
            # consentimento e transcreve sob demanda (ui/audio_input.py).
            audio_upload = uploaded if uploaded and is_audio_filename(uploaded.name) else None
            if audio_upload:
                uploaded = None
            # FIX: só limpa o hub quando um arquivo NOVO é carregado.
            # Usar o nome+tamanho como chave para detectar mudança real —
            # evita que o rerun pós-pipeline apague o hub ao re-avaliar o widget.
            if uploaded:
                _file_key = f"{uploaded.name}_{uploaded.size}"
                if st.session_state.get("_last_uploaded_file") != _file_key:
                    st.session_state["_last_uploaded_file"] = _file_key
                    st.session_state.transcript_text = load_transcript(uploaded)
                    st.session_state.pop("pp_result", None)
                    st.session_state.pop("curated_clean", None)
                    st.session_state.pop("hub", None)

        with col_btn:
            if st.button("🧹 Pré‑processar Transcrição (sem LLM)"):
                if st.session_state.transcript_text.strip():
                    pp = preprocess_transcript(st.session_state.transcript_text)
                    st.session_state.pp_result = pp
                    st.session_state.curated_clean = pp.clean_text
                    st.success("Pré‑processamento concluído!")

        if audio_upload:
            from ui.audio_input import render_audio_panel
            render_audio_panel(audio_upload)

        if "pp_result" in st.session_state:
            pp = st.session_state.pp_result
            st.markdown("#### 🧹 Curadoria da Transcrição")
            st.markdown(
                f"Fillers removidos: {pp.fillers_removed} | "
                f"Artefatos: {pp.artifact_turns} | "
                f"Repetições: {pp.repetitions_collapsed}"
            )
            for issue in pp.metadata_issues:
                st.warning(issue)
            col_orig, col_clean = st.columns(2)
            with col_orig:
                st.markdown("**Original**")
                st.text_area("orig", st.session_state.transcript_text, height=200, disabled=True)
            with col_clean:
                st.markdown("**Pré‑processada (editável)**")
                curated = st.text_area("clean", st.session_state.curated_clean, height=200, key="curated_edit")
                st.session_state.curated_clean = curated
            if st.button("✅ Usar texto curado no pipeline"):
                st.session_state.transcript_text = st.session_state.curated_clean
                st.success("Texto curado definido como transcrição principal.")

        return st.button("🚀 Gerar Análise", type="primary", use_container_width=True)
