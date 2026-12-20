# services/audio_transcription.py
# ─────────────────────────────────────────────────────────────────────────────
# Porta 1 da camada de captura de fala: áudio gravado → transcrição com
# falantes, no MESMO formato que o pipeline já lê (estilo Microsoft Teams).
#
# Por que o formato Teams: modules/transcript_preprocessor.py
# (_parse_teams_transcript / infer_title_and_date_from_header) e
# modules/transcript_time_parser.py (parse_turn_spans) só reconhecem turnos no
# formato "Nome   M:SS" seguido da fala na linha de baixo, e só inferem data
# escrita por extenso ("6 de dezembro de 2026"). O formato
# "[00:00:12] Nome: texto" dá 0 turnos nesses parsers — por isso a saída daqui
# imita o Teams em vez de inventar um formato novo.
#
# Provedor inicial: Deepgram Nova-3 (pré-gravado, diarização inclusa no preço).
# A interface (TranscriptionResult / Utterance) não depende do provedor, para
# que outro (AssemblyAI, Whisper local) entre depois sem mexer na UI.
#
# Segurança: o áudio SAI da máquina do usuário (Streamlit Cloud → Deepgram).
# A UI exige confirmação explícita antes de enviar. A chave nunca é logada, e
# o conteúdo do áudio nunca é logado. Fail-open: erros viram
# TranscriptionResult.error, nunca exceção para a UI.
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

log = logging.getLogger(__name__)

DEEPGRAM_URL = "https://api.deepgram.com/v1/listen"
DEEPGRAM_MODEL = "nova-3"
_TIMEOUT_S = 600.0  # reunião longa: Deepgram responde em segundos, mas o upload pode demorar

# Extensões aceitas no uploader do Pipeline → mimetype enviado ao provedor.
AUDIO_MIMETYPES: dict[str, str] = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "mp4": "video/mp4",
    "ogg": "audio/ogg",
    "webm": "audio/webm",
    "flac": "audio/flac",
}
AUDIO_EXTENSIONS: tuple[str, ...] = tuple(AUDIO_MIMETYPES)

# Idiomas oferecidos na UI → código do Deepgram (Nova-3 aceita pt, pt-BR, pt-PT).
LANGUAGES: dict[str, str] = {
    "Português (Brasil)": "pt-BR",
    "Português (Portugal)": "pt-PT",
    "Inglês": "en",
    "Espanhol": "es",
}

_MONTHS_PT = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


@dataclass
class Utterance:
    start: float   # segundos desde o início do áudio
    end: float
    speaker: int   # índice do provedor (0, 1, 2...)
    text: str


@dataclass
class TranscriptionResult:
    utterances: list[Utterance] = field(default_factory=list)
    duration_s: float = 0.0
    provider: str = "deepgram"
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.utterances)

    @property
    def speakers(self) -> list[int]:
        return sorted({u.speaker for u in self.utterances})


def is_audio_filename(name: str) -> bool:
    return name.lower().rsplit(".", 1)[-1] in AUDIO_MIMETYPES if "." in name else False


def mimetype_for(name: str) -> str:
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    return AUDIO_MIMETYPES.get(ext, "application/octet-stream")


def default_speaker_label(speaker: int) -> str:
    return f"Falante {speaker + 1}"


# ── Provedor: Deepgram ────────────────────────────────────────────────────────

def _parse_deepgram(data: dict) -> TranscriptionResult:
    results = data.get("results") or {}
    duration = float((data.get("metadata") or {}).get("duration") or 0.0)
    utts: list[Utterance] = []
    for u in results.get("utterances") or []:
        text = (u.get("transcript") or "").strip()
        if not text:
            continue
        utts.append(Utterance(
            start=float(u.get("start") or 0.0),
            end=float(u.get("end") or 0.0),
            speaker=int(u.get("speaker") or 0),
            text=text,
        ))
    if not utts:
        # Sem utterances (ex.: áudio curtíssimo) — cai para o texto corrido,
        # atribuído a um único falante.
        try:
            alt = results["channels"][0]["alternatives"][0]
            text = (alt.get("transcript") or "").strip()
        except (KeyError, IndexError, TypeError):
            text = ""
        if text:
            utts.append(Utterance(start=0.0, end=duration, speaker=0, text=text))
    if not utts:
        return TranscriptionResult(duration_s=duration, error="Nenhuma fala reconhecida no áudio.")
    return TranscriptionResult(utterances=utts, duration_s=duration)


def transcribe_deepgram(
    audio: bytes,
    api_key: str,
    *,
    mimetype: str = "audio/mpeg",
    language: str = "pt-BR",
) -> TranscriptionResult:
    """Envia o áudio ao Deepgram Nova-3 (pré-gravado) com diarização.

    Nunca lança: qualquer falha volta em TranscriptionResult.error.
    """
    if not api_key or not api_key.strip():
        return TranscriptionResult(error="Chave do Deepgram não configurada.")
    if not audio:
        return TranscriptionResult(error="Arquivo de áudio vazio.")
    try:
        import httpx
        resp = httpx.post(
            DEEPGRAM_URL,
            params={
                "model": DEEPGRAM_MODEL,
                "language": language,
                "diarize": "true",
                "utterances": "true",
                "punctuate": "true",
                "smart_format": "true",
            },
            headers={
                "Authorization": f"Token {api_key.strip()}",
                "Content-Type": mimetype,
            },
            content=audio,
            timeout=_TIMEOUT_S,
        )
    except Exception as e:  # rede, timeout, httpx ausente
        log.warning("Deepgram: falha de conexão (%s)", type(e).__name__)
        return TranscriptionResult(error=f"Falha ao contatar o Deepgram ({type(e).__name__}).")

    if resp.status_code == 401:
        return TranscriptionResult(error="Chave do Deepgram inválida (HTTP 401).")
    if resp.status_code == 402:
        return TranscriptionResult(error="Conta do Deepgram sem créditos (HTTP 402).")
    if resp.status_code >= 400:
        log.warning("Deepgram: HTTP %s", resp.status_code)
        return TranscriptionResult(error=f"Deepgram recusou o áudio (HTTP {resp.status_code}).")
    try:
        return _parse_deepgram(resp.json())
    except Exception as e:
        log.warning("Deepgram: resposta inesperada (%s)", type(e).__name__)
        return TranscriptionResult(error="Resposta inesperada do Deepgram.")


# ── Formatação no estilo Teams ────────────────────────────────────────────────

def _fmt_ts(seconds: float) -> str:
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def format_date_pt(d: date) -> str:
    return f"{d.day} de {_MONTHS_PT[d.month - 1]} de {d.year}"


def to_teams_transcript(
    result: TranscriptionResult,
    *,
    speaker_names: Optional[dict[int, str]] = None,
    title: str = "",
    meeting_date: Optional[date] = None,
) -> str:
    """Converte o resultado em texto no formato da transcrição do Teams:

        <título>
        <6 de dezembro de 2026>

        Nome   0:12
        fala...

    Falas consecutivas do mesmo falante viram um único turno.
    """
    names = speaker_names or {}
    lines: list[str] = []
    if title.strip():
        lines.append(title.strip())
    if meeting_date:
        lines.append(format_date_pt(meeting_date))
    if lines:
        lines.append("")

    turns: list[tuple[int, float, list[str]]] = []
    for u in result.utterances:
        if turns and turns[-1][0] == u.speaker:
            turns[-1][2].append(u.text)
        else:
            turns.append((u.speaker, u.start, [u.text]))

    for spk, start, texts in turns:
        name = (names.get(spk) or "").strip() or default_speaker_label(spk)
        # Dois espaços entre nome e horário: é o separador que _SPEAKER_LINE_PAT exige.
        lines.append(f"{name}   {_fmt_ts(start)}")
        lines.append(" ".join(texts))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def speaker_samples(result: TranscriptionResult, max_chars: int = 140) -> dict[int, str]:
    """Primeira fala de cada falante, para ajudar o usuário a dar nome às vozes."""
    out: dict[int, str] = {}
    for u in result.utterances:
        if u.speaker not in out:
            out[u.speaker] = u.text if len(u.text) <= max_chars else u.text[:max_chars].rstrip() + "…"
    return out
