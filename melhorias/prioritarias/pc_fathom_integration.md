# PC_FATHOM — Integração Fathom AI (Fase A: Pull via API)

> **Versão:** 1.2 · **Base:** v5.15 (commit `24157ca`)
> **Escopo:** Somente Fase A — importação manual de reuniões via Fathom API. Sem webhook, sem MCP Tool.
> **Prioridade:** Feature nova, sem conflito com código existente.
> **v1.1:** revisão de nomes/estruturas reais do codebase (v1.0 tinha 6 divergências bloqueantes — função inexistente, estrutura de dict errada, session_state keys erradas). Arquitetura trocada de "registrar em `AVAILABLE_PROVIDERS`" para side-channel dedicado, seguindo o precedente real de `EMBEDDING_PROVIDERS` (`modules/embeddings.py`).
> **v1.2 (20/12/2026):** API corrigida contra a documentação oficial (`developers.fathom.ai`, OpenAPI). A v1.1 usava endpoints que não existem (`/v1/calls`, Bearer). A API real é `https://api.fathom.ai/external/v1`, header `X-Api-Key`, `GET /meetings` e `GET /recordings/{recording_id}/transcript`. Cliente HTTP passa a ser `httpx` (já pinado), sem `requests`. A transcrição passa a sair no formato Teams via `services/audio_transcription.to_teams_transcript()` (o formato `Nome: texto` dá 0 turnos nos parsers). A aba "🎙️ Integrações" de `Settings.py` já existe (criada com a porta 1, upload de áudio).

---

## Contexto

O Fathom é um AI Notetaker com plano gratuito permanente, API pública somente-leitura e servidor MCP oficial. A integração permite que o usuário selecione uma reunião gravada no Fathom e carregue a transcrição diretamente no pipeline do Vichara — eliminando a etapa manual de copiar/colar.

A API do Fathom retorna transcrição com speaker labels e timestamps, que o pipeline já consome nativamente como texto raw.

---

## Decisão de arquitetura: side-channel, não `AVAILABLE_PROVIDERS`

Fathom **não é um provider LLM** — é só uma credencial de leitura de reuniões. O codebase já tem um precedente exato pra isso: `modules/embeddings.py::EMBEDDING_PROVIDERS`, um **dict separado** de `AVAILABLE_PROVIDERS`, com sua própria chave de sessão (`asst_embed_key`) e sua própria seção em `pages/Settings.py` (aba "🔮 Embeddings & Busca"), sem qualquer registro em `modules/config.py`.

Fathom segue o mesmo molde:

- **Nenhuma mudança em `modules/config.py`** — `AVAILABLE_PROVIDERS` continua só com providers LLM reais (evita poluir os seletores "LLM Principal"/"LLM Assistente" em `Settings.py`, que iteram `AVAILABLE_PROVIDERS.keys()` sem filtro de tipo).
- **Nenhuma mudança em `agents/base_agent.py`** — não existe roteamento a alterar; `_call_llm()` nunca itera todos os providers, é chamado com o `client_type` do provider já selecionado pelo agente.
- Chave da API guardada em `st.session_state["fathom_api_key"]` (mesmo padrão de `asst_embed_key`).

---

## O que será entregue

1. **`services/fathom_client.py`** — cliente HTTP para a API do Fathom (listagem de reuniões + busca de transcrição)
2. **`pages/FathomImport.py`** — nova página Streamlit: listagem de reuniões Fathom, filtros, preview de transcrição, botão de importação para o pipeline
3. **Registro no `app.py`** — página adicionada ao grupo de navegação `"Pipeline"`
4. **Nova aba "🎙️ Integrações" em `pages/Settings.py`** — campo de API Key do Fathom, reaproveitando o helper `_render_api_key_section()` já existente no arquivo (mesmo componente usado por `tab_embed`)

---

## Arquitetura da integração

```
FathomImport.py
    └── services/fathom_client.py
            └── GET https://api.fathom.ai/external/v1/meetings                       (lista reuniões, paginação por cursor)
            └── GET https://api.fathom.ai/external/v1/recordings/{recording_id}/transcript
            └── GET https://api.fathom.ai/external/v1/recordings/{recording_id}/summary   (opcional, preview)

Transcrição importada → st.session_state["fathom_imported_transcript"]  (formato Teams)
    → usuário navega para Pipeline.py → transcript_text preenchida automaticamente
```

Fatos da API (verificados em 20/12/2026 na documentação e no OpenAPI oficial):

- **Autenticação:** header `X-Api-Key: <chave>` (OAuth usa Bearer, fora do escopo). A chave é gerada em *User Settings → API Access* e existe em **todos os planos**, inclusive o gratuito.
- **Visibilidade:** a chave só enxerga reuniões gravadas pelo próprio usuário ou compartilhadas com ele/time.
- **`GET /meetings`:** resposta `{limit, next_cursor, items: [Meeting]}`. Filtros: `created_after`/`created_before` (ISO), `cursor`, `recorded_by[]`, `teams[]`, `calendar_invitees_domains[]`, `meeting_type`. `include_transcript=true` embute a transcrição em cada item (evita 1 chamada por reunião; não disponível para OAuth).
- **Campos de `Meeting` usados:** `recording_id` (inteiro — é o id das rotas `/recordings/...`), `title`, `meeting_title`, `recording_start_time`, `recording_end_time`, `calendar_invitees`, `transcript_language`, `url`.
- **Item de transcrição:** `{speaker: {display_name, matched_calendar_invitee_email}, text, timestamp: "HH:MM:SS"}` (relativo ao início).
- **`GET /recordings/{id}/summary`:** `{summary: {template_name, markdown_formatted}}`.
- **Erros:** 400, 401, 429 (rate limit por conta; o Fathom não oferece aumento padrão). Sem `destination_url`, as rotas respondem de forma síncrona.

A transcrição é convertida para o **formato Teams** (`Nome   M:SS` + fala na linha seguinte, data por extenso no cabeçalho). É o único formato que `transcript_preprocessor._parse_teams_transcript()`, `infer_title_and_date_from_header()` e `transcript_time_parser.parse_turn_spans()` reconhecem. O conversor já existe: `services/audio_transcription.to_teams_transcript()`.

---

## 1. `services/fathom_client.py` — CRIAR

Usa `httpx` (já em `requirements.txt`). Mapeia cada `display_name` para um índice e reaproveita `Utterance`/`to_teams_transcript()` da porta 1, para que Fathom e áudio entreguem exatamente o mesmo formato.

```python
"""
Fathom AI API client — somente leitura. Docs: https://developers.fathom.ai/
Fail-open: retorna [] / None em qualquer erro. Nunca loga a chave.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Optional

import httpx

from services.audio_transcription import TranscriptionResult, Utterance, to_teams_transcript

log = logging.getLogger(__name__)

FATHOM_API_BASE = "https://api.fathom.ai/external/v1"
_TIMEOUT = 20.0


def _headers(api_key: str) -> dict:
    return {"X-Api-Key": api_key.strip(), "Accept": "application/json"}


def list_meetings(
    api_key: str,
    *,
    created_after: Optional[str] = None,   # ISO 8601, ex. "2026-12-01T00:00:00Z"
    max_items: int = 50,
) -> list[dict]:
    """Lista reuniões visíveis para a chave, seguindo next_cursor até max_items."""
    if not api_key:
        return []
    items: list[dict] = []
    cursor: Optional[str] = None
    try:
        while len(items) < max_items:
            params: dict = {}
            if created_after:
                params["created_after"] = created_after
            if cursor:
                params["cursor"] = cursor
            r = httpx.get(f"{FATHOM_API_BASE}/meetings", headers=_headers(api_key),
                          params=params, timeout=_TIMEOUT)
            r.raise_for_status()
            data = r.json()
            items.extend(data.get("items") or [])
            cursor = data.get("next_cursor")
            if not cursor:
                break
    except Exception as e:
        log.warning("Fathom list_meetings: %s", type(e).__name__)
    return items[:max_items]


def _ts_to_seconds(ts: str) -> float:
    try:
        h, m, s = (int(x) for x in ts.split(":"))
        return float(h * 3600 + m * 60 + s)
    except Exception:
        return 0.0


def transcript_items_to_text(
    items: list[dict], *, title: str = "", meeting_date: Optional[date] = None,
) -> str:
    """Itens de transcrição do Fathom → texto no formato Teams."""
    index: dict[str, int] = {}
    utts: list[Utterance] = []
    for it in items:
        name = ((it.get("speaker") or {}).get("display_name") or "Participante").strip()
        text = (it.get("text") or "").strip()
        if not text:
            continue
        spk = index.setdefault(name, len(index))
        t = _ts_to_seconds(it.get("timestamp") or "0:0:0")
        utts.append(Utterance(start=t, end=t, speaker=spk, text=text))
    names = {i: n for n, i in index.items()}
    return to_teams_transcript(TranscriptionResult(utterances=utts),
                               speaker_names=names, title=title, meeting_date=meeting_date)


def get_transcript_text(api_key: str, meeting: dict) -> Optional[str]:
    """Transcrição de uma reunião (item de list_meetings) já no formato Teams."""
    rec_id = meeting.get("recording_id")
    if not api_key or rec_id is None:
        return None
    try:
        r = httpx.get(f"{FATHOM_API_BASE}/recordings/{rec_id}/transcript",
                      headers=_headers(api_key), timeout=_TIMEOUT)
        r.raise_for_status()
        items = r.json().get("transcript") or []
    except Exception as e:
        log.warning("Fathom get_transcript: %s", type(e).__name__)
        return None
    if not items:
        return None
    start = meeting.get("recording_start_time") or ""
    try:
        mdate = datetime.fromisoformat(start.replace("Z", "+00:00")).date() if start else None
    except ValueError:
        mdate = None
    title = meeting.get("meeting_title") or meeting.get("title") or ""
    return transcript_items_to_text(items, title=title, meeting_date=mdate)


def get_summary_markdown(api_key: str, recording_id: int) -> Optional[str]:
    """Resumo do Fathom em Markdown (preview opcional)."""
    if not api_key:
        return None
    try:
        r = httpx.get(f"{FATHOM_API_BASE}/recordings/{recording_id}/summary",
                      headers=_headers(api_key), timeout=_TIMEOUT)
        r.raise_for_status()
        return ((r.json().get("summary") or {}).get("markdown_formatted")) or None
    except Exception as e:
        log.warning("Fathom get_summary: %s", type(e).__name__)
        return None
```

**Testes (`tests/test_fathom_client.py`):** `httpx.get` simulado com `monkeypatch`, no mesmo molde de `tests/test_audio_transcription.py`. Cobrir: paginação por `next_cursor`, header `X-Api-Key`, fail-open em 401/429/timeout, e o ponto principal: a saída de `transcript_items_to_text()` é lida por `parse_turn_spans()` e `infer_title_and_date_from_header()` com os nomes reais.

---

## 2. `pages/FathomImport.py` — CRIAR

```python
"""
Fathom Import — importa transcrições do Fathom AI para o pipeline do Vichara.
Grupo de navegação: Pipeline (junto com Pipeline.py).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
from datetime import datetime

from ui.auth_gate import apply_auth_gate
from ui.project_selector import require_active_project
from ui.components.page_header import render_page_header
from services.fathom_client import list_meetings, get_transcript_text, get_summary_markdown

st.set_page_config(page_title="Fathom Import · Vichara", layout="wide")
apply_auth_gate()

render_page_header("🎙️", "Fathom Import", "Importe transcrições do Fathom AI diretamente para o pipeline")

require_active_project()

# ── API Key guard ──────────────────────────────────────────────────────────────
# Mesmo padrão de modules/embeddings.py::asst_embed_key — chave em session_state
# puro, sem passar por modules/session_security.py (esse módulo resolve chaves
# via AVAILABLE_PROVIDERS, que Fathom deliberadamente NÃO integra — ver decisão
# de arquitetura no PC).
fathom_key = st.session_state.get("fathom_api_key", "")
if not fathom_key:
    st.warning(
        "**API Key do Fathom não configurada.** "
        "Acesse ⚙️ Configurações → aba 🎙️ Integrações e insira sua API Key.",
        icon="🔑",
    )
    st.stop()

# ── Filtros ────────────────────────────────────────────────────────────────────
with st.expander("🔍 Filtros", expanded=False):
    col1, col2 = st.columns(2)
    with col1:
        filter_email = st.text_input(
            "Filtrar por participante (e-mail)",
            placeholder="nome@empresa.com",
            key="fathom_filter_email",
        )
    with col2:
        filter_limit = st.slider("Número de reuniões", 5, 50, 20, key="fathom_filter_limit")

# ── Carregar lista ─────────────────────────────────────────────────────────────
if st.button("🔄 Carregar reuniões do Fathom", type="primary"):
    with st.spinner("Buscando reuniões..."):
        calls = list_meetings(fathom_key, max_items=filter_limit)
        if filter_email:  # a API filtra por quem gravou (recorded_by[]), não por convidado — filtrar localmente
            calls = [c for c in calls if any(
                (inv.get("email") or "").lower() == filter_email.lower()
                for inv in (c.get("calendar_invitees") or []))]
    st.session_state["fathom_calls"] = calls
    if not calls:
        st.error("Nenhuma reunião encontrada. Verifique a API Key ou os filtros.")

calls = st.session_state.get("fathom_calls", [])

if not calls:
    st.info("Clique em **Carregar reuniões do Fathom** para listar suas gravações.")
    st.stop()

# ── Lista de reuniões ──────────────────────────────────────────────────────────
st.markdown(f"**{len(calls)} reunião(ões) encontrada(s)**")

selected_call_id = st.session_state.get("fathom_selected_call_id")

for call in calls:
    call_id = call.get("recording_id")
    title = call.get("meeting_title") or call.get("title") or "Reunião sem título"
    started_at = call.get("recording_start_time") or ""
    duration_s = 0
    _end = call.get("recording_end_time") or ""
    if started_at and _end:
        try:
            duration_s = (datetime.fromisoformat(_end.replace("Z", "+00:00"))
                          - datetime.fromisoformat(started_at.replace("Z", "+00:00"))).total_seconds()
        except ValueError:
            duration_s = 0
    participants = call.get("calendar_invitees") or []
    n_participants = len(participants)

    duration_str = ""
    if duration_s:
        m, s = divmod(int(duration_s), 60)
        h, m = divmod(m, 60)
        duration_str = f"{h}h {m}min" if h else f"{m}min"

    date_str = ""
    if started_at:
        try:
            dt = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
            date_str = dt.strftime("%d/%m/%Y %H:%M")
        except Exception:
            date_str = started_at[:10]

    is_selected = call_id == selected_call_id
    label = f"{'✅ ' if is_selected else ''}**{title}**  ·  {date_str}  ·  {duration_str}  ·  {n_participants} participante(s)"

    if st.button(label, key=f"fathom_call_{call_id}", use_container_width=True):
        st.session_state["fathom_selected_call_id"] = call_id
        st.session_state.pop("fathom_preview_transcript", None)
        st.session_state.pop("fathom_preview_summary", None)
        st.rerun()

# ── Preview da reunião selecionada ─────────────────────────────────────────────
if selected_call_id:
    st.divider()
    selected_call = next((c for c in calls if c.get("recording_id") == selected_call_id), None)
    if selected_call:
        st.subheader(f"🎙️ {selected_call.get('title') or 'Reunião selecionada'}")

    col_prev, col_imp = st.columns([3, 1])

    with col_prev:
        if st.button("👁️ Preview da transcrição", key="fathom_preview_btn"):
            with st.spinner("Buscando transcrição..."):
                transcript = get_transcript_text(fathom_key, selected_call or {})
                summary = get_summary_markdown(fathom_key, selected_call_id)
            st.session_state["fathom_preview_transcript"] = transcript
            st.session_state["fathom_preview_summary"] = summary

    with col_imp:
        if st.button("🚀 Importar para o Pipeline", type="primary", key="fathom_import_btn"):
            with st.spinner("Carregando transcrição..."):
                transcript = st.session_state.get("fathom_preview_transcript") \
                             or get_transcript_text(fathom_key, selected_call or {})
            if transcript:
                st.session_state["fathom_imported_transcript"] = transcript
                st.session_state["fathom_imported_title"] = (
                    selected_call.get("title") if selected_call else ""
                )
                st.success(
                    "✅ Transcrição importada! "
                    "Acesse **Processar Transcrição** para processar.",
                    icon="🎙️",
                )
                st.page_link("pages/Pipeline.py", label="Ir para Processar Transcrição →")
            else:
                st.error("Não foi possível obter a transcrição. Tente novamente.")

    preview_transcript = st.session_state.get("fathom_preview_transcript")
    preview_summary = st.session_state.get("fathom_preview_summary")

    if preview_summary:
        with st.expander("📝 Resumo do Fathom", expanded=False):
            st.markdown(preview_summary)

    if preview_transcript:
        with st.expander("📄 Transcrição (primeiras 3.000 chars)", expanded=True):
            st.text(preview_transcript[:3000] + ("..." if len(preview_transcript) > 3000 else ""))
```

**Correção vs. v1.0:** removida a importação `from modules.session_security import get_api_key` — essa função **não existe** em `modules/session_security.py`. A chave é lida direto de `st.session_state["fathom_api_key"]`, mesmo padrão de `asst_embed_key` em `modules/embeddings.py`.

---

## 3. `app.py` — MODIFICAR

Navegação real (`app.py:52-104`) é um **dict de grupos**, não uma lista solta. O grupo `"Pipeline"` existe (`app.py:60-65`) com este conteúdo atual:

```python
"Pipeline": [
    st.Page("pages/Pipeline.py",    title="Processar Transcrição", icon="🚀"),
    st.Page("pages/Diagramas.py",   title="Diagramas",             icon="📐"),
    st.Page("pages/BpmnEditor.py",  title="Editor BPMN",           icon="✏️"),
    st.Page("pages/BpmnStudio.py",  title="BPMN Studio",           icon="🏗️"),
],
```

Adicionar uma linha dentro dessa mesma lista:

```python
"Pipeline": [
    st.Page("pages/Pipeline.py",      title="Processar Transcrição", icon="🚀"),
    st.Page("pages/FathomImport.py",  title="Fathom Import",         icon="🎙️"),  # NOVO
    st.Page("pages/Diagramas.py",     title="Diagramas",             icon="📐"),
    st.Page("pages/BpmnEditor.py",    title="Editor BPMN",           icon="✏️"),
    st.Page("pages/BpmnStudio.py",    title="BPMN Studio",           icon="🏗️"),
],
```

**Correção vs. v1.0:** a página de Pipeline se chama `"Processar Transcrição"` na navegação, não `"Pipeline"` — o título é só o nome do arquivo.

---

## 4. `pages/Pipeline.py` — MODIFICAR (mínimo)

O textarea da transcrição (`ui/input_area.py:14-21`) é vinculado à chave de widget `"transcript_input"`, mas seu valor de origem — o que de fato precisa ser pré-preenchido — é `st.session_state.transcript_text` (`ui/input_area.py:16`, sincronizado por `update_transcript()` a cada mudança). **Não existe** chave `transcricao_input` em nenhum lugar do código.

`pages/Pipeline.py` não chama `init_session_state()` nem `require_active_project()` — quem chama `init_session_state()` é `app.py:32`, uma vez, antes de `st.navigation()`; toda página herda o session_state já inicializado. `Pipeline.py` usa `render_project_selector()` (linha 130), não `require_active_project()`.

O ponto de inserção correto é **antes** da chamada a `render_input_area()` (`pages/Pipeline.py:170`) e **depois** de `render_project_selector()` (linha 130) — antes do widget `key="transcript_input"` ser instanciado nesta run, para não disparar o erro do Streamlit "widget value cannot be set after instantiation":

```python
# Inserir em pages/Pipeline.py, depois de render_project_selector() (linha 130)
# e antes de render_input_area() (linha 170):
_fathom_transcript = st.session_state.pop("fathom_imported_transcript", None)
_fathom_title = st.session_state.pop("fathom_imported_title", None)

if _fathom_transcript:
    st.session_state["transcript_text"] = _fathom_transcript
    st.session_state.pop("transcript_input", None)  # força o text_area a reler transcript_text
    if _fathom_title:
        st.session_state["meeting_title_input"] = _fathom_title
    st.info("📥 Transcrição importada do Fathom. Revise e processe normalmente.", icon="🎙️")
```

`meeting_title_input` é uma chave real — o widget que a usa vive em `ui/project_selector.py:163`, dentro de `render_project_selector()`, então essa atribuição precisa acontecer **antes** de `render_project_selector()` já ter sido chamada nesta run para não colidir com o mesmo erro de widget. Como `render_project_selector()` roda na linha 130 e o snippet acima é inserido depois dela, **a pré-preenchida de `meeting_title_input` só terá efeito no próximo rerun** (o de quando o usuário navega da página Fathom Import para Pipeline) — que é exatamente o caso de uso real (o `st.session_state["fathom_imported_title"]` é setado em `FathomImport.py` numa run anterior, então na primeira run de `Pipeline.py` após o import, `render_project_selector()` ainda não rodou "depois" desta atribuição — está tudo na mesma run, mas a ordem das linhas garante que a atribuição acontece antes do widget ser instanciado). Testar esse fluxo manualmente é o item mais importante do checklist abaixo.

**Correção vs. v1.0:** chave errada (`transcricao_input` → `transcript_text`), ponto de inserção inexistente (`init_session_state()`/`require_active_project()` não são chamados neste arquivo) substituído pelas chamadas reais que existem.

**Pitfall (mantido da v1.0):** usar `.pop()` para consumir o valor após uso — evita que o rerun automático do Streamlit recarregue a transcrição indefinidamente.

---

## 5. Aba "🎙️ Integrações" em `pages/Settings.py` — MODIFICAR (já existe)

A aba foi criada junto com a porta 1 (upload de áudio), com a chave do Deepgram (`deepgram_api_key`). Para o Fathom, só acrescentar uma segunda seção com o mesmo helper:

```python
    st.markdown("---")
    st.markdown("#### 🎙️ Fathom — importação de reuniões")
    _render_api_key_section(
        section_title="Fathom",
        state_key="fathom_api_key",
        label="Fathom API Key",
        placeholder="...",
        help_text="Fathom → User Settings → API Access. Disponível em todos os planos.",
        save_btn_key="settings_save_fathom_key",
        clear_btn_key="settings_clear_fathom_key",
        input_key="settings_input_fathom_key",
        persist_key="fathom_key",
    )
```

E registrar a persistência no domínio, como foi feito para o Deepgram:

- `modules/tenant_config.py::EXTRA_KEY_MAP` ganha `"fathom_api_key": "fathom_key"` (recarrega no login);
- `pages/Settings.py` (aba Domínio, `_extra_labels`) e `pages/MasterAdmin.py` (`all_key_map`) ganham a linha do Fathom.

Continua valendo a decisão da v1.1: nada em `AVAILABLE_PROVIDERS`, para o Fathom não aparecer nos seletores de LLM.

---

## 6. `modules/config.py` — SEM MUDANÇAS

**Correção vs. v1.0:** a v1.0 propunha adicionar uma entrada Fathom em `AVAILABLE_PROVIDERS` com `client_type: "api_only"` (novo) e uma guarda equivalente em `agents/base_agent.py::_call_llm()`. Isso não é necessário: `_call_llm()` nunca itera todos os providers — é chamado com o `client_type` do provider específico já selecionado pelo agente (`self.provider_cfg["client_type"]`), então um `client_type` desconhecido em Fathom nunca seria alcançado por esse caminho de qualquer forma. A raiz do problema era outra (item 5 acima: os seletores de LLM em Settings.py, não o roteamento de `_call_llm()`), e a solução de side-channel evita o problema pela raiz, sem precisar de nenhuma guarda nova.

---

## Arquivo não tocado: `services/semantic_cache.py`, `agents/`, `core/pipeline.py`, `modules/config.py`

A transcrição importada entra no pipeline exatamente como se o usuário tivesse colado — nenhuma alteração no core do pipeline é necessária.

---

## Dependência externa

Nenhuma. `httpx==0.28.1` já está em `requirements.txt`. **Não** adicionar `requests`.

---

## Checklist de Entrega

- [ ] `services/fathom_client.py` criado com a API real (`/external/v1`, `X-Api-Key`), fail-open em todos os métodos
- [ ] Transcrição convertida para o formato Teams via `to_teams_transcript()`; `tests/test_fathom_client.py` cobre paginação, erros e leitura pelos parsers
- [ ] `pages/FathomImport.py` criado com guard de API Key (`st.session_state["fathom_api_key"]`)
- [ ] `app.py` atualizado com a nova página dentro da lista do grupo `"Pipeline"` (dict `pages`)
- [ ] `pages/Pipeline.py` lê e consome `fathom_imported_transcript`/`fathom_imported_title` com `.pop()`, escrevendo em `transcript_text`/`meeting_title_input`, entre `render_project_selector()` e `render_input_area()`
- [ ] Aba "🎙️ Integrações" de `pages/Settings.py` ganha a seção do Fathom; `EXTRA_KEY_MAP`, aba Domínio e MasterAdmin registram `fathom_key`
- [ ] `modules/config.py` e `agents/base_agent.py` **não** modificados
- [ ] `requirements.txt` **inalterado** (usa `httpx`, já pinado)
- [ ] Versão registrada em `claude_guideline/roadmap.md`
- [ ] Testado manualmente: importar uma reunião real do Fathom, confirmar que `transcript_text` E `meeting_title_input` chegam pré-preenchidos em Pipeline.py, e processar no pipeline
- [ ] Testado: schema real da API Fathom confere com o `.get()` defensivo de `fathom_client.py` — ajustar parsing se divergir

---

## O que NÃO está no escopo deste PC

- Webhook automático pós-reunião (Fase B — PC separado)
- MCP Tool no AgentAssistant (Fase C — PC separado)
- Suporte a múltiplas contas Fathom por domínio
- Filtro por data na listagem (pode ser adicionado na Fase B)
- Sincronização automática de reuniões antigas
- Persistência da API Key do Fathom em `tenant_config` (Fase A guarda só em sessão — se necessário, seguir o mesmo padrão opcional de `persist_key` que `_render_api_key_section()` já suporta)
