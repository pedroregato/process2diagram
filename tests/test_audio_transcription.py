# tests/test_audio_transcription.py
"""Porta 1 da captura de fala: services/audio_transcription.py.

O ponto mais importante é a compatibilidade da saída com os parsers que já
existem — o formato "[00:00:12] Nome: texto" dá 0 turnos neles, por isso a
saída imita a transcrição do Teams.
"""
from datetime import date

import pytest

from services import audio_transcription as at
from modules.transcript_preprocessor import (
    infer_title_and_date_from_header,
    _parse_teams_transcript,
)
from modules.transcript_time_parser import parse_turn_spans


def _deepgram_payload():
    return {
        "metadata": {"duration": 3725.4},
        "results": {
            "channels": [{"alternatives": [{"transcript": "texto corrido"}]}],
            "utterances": [
                {"start": 1.2, "end": 4.0, "speaker": 0, "transcript": "Bom dia a todos."},
                {"start": 4.5, "end": 7.0, "speaker": 0, "transcript": "Vamos começar pela pauta."},
                {"start": 8.0, "end": 12.0, "speaker": 1, "transcript": "Eu trouxe o fluxo de aprovação."},
                {"start": 3700.0, "end": 3710.0, "speaker": 0, "transcript": "Encerrando então."},
                {"start": 3711.0, "end": 3712.0, "speaker": 1, "transcript": "  "},
            ],
        },
    }


def test_parse_deepgram_utterances():
    r = at._parse_deepgram(_deepgram_payload())
    assert r.ok
    assert r.duration_s == pytest.approx(3725.4)
    assert len(r.utterances) == 4          # utterance vazia descartada
    assert r.speakers == [0, 1]


def test_parse_deepgram_fallback_to_channel_text():
    data = _deepgram_payload()
    data["results"]["utterances"] = []
    r = at._parse_deepgram(data)
    assert r.ok and r.utterances[0].text == "texto corrido"


def test_parse_deepgram_empty_is_error():
    r = at._parse_deepgram({"results": {}})
    assert not r.ok and r.error


def test_teams_format_is_read_by_existing_parsers():
    r = at._parse_deepgram(_deepgram_payload())
    text = at.to_teams_transcript(
        r,
        speaker_names={0: "Pedro Soares", 1: "Maria Lima"},
        title="Reunião de kick-off Aurora",
        meeting_date=date(2026, 12, 6),
    )
    # Falas consecutivas do mesmo falante viram um turno só
    assert text.count("Pedro Soares   ") == 2
    assert "Bom dia a todos. Vamos começar pela pauta." in text
    # Horário acima de 1h usa H:MM:SS
    assert "Pedro Soares   1:01:40" in text

    spans = parse_turn_spans(text)
    assert [s.speaker for s in spans] == ["Pedro Soares", "Maria Lima", "Pedro Soares"]

    _header, turns, _issues = _parse_teams_transcript(text)
    assert len(turns) == 3

    title, d = infer_title_and_date_from_header(text)
    assert title == "Reunião de kick-off Aurora"
    assert d == date(2026, 12, 6)


def test_default_speaker_labels():
    r = at._parse_deepgram(_deepgram_payload())
    text = at.to_teams_transcript(r)
    assert text.startswith("Falante 1   0:01")
    assert "Falante 2   0:08" in text


def test_speaker_samples_truncates():
    r = at.TranscriptionResult(utterances=[at.Utterance(0, 1, 0, "x" * 300)])
    assert at.speaker_samples(r, max_chars=10)[0].endswith("…")


@pytest.mark.parametrize("name,expected", [
    ("reuniao.MP3", True), ("a.m4a", True), ("a.wav", True),
    ("a.txt", False), ("semextensao", False),
])
def test_is_audio_filename(name, expected):
    assert at.is_audio_filename(name) is expected


def test_transcribe_requires_key_and_audio():
    assert "Chave" in at.transcribe_deepgram(b"x", "").error
    assert "vazio" in at.transcribe_deepgram(b"", "k" * 20).error


class _Resp:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def test_transcribe_sends_expected_request(monkeypatch):
    import httpx
    seen = {}

    def fake_post(url, params, headers, content, timeout):
        seen.update(url=url, params=params, headers=headers, content=content)
        return _Resp(200, _deepgram_payload())

    monkeypatch.setattr(httpx, "post", fake_post)
    r = at.transcribe_deepgram(b"audio", " secret-key-123 ", mimetype="audio/wav", language="pt-BR")
    assert r.ok
    assert seen["url"] == at.DEEPGRAM_URL
    assert seen["params"]["model"] == "nova-3"
    assert seen["params"]["diarize"] == "true"
    assert seen["params"]["language"] == "pt-BR"
    assert seen["headers"]["Authorization"] == "Token secret-key-123"
    assert seen["headers"]["Content-Type"] == "audio/wav"


@pytest.mark.parametrize("status,fragment", [(401, "inválida"), (402, "créditos"), (500, "HTTP 500")])
def test_transcribe_http_errors_fail_open(monkeypatch, status, fragment):
    import httpx
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(status))
    r = at.transcribe_deepgram(b"audio", "k" * 20)
    assert not r.ok and fragment in r.error


def test_transcribe_network_error_fail_open(monkeypatch):
    import httpx

    def boom(*a, **k):
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(httpx, "post", boom)
    r = at.transcribe_deepgram(b"audio", "k" * 20)
    assert not r.ok and "ConnectTimeout" in r.error


def test_api_key_never_in_error(monkeypatch):
    import httpx
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(403))
    r = at.transcribe_deepgram(b"audio", "super-secret-key-xyz")
    assert "super-secret" not in r.error
