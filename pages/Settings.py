# pages/Settings.py
# ─────────────────────────────────────────────────────────────────────────────
# Configurações da Sessão — Process2Diagram
#
# Central de configuração: provedores LLM, chaves de API, embeddings, busca e
# preferências gerais. Tudo persiste em st.session_state durante a sessão.
#
# As páginas individuais (Pipeline, Assistente, BatchRunner…) leem automaticamente
# os valores aqui definidos — configure uma vez, use em todas as páginas.
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

from pages._settings_roster import render_roster_tab

import sys
from pathlib import Path

root_dir = Path(__file__).parent.parent.absolute()
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

import streamlit as st

from ui.auth_gate import apply_auth_gate
from modules.config import AVAILABLE_PROVIDERS
from modules.embeddings import EMBEDDING_PROVIDERS
from modules.supabase_client import supabase_configured, get_supabase_client

apply_auth_gate()

from ui.components.page_header import render_page_header
from ui.components.safe_page_link import safe_page_link
render_page_header(
    "⚙️", "Configurações da Sessão",
    "Configure provedores, chaves de API, modo de busca e preferências. "
    "Tudo persiste durante a sessão — configure uma vez e todas as páginas usarão.",
)

# ── Helper: API key section with mask/clear pattern ───────────────────────────
def _render_api_key_section(
    *,
    section_title: str,
    state_key: str,
    label: str,
    placeholder: str,
    help_text: str,
    save_btn_key: str,
    clear_btn_key: str,
    input_key: str,
    persist_key: str = "",   # config_key in tenant_config — set to auto-persist on save
) -> None:
    """Renders a reusable API key input: show masked value + clear, or input + save.

    When persist_key is provided and _tenant_id is in session_state, the key is
    also saved/deleted in the tenant_config table so it survives browser refreshes.
    """
    stored: str = st.session_state.get(state_key, "")

    if stored:
        masked = stored[:6] + "••••••••" + stored[-4:] if len(stored) > 10 else "••••••••"
        col_info, col_clear = st.columns([4, 1])
        with col_info:
            st.success(f"🔑 Chave ativa: `{masked}`")
        with col_clear:
            if st.button("🗑 Limpar", key=clear_btn_key, use_container_width=True):
                st.session_state.pop(state_key, None)
                if persist_key:
                    tid = st.session_state.get("_tenant_id")
                    if tid:
                        from modules.tenant_config import delete_config
                        delete_config(tid, persist_key)
                st.rerun()
    else:
        col_inp, col_save = st.columns([4, 1])
        with col_inp:
            entered = st.text_input(
                label,
                type="password",
                placeholder=placeholder,
                help=help_text,
                key=input_key,
                label_visibility="collapsed",
            )
        with col_save:
            if st.button("💾 Salvar", key=save_btn_key, type="primary", use_container_width=True):
                if entered and len(entered.strip()) > 10:
                    value = entered.strip()
                    st.session_state[state_key] = value
                    if persist_key:
                        tid = st.session_state.get("_tenant_id")
                        if tid:
                            from modules.tenant_config import save_config
                            save_config(tid, persist_key, value)
                    st.rerun()
                else:
                    st.error("Chave muito curta.")


# ══════════════════════════════════════════════════════════════════════════════
# TABS
# ══════════════════════════════════════════════════════════════════════════════
tab_llm, tab_asst, tab_embed, tab_db, tab_roster, tab_pref, tab_domain, tab_integrations = st.tabs([
    "🤖 LLM Principal",
    "💬 LLM Assistente",
    "🔮 Embeddings & Busca",
    "🗄️ Banco de Dados",
    "👥 Participantes",
    "🌐 Preferências",
    "🔑 Domínio",
    "🎙️ Integrações",
])

# ╔══════════════════════════════════════════════════════╗
# ║  TAB 1 — LLM Principal (Pipeline / Batch / Backfill)║
# ╚══════════════════════════════════════════════════════╝
with tab_llm:
    st.markdown(
        "Configuração do LLM utilizado pelo **Pipeline** (Processar Transcrição), "
        "**Batch Runner** e **BPMN Backfill**."
    )
    st.markdown("---")

    # Provider
    st.markdown("#### Provedor e Modelo")
    provider_names = list(AVAILABLE_PROVIDERS.keys())
    current_provider = st.session_state.get("selected_provider", "DeepSeek")
    selected = st.selectbox(
        "Provedor LLM",
        provider_names,
        index=provider_names.index(current_provider) if current_provider in provider_names else 0,
        key="settings_llm_provider",
    )
    st.session_state["selected_provider"] = selected
    st.session_state["provider_cfg"]       = AVAILABLE_PROVIDERS[selected]

    pcfg = AVAILABLE_PROVIDERS[selected]
    c1, c2, c3 = st.columns(3)
    c1.metric("Modelo padrão",       pcfg["default_model"])
    c2.metric("Modo JSON",           "✅ Sim" if pcfg.get("supports_json_mode") else "❌ Não")
    c3.metric("Prompt de sistema",   "✅ Sim" if pcfg.get("supports_system_prompt") else "❌ Não")
    if pcfg.get("cost_hint"):
        st.caption(f"💰 {pcfg['cost_hint']}")

    st.markdown("---")
    st.markdown(f"#### 🔑 API Key — {selected}")
    st.caption(pcfg.get("api_key_help", ""))

    # Reuse session_security key format so Pipeline sidebar reads the same value
    from modules.session_security import _session_key, render_extra_fields
    sk = _session_key(selected)
    _render_api_key_section(
        section_title=selected,
        state_key=sk,
        label=pcfg.get("api_key_label", "API Key"),
        placeholder=f"{pcfg.get('api_key_prefix', '')}...",
        help_text=pcfg.get("api_key_help", ""),
        save_btn_key=f"settings_save_llm_{selected}",
        clear_btn_key=f"settings_clear_llm_{selected}",
        input_key=f"settings_input_llm_{selected}",
    )
    render_extra_fields(selected, pcfg)

    # Show status for all providers
    st.markdown("---")
    st.markdown("#### Status de todas as chaves")
    import pandas as pd
    rows = []
    for name in provider_names:
        pcfg   = AVAILABLE_PROVIDERS[name]
        alias  = pcfg.get("api_key_alias")
        # Providers with api_key_alias share the key of the aliased provider
        key_provider = alias if alias else name
        stored = st.session_state.get(_session_key(key_provider), "")
        label  = "✅ Configurada" if stored else "❌ Não configurada"
        if alias and stored:
            label = f"✅ Via {alias}"
        rows.append({
            "Uso":      "🤖 Pipeline",
            "Provedor": name,
            "Modelo":   pcfg["default_model"],
            "Chave":    label,
        })
    # Assistente LLM key
    asst_prov  = st.session_state.get("asst_provider", "")
    asst_key   = st.session_state.get("asst_api_key", "")
    rows.append({
        "Uso":      "💬 Assistente",
        "Provedor": asst_prov or "—",
        "Modelo":   AVAILABLE_PROVIDERS.get(asst_prov, {}).get("default_model", "—"),
        "Chave":    "✅ Configurada" if asst_key else "❌ Não configurada",
    })
    # Embedding key
    emb_prov = st.session_state.get("asst_embed_provider", "")
    emb_key  = st.session_state.get("asst_embed_key", "")
    rows.append({
        "Uso":      "🔮 Embeddings",
        "Provedor": emb_prov or "—",
        "Modelo":   "—",
        "Chave":    "✅ Configurada" if emb_key else "❌ Não configurada",
    })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

# ╔══════════════════════════════════════════════════════╗
# ║  TAB 2 — LLM Assistente                             ║
# ╚══════════════════════════════════════════════════════╝
with tab_asst:
    st.markdown(
        "Configuração do LLM utilizado pelo **Assistente de Reuniões**. "
        "Pode ser o mesmo provedor do Pipeline ou um diferente."
    )
    st.markdown("---")

    st.markdown("#### Provedor e Modelo")
    asst_prov_names = list(AVAILABLE_PROVIDERS.keys())
    current_asst = st.session_state.get("asst_provider", "DeepSeek")
    sel_asst = st.selectbox(
        "Provedor LLM",
        asst_prov_names,
        index=asst_prov_names.index(current_asst) if current_asst in asst_prov_names else 0,
        key="settings_asst_provider",
    )
    st.session_state["asst_provider"] = sel_asst

    acfg = AVAILABLE_PROVIDERS[sel_asst]
    ca1, ca2 = st.columns(2)
    ca1.metric("Modelo padrão", acfg["default_model"])
    ca2.metric("Function Calling", "✅ Sim" if acfg.get("supports_json_mode") else "⚠️ Limitado")
    if acfg.get("cost_hint"):
        st.caption(f"💰 {acfg['cost_hint']}")

    st.markdown("---")
    st.markdown(f"#### 🔑 API Key — {sel_asst}")
    st.caption(acfg.get("api_key_help", ""))

    # asst_api_key is the key Assistente.py reads from its text_input widget
    _render_api_key_section(
        section_title=sel_asst,
        state_key="asst_api_key",
        label=acfg.get("api_key_label", "API Key"),
        placeholder=f"{acfg.get('api_key_prefix', '')}...",
        help_text=acfg.get("api_key_help", ""),
        save_btn_key="settings_save_asst_key",
        clear_btn_key="settings_clear_asst_key",
        input_key="settings_input_asst_key",
    )

    st.markdown("---")
    st.markdown("#### ⚙️ Comportamento do Assistente")

    use_tools = st.toggle(
        "🔧 Modo Tool-Use (recomendado)",
        value=st.session_state.get("asst_use_tools", True),
        key="settings_asst_tools",
        help=(
            "O LLM decide dinamicamente quais ferramentas chamar "
            "(participantes, decisões, requisitos, correção de texto…). "
            "Mais preciso. Requer suporte a function calling do provedor."
        ),
    )
    st.session_state["asst_use_tools"] = use_tools

    if use_tools:
        st.info(
            "✅ **12 ferramentas disponíveis:** participantes, decisões, ações, "
            "transcrições, requisitos, BPMN, SBVR e correção de texto (preview + aplicar).",
            icon=None,
        )
    else:
        st.info(
            "🔑 **Modo RAG Clássico:** busca por keyword ou semântica nas transcrições. "
            "Mais simples, não suporta correção de texto.",
            icon=None,
        )

    # ── Tool catalog ──────────────────────────────────────────────────────────
    st.markdown("---")
    try:
        from core.assistant_tools import get_tool_catalog
        _catalog = get_tool_catalog()
        _cat_groups: dict = {}
        for _t in _catalog:
            _cat_groups.setdefault(_t["category"], []).append(_t)

        _cat_labels = {
            "consulta": ("🔍 Consulta", "#1A4B8C", "Somente leitura — busca e exibe dados do projeto"),
            "escrita":  ("✏️ Escrita",  "#7C2D12", "Modifica dados — requer confirmação do usuário"),
            "geração":  ("🤖 Geração",  "#166534", "Chama o LLM para gerar conteúdo e salva no banco"),
            "admin":    ("🔒 Admin",    "#374151", "Requer perfil administrador"),
        }

        with st.expander(f"📖 Catálogo de Ferramentas  ·  {len(_catalog)} disponíveis", expanded=False):
            st.caption(
                "Ferramentas que o Assistente pode chamar automaticamente durante uma conversa. "
                "O LLM decide qual(is) usar com base na pergunta."
            )
            for _cat_key in ("consulta", "escrita", "geração", "admin"):
                _tools_in_cat = _cat_groups.get(_cat_key, [])
                if not _tools_in_cat:
                    continue
                _cat_label, _cat_color, _cat_desc = _cat_labels[_cat_key]
                st.markdown(
                    f'<span style="display:inline-block;background:{_cat_color};color:#fff;'
                    f'border-radius:6px;padding:2px 10px;font-size:0.78rem;font-weight:600;'
                    f'margin-bottom:4px">{_cat_label} · {len(_tools_in_cat)} ferramentas</span>  '
                    f'<span style="color:#64748b;font-size:0.78rem">{_cat_desc}</span>',
                    unsafe_allow_html=True,
                )
                for _t in _tools_in_cat:
                    _params_str = (
                        f"`({'`, `'.join(_t['params'])})`" if _t["params"] else "*(sem parâmetros)*"
                    )
                    _req_str = (
                        f"  · obrigatórios: `{'`, `'.join(_t['required'])}`" if _t["required"] else ""
                    )
                    st.markdown(
                        f"**`{_t['name']}`**{_req_str}  \n"
                        f"{_t['description'][:160]}{'…' if len(_t['description']) > 160 else ''}  \n"
                        f"<span style='color:#94a3b8;font-size:0.75rem'>parâmetros: {_params_str}</span>",
                        unsafe_allow_html=True,
                    )
                st.markdown("")
    except Exception as _cat_err:
        st.caption(f"Catálogo de ferramentas indisponível: {_cat_err}")

# ╔══════════════════════════════════════════════════════╗
# ║  TAB 3 — Embeddings & Busca                         ║
# ╚══════════════════════════════════════════════════════╝
with tab_embed:
    st.markdown(
        "Configuração do provedor de embeddings para **busca semântica** no Assistente. "
        "A API do DeepSeek **não** possui endpoint de embeddings — use Google Gemini (gratuito) ou OpenAI."
    )
    st.markdown("---")

    st.markdown("#### Provedor de Embedding")
    emb_prov_names = list(EMBEDDING_PROVIDERS.keys())
    current_emb = st.session_state.get("asst_embed_provider", "Google Gemini")
    sel_emb = st.selectbox(
        "Provedor de Embedding",
        emb_prov_names,
        index=emb_prov_names.index(current_emb) if current_emb in emb_prov_names else 0,
        key="settings_emb_provider",
    )
    st.session_state["asst_embed_provider"] = sel_emb

    ecfg = EMBEDDING_PROVIDERS[sel_emb]
    st.metric("Modelo", ecfg.get("model", "—"))
    st.caption(ecfg.get("api_key_help", ""))

    st.markdown("---")
    st.markdown(f"#### 🔑 API Key — {sel_emb}")

    _render_api_key_section(
        section_title=sel_emb,
        state_key="asst_embed_key",
        label=ecfg.get("api_key_label", "API Key"),
        placeholder=f"{ecfg.get('api_key_prefix', '')}...",
        help_text=ecfg.get("api_key_help", ""),
        save_btn_key="settings_save_emb_key",
        clear_btn_key="settings_clear_emb_key",
        input_key="settings_input_emb_key",
        persist_key="embedding_key",
    )

    # ── Botão de teste do modelo de embedding ─────────────────────────────────
    st.markdown("---")
    st.markdown("#### 🧪 Testar Modelo de Embedding")

    # Feedback persistido (sobrevive ao rerun)
    if "_emb_test_result" in st.session_state:
        lvl, msg = st.session_state.pop("_emb_test_result")
        if lvl == "ok":
            st.success(msg)
        else:
            st.error(msg)

    emb_key_for_test = st.session_state.get("asst_embed_key", "").strip()
    if not emb_key_for_test:
        st.caption("Configure e salve a API key acima para habilitar o teste.")
    else:
        if st.button("🧪 Testar modelo agora", key="settings_test_emb_model"):
            with st.spinner(f"Testando {sel_emb} — {ecfg.get('model', '?')}…"):
                try:
                    import time as _time
                    t0 = _time.perf_counter()
                    from modules.embeddings import embed_text, EMBEDDING_DIM
                    vec = embed_text(
                        "Teste de embedding Process2Diagram — verificação de modelo.",
                        emb_key_for_test,
                        sel_emb,
                    )
                    elapsed = _time.perf_counter() - t0
                    if len(vec) == EMBEDDING_DIM:
                        st.session_state["_emb_test_result"] = (
                            "ok",
                            f"✅ **{sel_emb}** — modelo `{ecfg.get('model','?')}` funcionando. "
                            f"{len(vec)} dimensões · {elapsed:.2f}s",
                        )
                    else:
                        st.session_state["_emb_test_result"] = (
                            "err",
                            f"❌ Dimensão inesperada: {len(vec)} (esperado {EMBEDDING_DIM}). "
                            f"Verifique o modelo configurado.",
                        )
                except Exception as exc:
                    st.session_state["_emb_test_result"] = (
                        "err",
                        f"❌ **Falha no teste** ({sel_emb}): {str(exc)[:400]}",
                    )
            st.rerun()

    st.markdown("---")
    st.markdown("#### 🔍 Modo de Busca Padrão")

    use_sem = st.toggle(
        "Usar busca semântica (pgvector)",
        value=st.session_state.get("asst_use_semantic", False),
        key="settings_use_semantic",
        help=(
            "Substitui a busca por palavras-chave por busca vetorial. "
            "Requer que os embeddings das transcrições tenham sido gerados "
            "e que a tabela transcript_chunks exista no Supabase."
        ),
    )
    st.session_state["asst_use_semantic"] = use_sem

    if use_sem:
        emb_key_set = bool(st.session_state.get("asst_embed_key", "").strip())
        if emb_key_set:
            st.success("✅ Busca semântica ativada e API key configurada.")
        else:
            st.warning("⚠️ Busca semântica ativada mas API key de embedding não configurada acima.")

        from modules.supabase_client import supabase_configured
        from core.project_store import transcript_chunks_table_exists
        if supabase_configured():
            chunks_ok = transcript_chunks_table_exists()
            if chunks_ok:
                st.success("✅ Tabela `transcript_chunks` encontrada no banco.")
            else:
                st.warning(
                    "⚠️ Tabela `transcript_chunks` não encontrada. "
                    "Execute `setup/supabase_schema_transcript_chunks.sql` para criá-la."
                )
    else:
        st.info("🔑 Modo Keyword ativo — sem necessidade de API key de embedding.")

    # ── Persistência do provedor e do toggle ──────────────────────────────────
    st.markdown("---")
    if "_settings_emb_saved" in st.session_state:
        st.success(st.session_state.pop("_settings_emb_saved"))

    tid = st.session_state.get("_tenant_id")
    if tid:
        if st.button("💾 Salvar configurações de embedding", key="settings_save_emb_prefs", type="primary"):
            from modules.tenant_config import save_config, PREFS_MAP
            ok = 0
            for k in ("asst_embed_provider", "asst_use_semantic"):
                v = st.session_state.get(k)
                if v is not None:
                    cfg_key, _ = PREFS_MAP[k]
                    if save_config(tid, cfg_key, str(v)):
                        ok += 1
            st.session_state["_settings_emb_saved"] = (
                f"✅ Configurações de embedding salvas ({ok}/2 itens)."
            )
            st.rerun()
    else:
        st.caption("ℹ️ Faça login com domínio para persistir estas configurações entre sessões.")

# NAV-17: aba "Banco de Dados" (Tab 4) rodava a cada rerun de Settings.py
# inteiro, não só quando visitada — st.tabs() renderiza todos os corpos
# sempre. Contagens de reuniões/requisitos traziam a lista completa de IDs
# só pra fazer len() em Python (count="exact" + limit(1) evita transferir
# as linhas — mesmo padrão de KnowledgeGraph.py::_true_count(), NAV-15); os
# 6 probes de "tabela existe?" viravam 6 queries sempre, mesmo sem nenhuma
# mudança de schema entre reruns.
@st.cache_data(ttl=120, show_spinner=False)
def _db_overview_stats(tid: str | None):
    db = get_supabase_client()
    if not db:
        return None
    ctx_ids = [
        c["id"] for c in
        (db.table("contexts").select("id").eq("tenant_id", tid).execute().data or [])
    ]
    n_proj = len(ctx_ids)
    n_meet = 0
    n_req = 0
    if ctx_ids:
        n_meet = (
            db.table("meetings").select("id", count="exact")
            .in_("project_id", ctx_ids).limit(1).execute().count or 0
        )
        n_req = (
            db.table("requirements").select("id", count="exact")
            .in_("project_id", ctx_ids).limit(1).execute().count or 0
        )
    return {"n_proj": n_proj, "n_meet": n_meet, "n_req": n_req}


@st.cache_data(ttl=3600, show_spinner=False)
def _optional_tables_status():
    db = get_supabase_client()
    if not db:
        return []
    optional_tables = {
        "bpmn_processes":    "Processos BPMN",
        "bpmn_versions":     "Versões BPMN",
        "sbvr_terms":        "Termos SBVR",
        "sbvr_rules":        "Regras SBVR",
        "transcript_chunks": "Chunks de Embedding (busca semântica)",
        "batch_log":         "Log do Batch Runner",
    }
    rows = []
    for tbl, desc in optional_tables.items():
        try:
            db.table(tbl).select("id").limit(1).execute()
            status = "✅ Existe"
        except Exception:
            status = "❌ Não encontrada"
        rows.append({"Tabela": tbl, "Descrição": desc, "Status": status})
    return rows


# ╔══════════════════════════════════════════════════════╗
# ║  TAB 4 — Banco de Dados                             ║
# ╚══════════════════════════════════════════════════════╝
with tab_db:
    st.markdown(
        "Credenciais do Supabase são lidas de `st.secrets` (definidas no Streamlit Cloud ou "
        "em `.streamlit/secrets.toml` localmente). Não podem ser alteradas aqui."
    )
    st.markdown("---")

    if not supabase_configured():
        st.error(
            "❌ Supabase não configurado. "
            "Adicione `[supabase]` com `url` e `key` em Settings → Secrets no Streamlit Cloud."
        )
        st.code(
            "[supabase]\nurl = \"https://xxxx.supabase.co\"\nkey = \"eyJ...\"",
            language="toml",
        )
    else:
        db = get_supabase_client()
        # NAV-01-bis (achado de passagem no PC219, claude_guideline/roadmap.md):
        # toda esta aba consultava a tabela contexts (e meetings/requirements
        # por extensão) sem filtro de tenant_id — qualquer usuário
        # autenticado via QUALQUER domínio via/editava contextos de QUALQUER
        # outro tenant (não só métricas agregadas: a seção "Contextos" logo
        # abaixo tinha um formulário de EDIÇÃO — name/description/sigla/
        # ata_slug/meeting_location — de contextos de outros tenants). Mesma
        # classe de vazamento do NAV-01 (PC211), só que aqui é escrita
        # cross-tenant, não só leitura numa lista.
        _tid = st.session_state.get("_tenant_id")
        if db:
            st.success("✅ Conexão com Supabase estabelecida.")

            # Quick stats — escopados ao tenant ativo via contexts.tenant_id;
            # meetings/requirements não têm tenant_id direto (só project_id →
            # contexts.id), por isso filtram pelos ids de contexto do tenant.
            try:
                _stats = _db_overview_stats(_tid)
                c1, c2, c3 = st.columns(3)
                c1.metric("Projetos",   _stats["n_proj"])
                c2.metric("Reuniões",   _stats["n_meet"])
                c3.metric("Requisitos", _stats["n_req"])
            except Exception as e:
                st.warning(f"Erro ao consultar tabelas: {e}")

            # Tabelas opcionais
            st.markdown("#### Tabelas opcionais")
            import pandas as pd
            st.dataframe(pd.DataFrame(_optional_tables_status()), use_container_width=True, hide_index=True)
        else:
            st.error("❌ Falha ao conectar ao Supabase.")

    st.markdown("---")

    # ── Contextos — gestão de sigla ────────────────────────────────────────
    if db:
        st.markdown("#### 📁 Contextos")
        st.caption("Visualize e edite a sigla dos contextos cadastrados.")

        try:
            proj_rows = db.table("contexts").select("*").eq("tenant_id", _tid).order("name").execute().data or []
        except Exception as e:
            proj_rows = []
            st.warning(f"Erro ao carregar contextos: {e}")

        if not proj_rows:
            st.info("Nenhum contexto cadastrado.")
            # Show migration SQL if sigla column is likely missing
            with st.expander("🔧 Adicionar coluna `sigla` ao Supabase", expanded=False):
                st.markdown(
                    "Execute este SQL no **Supabase → SQL Editor** para adicionar a coluna:"
                )
                st.code(
                    "ALTER TABLE contexts ADD COLUMN IF NOT EXISTS sigla TEXT DEFAULT '';",
                    language="sql",
                )
        else:
            # Check if sigla column exists in response
            _has_sigla = "sigla" in (proj_rows[0] if proj_rows else {})
            if not _has_sigla:
                st.warning(
                    "⚠️ A coluna `sigla` não existe na tabela `contexts`. "
                    "Execute o SQL abaixo no Supabase para criá-la:"
                )
                st.code(
                    "ALTER TABLE contexts ADD COLUMN IF NOT EXISTS sigla TEXT DEFAULT '';",
                    language="sql",
                )

            for p in proj_rows:
                pid   = p["id"]
                pname = p.get("name", "—")
                psig  = p.get("sigla", "") or ""
                with st.expander(f"📁 {pname}", expanded=False):
                    col_a, col_b = st.columns([3, 1])
                    new_sigla = col_a.text_input(
                        "Sigla",
                        value=psig,
                        max_chars=20,
                        key=f"sigla_{pid}",
                        help="Abreviação do contexto (ex: SDEA, FGV, P2D)",
                    )
                    new_name = col_a.text_input(
                        "Nome",
                        value=pname,
                        key=f"pname_{pid}",
                    )
                    new_desc = col_a.text_area(
                        "Descrição",
                        value=p.get("description", "") or "",
                        key=f"pdesc_{pid}",
                        height=80,
                    )
                    new_ata_slug = col_a.text_input(
                        "Slug da ata (localStorage)",
                        value=p.get("ata_slug") or "",
                        placeholder="sdea",
                        max_chars=30,
                        key=f"ataslug_{pid}",
                        help="Slug usado nas chaves localStorage das atas: {slug}_{ano}_{mes}_{dia}_v1",
                    ).lower().strip()
                    new_location = col_a.text_input(
                        "Local padrão das reuniões",
                        value=p.get("meeting_location") or "Videoconferência",
                        key=f"location_{pid}",
                    ).strip()
                    with col_b:
                        st.write("")
                        st.write("")
                        if st.button("💾 Salvar", key=f"save_proj_{pid}", use_container_width=True):
                            patch: dict = {"name": new_name.strip(), "description": new_desc.strip()}
                            if _has_sigla:
                                patch["sigla"] = new_sigla.strip().upper()
                            # ATA Engine fields (safe — IF NOT EXISTS in migration)
                            if new_ata_slug:
                                patch["ata_slug"] = new_ata_slug
                            if new_location:
                                patch["meeting_location"] = new_location
                            try:
                                # .eq("tenant_id", _tid) é defesa em profundidade — pid só
                                # chega aqui vindo do SELECT já filtrado por tenant acima,
                                # mas o update nunca deve alcançar outro tenant mesmo assim.
                                db.table("contexts").update(patch).eq("id", pid).eq("tenant_id", _tid).execute()
                                st.success("✅ Contexto atualizado.")
                                st.rerun()
                            except Exception as upd_err:
                                st.error(f"Erro ao salvar: {upd_err}")

    st.markdown("---")

    # ── Context Knowledge File (CKF) ──────────────────────────────────────
    if db:
        st.markdown("#### 📖 Context Knowledge File (CKF)")
        st.caption(
            "O CKF é injetado no prompt de todos os agentes (BPMN, Ata, SBVR, BMM) a cada execução do pipeline. "
            "Use para registrar participantes frequentes, glossário, processos conhecidos e regras permanentes do contexto."
        )

        try:
            ckf_proj_rows = db.table("contexts").select("id, name, skill_md").eq("tenant_id", _tid).order("name").execute().data or []
        except Exception:
            ckf_proj_rows = []

        if not ckf_proj_rows:
            st.info("Nenhum contexto encontrado.")
        else:
            for cp in ckf_proj_rows:
                cpid   = cp["id"]
                cpname = cp.get("name", "—")
                cpskill = cp.get("skill_md") or ""
                with st.expander(f"📖 {cpname}", expanded=False):
                    if "_ckf_ok" in st.session_state and st.session_state.get("_ckf_ok_id") == cpid:
                        st.success(st.session_state.pop("_ckf_ok"))
                        st.session_state.pop("_ckf_ok_id", None)

                    # Load template if empty
                    _template_path = Path(__file__).parent.parent / "skills" / "skill_context_template.md"
                    try:
                        _template = _template_path.read_text(encoding="utf-8")
                    except Exception:
                        _template = ""

                    new_skill = st.text_area(
                        "Conteúdo do CKF (Markdown)",
                        value=cpskill or _template,
                        height=300,
                        key=f"ckf_{cpid}",
                        help="Será injetado no sistema prompt de todos os agentes ao processar uma transcrição deste contexto.",
                    )
                    col_save, col_clear = st.columns([1, 1])
                    with col_save:
                        if st.button("💾 Salvar CKF", key=f"ckf_save_{cpid}", type="primary", use_container_width=True):
                            try:
                                db.table("contexts").update({"skill_md": new_skill.strip() or None}).eq("id", cpid).eq("tenant_id", _tid).execute()
                                st.session_state["_ckf_ok"]    = f"✅ CKF salvo para '{cpname}'."
                                st.session_state["_ckf_ok_id"] = cpid
                                st.rerun()
                            except Exception as ckf_err:
                                st.error(f"Erro ao salvar CKF: {ckf_err}")
                    with col_clear:
                        if st.button("🗑 Limpar CKF", key=f"ckf_clear_{cpid}", use_container_width=True):
                            try:
                                db.table("contexts").update({"skill_md": None}).eq("id", cpid).eq("tenant_id", _tid).execute()
                                st.session_state["_ckf_ok"]    = f"CKF de '{cpname}' removido."
                                st.session_state["_ckf_ok_id"] = cpid
                                st.rerun()
                            except Exception as ckf_err:
                                st.error(f"Erro ao limpar CKF: {ckf_err}")

    st.markdown("---")

    # ── Arquivos de Contexto ───────────────────────────────────────────────
    if db:
        st.markdown("#### 📎 Arquivos de Referência do Contexto")
        st.caption(
            "Faça upload de documentos (HTML, PPTX, PDF, TXT, MD) para cada contexto. "
            "O texto extraído é injetado nos prompts dos agentes junto com o CKF. "
            "Útil para manuais, políticas, glossários e apresentações de referência."
        )

        try:
            from modules.context_files import extract_text, SUPPORTED_EXTENSIONS, MAX_FILE_SIZE
            from core.project_store import list_context_files, save_context_file, delete_context_file
            _ctxf_proj_rows = db.table("contexts").select("id, name").eq("tenant_id", _tid).order("name").execute().data or []
        except Exception as _ctxf_init_err:
            st.warning(f"Módulo de arquivos de contexto indisponível: {_ctxf_init_err}")
            _ctxf_proj_rows = []

        if _ctxf_proj_rows:
            _ctxf_ctx_names = [r["name"] for r in _ctxf_proj_rows]
            _ctxf_sel_name  = st.selectbox("Contexto", _ctxf_ctx_names, key="ctxf_ctx_sel")
            _ctxf_ctx       = next((r for r in _ctxf_proj_rows if r["name"] == _ctxf_sel_name), None)

            if _ctxf_ctx:
                _ctxf_ctx_id = _ctxf_ctx["id"]

                # Feedback messages
                if st.session_state.get("_ctxf_ok"):
                    st.success(st.session_state.pop("_ctxf_ok"))
                if st.session_state.get("_ctxf_err"):
                    st.error(st.session_state.pop("_ctxf_err"))

                # ── Upload ────────────────────────────────────────────────
                _ext_list = ", ".join(sorted(SUPPORTED_EXTENSIONS))
                uploaded_file = st.file_uploader(
                    f"Adicionar arquivo ({_ext_list})",
                    type=[e.lstrip(".") for e in SUPPORTED_EXTENSIONS],
                    key=f"ctxf_upload_{_ctxf_ctx_id}",
                )
                if uploaded_file is not None:
                    if uploaded_file.size > MAX_FILE_SIZE:
                        st.error(f"Arquivo muito grande ({uploaded_file.size/1024/1024:.1f} MB). Limite: 10 MB.")
                    else:
                        if st.button("⬆️ Extrair e Salvar", key=f"ctxf_save_{_ctxf_ctx_id}", type="primary"):
                            with st.spinner("Extraindo texto..."):
                                try:
                                    _file_bytes = uploaded_file.read()
                                    _extracted  = extract_text(uploaded_file.name, _file_bytes)
                                    if not _extracted.strip():
                                        st.warning("Nenhum texto extraído. Verifique se o arquivo contém conteúdo legível.")
                                    else:
                                        _ext_only = uploaded_file.name.rsplit(".", 1)[-1].lower() if "." in uploaded_file.name else "txt"
                                        _login = st.session_state.get("_usuario_login", "")
                                        _saved = save_context_file(
                                            _ctxf_ctx_id,
                                            uploaded_file.name,
                                            _ext_only,
                                            _extracted,
                                            uploaded_file.size,
                                            _login,
                                        )
                                        if _saved:
                                            st.session_state["_ctxf_ok"] = f"✅ '{uploaded_file.name}' adicionado ({len(_extracted):,} chars extraídos)."
                                        else:
                                            st.session_state["_ctxf_err"] = "Erro ao salvar no banco. Verifique a migração v4.22."
                                        st.rerun()
                                except Exception as _ctxf_upload_err:
                                    st.error(f"Erro ao processar arquivo: {_ctxf_upload_err}")

                # ── Lista de arquivos ──────────────────────────────────────
                _files = list_context_files(_ctxf_ctx_id)
                if _files:
                    st.markdown(f"**{len(_files)} arquivo(s) de referência:**")
                    for _f in _files:
                        _fcol1, _fcol2 = st.columns([5, 1])
                        with _fcol1:
                            _size_kb = (_f.get("file_size") or 0) / 1024
                            _date    = (_f.get("uploaded_at") or "")[:10]
                            st.caption(f"📄 **{_f['filename']}** ({_f['file_type'].upper()}, {_size_kb:.0f} KB) — {_date}")
                        with _fcol2:
                            if st.button("🗑", key=f"ctxf_del_{_f['id']}", help="Remover arquivo"):
                                if delete_context_file(_f["id"]):
                                    st.session_state["_ctxf_ok"] = f"Arquivo '{_f['filename']}' removido."
                                else:
                                    st.session_state["_ctxf_err"] = "Erro ao remover arquivo."
                                st.rerun()
                else:
                    st.info("Nenhum arquivo adicionado a este contexto ainda.")

                # ── Migração v4.22 ─────────────────────────────────────────
                with st.expander("🔧 Migração v4.22 — Tabela context_files", expanded=False):
                    st.info(
                        "Execute este SQL no **Supabase → SQL Editor** para criar a tabela `context_files`. "
                        "Necessário antes de usar o upload de arquivos."
                    )
                    _v422_sql_path = Path(__file__).parent.parent / "setup" / "migrate_v4_22_context_files.sql"
                    try:
                        _v422_sql = _v422_sql_path.read_text(encoding="utf-8")
                    except Exception:
                        _v422_sql = "-- Arquivo não encontrado: setup/migrate_v4_22_context_files.sql"
                    st.code(_v422_sql, language="sql")
                    st.download_button(
                        "⬇️ Baixar migrate_v4_22_context_files.sql",
                        data=_v422_sql,
                        file_name="migrate_v4_22_context_files.sql",
                        mime="text/plain",
                    )

    st.markdown("---")

    # ── Modelo de Ata por Contexto (PC160) ──────────────────────────────────
    # melhorias/templates-ata-por-contexto.md — só admin/master configuram.
    if db:
        from modules.auth import is_admin as _atatpl_is_admin
        st.markdown("#### 📝 Modelo de Ata por Contexto")
        st.caption(
            "Envie um .docx de referência para cada contexto — a estrutura de seções, cor de "
            "destaque e logo/identidade visual extraídos dele são aplicados na geração da ata "
            "e no download em Word. Só admin/master podem configurar."
        )

        if not _atatpl_is_admin():
            st.info("🔒 Apenas administradores podem configurar modelos de ata.")
        else:
            try:
                from core.project_store import (
                    list_ata_templates, get_active_ata_template, save_ata_template,
                    activate_ata_template, deactivate_ata_template, delete_ata_template,
                )
                _atatpl_ctx_rows = db.table("contexts").select("id, name").eq("tenant_id", _tid).order("name").execute().data or []
            except Exception as _atatpl_init_err:
                st.warning(f"Módulo de templates de ata indisponível: {_atatpl_init_err}")
                _atatpl_ctx_rows = []

            if not _atatpl_ctx_rows:
                st.info("Nenhum contexto encontrado.")
            else:
                _atatpl_ctx_names = [r["name"] for r in _atatpl_ctx_rows]
                _atatpl_sel_name  = st.selectbox("Contexto", _atatpl_ctx_names, key="atatpl_ctx_sel")
                _atatpl_ctx       = next((r for r in _atatpl_ctx_rows if r["name"] == _atatpl_sel_name), None)

                if _atatpl_ctx:
                    _atatpl_ctx_id = _atatpl_ctx["id"]

                    if st.session_state.get("_atatpl_ok"):
                        st.success(st.session_state.pop("_atatpl_ok"))
                    if st.session_state.get("_atatpl_err"):
                        st.error(st.session_state.pop("_atatpl_err"))

                    # ── Upload de novo modelo ────────────────────────────
                    _atatpl_file = st.file_uploader(
                        "Novo modelo de ata (.docx)",
                        type=["docx"],
                        key=f"atatpl_upload_{_atatpl_ctx_id}",
                    )
                    if _atatpl_file is not None:
                        _atatpl_name = st.text_input(
                            "Nome do modelo",
                            value=f"Modelo {_atatpl_sel_name}",
                            key=f"atatpl_name_{_atatpl_ctx_id}",
                        )
                        if st.button("⬆️ Extrair e Ativar", key=f"atatpl_save_{_atatpl_ctx_id}", type="primary"):
                            with st.spinner("Extraindo estrutura, cor e imagens do modelo..."):
                                try:
                                    _docx_bytes = _atatpl_file.read()
                                    _login = st.session_state.get("_usuario_login", "")
                                    _saved = save_ata_template(
                                        _atatpl_ctx_id,
                                        _atatpl_name.strip() or _atatpl_file.name,
                                        _atatpl_file.name,
                                        _docx_bytes,
                                        _login,
                                    )
                                    if _saved:
                                        st.session_state["_atatpl_ok"] = (
                                            f"✅ Modelo '{_saved.get('name')}' ativado para '{_atatpl_sel_name}'."
                                        )
                                    else:
                                        st.session_state["_atatpl_err"] = "Erro ao salvar o modelo no banco."
                                    st.rerun()
                                except Exception as _atatpl_upload_err:
                                    st.error(f"Erro ao processar o .docx: {_atatpl_upload_err}")

                    # ── Preview do modelo ativo ──────────────────────────
                    try:
                        _atatpl_active = get_active_ata_template(_atatpl_ctx_id)
                    except Exception:
                        _atatpl_active = None
                    if _atatpl_active:
                        with st.expander(f"👁️ Modelo ativo: {_atatpl_active.get('name', '—')}", expanded=False):
                            _atatpl_accent = (_atatpl_active.get("style_spec") or {}).get("accent_color")
                            if _atatpl_accent:
                                st.markdown(f"**Cor de destaque detectada:** `{_atatpl_accent}`")
                            st.markdown("**Estrutura de seções detectada:**")
                            st.code(
                                _atatpl_active.get("template_markdown") or "(nenhuma seção detectada)",
                                language="markdown",
                            )
                            _atatpl_assets = _atatpl_active.get("assets") or []
                            if _atatpl_assets:
                                st.markdown(f"**{len(_atatpl_assets)} imagem(ns) de identidade extraída(s):**")
                                _atatpl_cols = st.columns(min(len(_atatpl_assets), 4))
                                for _ai, _asset in enumerate(_atatpl_assets):
                                    with _atatpl_cols[_ai % len(_atatpl_cols)]:
                                        try:
                                            st.image(
                                                _asset["image_bytes"],
                                                caption=f"{_asset['asset_type']} ({_asset['origin']})",
                                                width=120,
                                            )
                                        except Exception:
                                            st.caption(f"{_asset['asset_type']} ({_asset['origin']}) — preview indisponível")

                    # ── Lista de modelos (ativar/desativar/apagar) ───────
                    _atatpl_list = list_ata_templates(_atatpl_ctx_id)
                    if _atatpl_list:
                        st.markdown(f"**{len(_atatpl_list)} modelo(s) registrado(s):**")
                        for _t in _atatpl_list:
                            _tcol1, _tcol2, _tcol3 = st.columns([4, 1, 1])
                            with _tcol1:
                                _tstatus = "✅ ativo" if _t.get("is_active") else "inativo"
                                _tdate   = (_t.get("created_at") or "")[:10]
                                st.caption(f"📝 **{_t['name']}** ({_t['docx_filename']}) — {_tstatus} — {_tdate}")
                            with _tcol2:
                                if not _t.get("is_active"):
                                    if st.button("Ativar", key=f"atatpl_activate_{_t['id']}"):
                                        if activate_ata_template(_t["id"], _atatpl_ctx_id):
                                            st.session_state["_atatpl_ok"] = f"Modelo '{_t['name']}' ativado."
                                        else:
                                            st.session_state["_atatpl_err"] = "Erro ao ativar."
                                        st.rerun()
                                else:
                                    if st.button("Desativar", key=f"atatpl_deactivate_{_t['id']}"):
                                        if deactivate_ata_template(_t["id"]):
                                            st.session_state["_atatpl_ok"] = f"Modelo '{_t['name']}' desativado."
                                        else:
                                            st.session_state["_atatpl_err"] = "Erro ao desativar."
                                        st.rerun()
                            with _tcol3:
                                if st.button("🗑", key=f"atatpl_del_{_t['id']}", help="Remover modelo"):
                                    if delete_ata_template(_t["id"]):
                                        st.session_state["_atatpl_ok"] = f"Modelo '{_t['name']}' removido."
                                    else:
                                        st.session_state["_atatpl_err"] = "Erro ao remover."
                                    st.rerun()
                    else:
                        st.info("Nenhum modelo de ata configurado para este contexto ainda.")

    st.markdown("---")

    # ── Migração de schema ─────────────────────────────────────────────────
    if db:
        st.markdown("#### 🔧 Migração de Schema")
        st.caption(
            "Se alguma tabela estiver com colunas ausentes, execute o SQL correspondente "
            "no **Supabase → SQL Editor**."
        )
        _migration_sql = """\
-- Adiciona coluna sigla em contexts (caso não exista)
ALTER TABLE contexts ADD COLUMN IF NOT EXISTS sigla TEXT DEFAULT '';

-- Torna meeting_id opcional em sbvr_terms e sbvr_rules
-- (permite termos/regras adicionados pelo Assistente sem reunião de origem)
ALTER TABLE sbvr_terms ALTER COLUMN meeting_id DROP NOT NULL;
ALTER TABLE sbvr_rules ALTER COLUMN meeting_id DROP NOT NULL;

-- Adiciona coluna source para identificar a origem do termo/regra
ALTER TABLE sbvr_terms ADD COLUMN IF NOT EXISTS source TEXT DEFAULT NULL;
ALTER TABLE sbvr_rules ADD COLUMN IF NOT EXISTS source TEXT DEFAULT NULL;
"""
        st.code(_migration_sql, language="sql")

        st.markdown("---")
        st.markdown("#### 🏷️ Fase 3b — ROI-TR v2: Tipo de Reunião")
        st.info(
            "**Como aplicar:**\n\n"
            "1. Acesse **supabase.com → seu projeto → SQL Editor**\n"
            "2. Clique em **New query**, cole o SQL abaixo e clique em **Run**\n\n"
            "Adiciona a coluna `meeting_type` na tabela `meetings`. "
            "Necessária para classificação de tipo e fórmula DC ponderada."
        )
        _meeting_type_sql = """\
-- Adiciona coluna de tipo de reunião (classificada por LLM ou heurística)
ALTER TABLE meetings ADD COLUMN IF NOT EXISTS meeting_type TEXT DEFAULT NULL;
"""
        st.code(_meeting_type_sql, language="sql")

        st.markdown("---")
        st.markdown("#### 📊 Fase 3 — ROI-TR: Qualidade de Reuniões")
        st.info(
            "**Como aplicar:**\n\n"
            "1. Copie o SQL abaixo (ou baixe o arquivo)\n"
            "2. Acesse **supabase.com → seu projeto → SQL Editor**\n"
            "3. Clique em **New query**, cole o SQL e clique em **Run**\n\n"
            "Isso cria a tabela `meeting_quality_scores` (histórico ROI-TR) "
            "e a função `find_recurring_topics` (análise cross-meeting via embeddings)."
        )
        # Load from file so it's always in sync with the actual schema
        _roi_sql_path = Path(__file__).parent.parent / "setup" / "supabase_schema_meeting_quality.sql"
        try:
            _roi_sql_content = _roi_sql_path.read_text(encoding="utf-8")
        except Exception:
            _roi_sql_content = "-- Arquivo não encontrado: setup/supabase_schema_meeting_quality.sql"
        st.download_button(
            "⬇️ Baixar supabase_schema_meeting_quality.sql",
            data=_roi_sql_content,
            file_name="supabase_schema_meeting_quality.sql",
            mime="text/plain",
            use_container_width=False,
        )
        st.caption(
            "Execute no Supabase → SQL Editor para habilitar persistência de scores "
            "e análise cross-meeting semântica (tópicos recorrentes via embeddings)."
        )
        _roi_sql = """\
-- Tabela de histórico de indicadores ROI-TR
CREATE TABLE IF NOT EXISTS meeting_quality_scores (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id          UUID        NOT NULL REFERENCES contexts(id)  ON DELETE CASCADE,
    meeting_id          UUID        NOT NULL REFERENCES meetings(id)  ON DELETE CASCADE,
    meeting_number      INTEGER     NOT NULL,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    cost_per_hour       NUMERIC     DEFAULT 150,
    n_participants      INTEGER,
    duration_min        NUMERIC,
    cost_estimate       NUMERIC,
    n_decisions         INTEGER,
    n_actions_total     INTEGER,
    n_actions_complete  INTEGER,
    n_requirements      INTEGER,
    cycle_signals       INTEGER,
    trc                 NUMERIC,
    dc_score            NUMERIC,
    roi_tr              NUMERIC
);
CREATE INDEX IF NOT EXISTS idx_mqs_context
    ON meeting_quality_scores (project_id, meeting_number, computed_at DESC);
ALTER TABLE meeting_quality_scores DISABLE ROW LEVEL SECURITY;

-- Função para análise cross-meeting (requer pgvector + transcript_chunks)
CREATE OR REPLACE FUNCTION find_recurring_topics(
    p_project_id UUID, p_threshold FLOAT DEFAULT 0.87, p_max_results INT DEFAULT 30
)
RETURNS TABLE (meeting_id_a UUID, meeting_id_b UUID, chunk_text_a TEXT, chunk_text_b TEXT, similarity FLOAT)
LANGUAGE sql STABLE AS $$
    SELECT a.meeting_id, b.meeting_id, a.chunk_text, b.chunk_text,
           (1 - (a.embedding <=> b.embedding))::FLOAT
    FROM transcript_chunks a
    JOIN transcript_chunks b ON a.project_id = b.project_id AND a.meeting_id < b.meeting_id
    WHERE a.project_id = p_project_id
      AND (1 - (a.embedding <=> b.embedding)) > p_threshold
    ORDER BY (1 - (a.embedding <=> b.embedding)) DESC LIMIT p_max_results;
$$;
"""
        st.code(_roi_sql, language="sql")

        st.markdown("---")
        st.markdown("#### 🔄 v4.21 — Migração `projects` → `contexts`")
        st.info(
            "**Necessário para a versão v4.21+**\n\n"
            "Renomeia a tabela `projects` para `contexts` e adiciona as colunas "
            "`context_type` e `skill_md`. Execute uma única vez no Supabase → SQL Editor."
        )
        _v421_sql_path = Path(__file__).parent.parent / "setup" / "migrate_v4_21_context.sql"
        try:
            _v421_sql = _v421_sql_path.read_text(encoding="utf-8")
        except Exception:
            _v421_sql = "-- Arquivo não encontrado: setup/migrate_v4_21_context.sql"
        st.download_button(
            "⬇️ Baixar migrate_v4_21_context.sql",
            data=_v421_sql,
            file_name="migrate_v4_21_context.sql",
            mime="text/plain",
        )
        st.code(_v421_sql, language="sql")

    # NAV-01-bis: pages/DatabaseOverview.py só é registrada em app.py quando
    # is_admin() é True — o link abaixo não tinha essa checagem, aparecendo
    # (e sempre quebrando, mesmo com safe_page_link) para qualquer usuário
    # comum.
    from modules.auth import is_admin
    if is_admin():
        st.markdown("---")
        st.markdown("#### 📊 Painel completo do banco")
        st.markdown(
            "Para ver totais de registros, integridade de dados, distribuição de requisitos "
            "e cobertura de embeddings, acesse a página **🗄️ Visão do Banco** no menu "
            "**Operações** na barra lateral esquerda."
        )
        safe_page_link("pages/DatabaseOverview.py", label="Abrir Visão do Banco →", icon="🗄️")

    # ── Google Calendar por Contexto (admin) ──────────────────────────────────
    if is_admin():
        st.markdown("---")
        st.markdown("#### 📅 Google Calendar por Contexto")
        st.caption(
            "Associe um calendar_id específico a cada contexto. "
            "Quando configurado, o Assistente usará essa agenda ao executar ferramentas de calendário "
            "no contexto selecionado. "
            "A service account global (st.secrets) é sempre usada para autenticação."
        )

        from modules.auth import is_admin as _ia
        from core.project_store import (
            list_contexts, list_project_calendar_configs,
            set_project_calendar_id, delete_project_calendar_id,
        )

        if "_cal_proj_ok" in st.session_state:
            st.success(st.session_state.pop("_cal_proj_ok"))
        if "_cal_proj_err" in st.session_state:
            st.error(st.session_state.pop("_cal_proj_err"))

        # Tabela de configurações existentes
        cal_configs = list_project_calendar_configs()
        if cal_configs:
            import pandas as pd
            df_cal = pd.DataFrame([{
                "Contexto":     c["project_name"],
                "Calendar ID":  c["calendar_id"],
                "Atualizado":   (c.get("updated_at") or "")[:10],
            } for c in cal_configs])
            st.dataframe(df_cal, use_container_width=True, hide_index=True)
        else:
            st.caption("Nenhum contexto com calendar_id específico configurado.")

        # Formulário para adicionar/atualizar
        with st.expander("➕ Associar / Atualizar calendar_id", expanded=False):
            projects = list_contexts(tenant_id=st.session_state.get("_tenant_id"))
            if not projects:
                st.caption("Nenhum contexto cadastrado.")
            else:
                proj_opts = {p["name"]: p["id"] for p in projects}
                sel_proj_name = st.selectbox("Contexto", list(proj_opts.keys()),
                                             key="s_cal_proj_sel")
                new_cal_id = st.text_input(
                    "Calendar ID",
                    placeholder="xxx@group.calendar.google.com",
                    key="s_cal_id_inp",
                )
                if st.button("💾 Salvar", key="s_cal_save", type="primary"):
                    pid = proj_opts[sel_proj_name]
                    cid = new_cal_id.strip()
                    if not cid:
                        st.session_state["_cal_proj_err"] = "Calendar ID não pode ser vazio."
                    elif set_project_calendar_id(pid, cid):
                        st.session_state["_cal_proj_ok"] = (
                            f"✅ Calendar ID salvo para '{sel_proj_name}'."
                        )
                    else:
                        st.session_state["_cal_proj_err"] = "Erro ao salvar. Verifique se a tabela project_calendar_config existe no Supabase."
                    st.rerun()

        # Formulário para remover
        if cal_configs:
            with st.expander("🗑 Remover configuração", expanded=False):
                cfg_opts = {c["project_name"]: c["project_id"] for c in cal_configs}
                sel_rm = st.selectbox("Contexto", list(cfg_opts.keys()), key="s_cal_rm_sel")
                if st.button("Remover", key="s_cal_rm", type="secondary"):
                    if delete_project_calendar_id(cfg_opts[sel_rm]):
                        st.session_state["_cal_proj_ok"] = (
                            f"Calendar ID de '{sel_rm}' removido (voltará ao padrão global)."
                        )
                    else:
                        st.session_state["_cal_proj_err"] = "Erro ao remover."
                    st.rerun()

# ╔══════════════════════════════════════════════════════╗
# ╔══════════════════════════════════════════════════════╗
# ║  TAB 5 — Participantes (Roster ATA Engine)          ║
# ╚══════════════════════════════════════════════════════╝
with tab_roster:
    render_roster_tab()

# ╔══════════════════════════════════════════════════════╗
# ║  TAB 6 — Preferências Gerais                        ║
# ╚══════════════════════════════════════════════════════╝
with tab_pref:
    st.markdown("#### 🎨 Tema da Aplicação")
    from ui.theme import THEME_OPTIONS, DEFAULT_THEME
    _theme_keys   = list(THEME_OPTIONS.keys())
    _theme_labels = list(THEME_OPTIONS.values())
    _cur_theme    = st.session_state.get("app_theme", DEFAULT_THEME)
    _cur_idx      = _theme_keys.index(_cur_theme) if _cur_theme in _theme_keys else 0

    _t_cols = st.columns(len(_theme_keys))
    for _col, _key, _label in zip(_t_cols, _theme_keys, _theme_labels):
        with _col:
            _selected = _cur_theme == _key
            _border   = "2px solid #C97B1A" if _selected else "1px solid #1A3050"
            _previews = {
                "dark":       [("#071428", "#C97B1A"), ("#0A1A32", "#FAFAF8")],
                "dark_slate": [("#0d0d1a", "#6366f1"), ("#1a1a2e", "#e8e8f0")],
                "light":      [("#f8fafc", "#C97B1A"), ("#ffffff", "#1e293b")],
            }
            _swatches = "".join(
                f'<span style="display:inline-block;width:24px;height:24px;border-radius:4px;'
                f'background:{bg};border:2px solid {fg};margin:2px"></span>'
                for bg, fg in _previews.get(_key, [])
            )
            st.markdown(
                f'<div style="border:{_border};border-radius:10px;padding:.7rem;'
                f'text-align:center;cursor:pointer;margin-bottom:.3rem">'
                f'<div style="font-size:.85rem;font-weight:700;margin-bottom:.4rem">{_label}</div>'
                f'<div>{_swatches}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            if st.button("Selecionar" if not _selected else "✓ Ativo",
                         key=f"theme_btn_{_key}",
                         disabled=_selected,
                         use_container_width=True):
                st.session_state["app_theme"] = _key
                st.rerun()

    st.caption("O tema é aplicado a toda a aplicação. Recarregue a página se algum elemento não atualizar.")
    st.markdown("---")
    st.markdown("#### 🌐 Idioma de Saída")
    lang_options = ["Auto-detect", "Portuguese (BR)", "English"]
    current_lang = st.session_state.get("output_language", "Auto-detect")
    sel_lang = st.selectbox(
        "Idioma dos artefatos gerados",
        lang_options,
        index=lang_options.index(current_lang) if current_lang in lang_options else 0,
        key="settings_output_lang",
        help="Idioma das atas, requisitos, relatórios e diagramas gerados pelo pipeline.",
    )
    st.session_state["output_language"] = sel_lang

    st.markdown("---")
    st.markdown("#### 📄 Prefixo e Sufixo de Arquivos")
    st.caption("Usados nos nomes dos arquivos baixados (ex: `P2D_ata_2025-06-01.docx`).")
    from datetime import date as _date
    col_pref, col_suf = st.columns(2)
    with col_pref:
        pref_val = st.session_state.get("prefix", "P2D_").rstrip("_")
        pref = st.text_input("Prefixo (máx 11 chars)", value=pref_val, max_chars=11, key="settings_prefix")
        st.session_state["prefix"] = (pref.strip() + "_") if pref.strip() else "P2D_"
    with col_suf:
        suf_val = st.session_state.get("suffix", _date.today().isoformat())
        suf = st.text_input("Sufixo (máx 11 chars)", value=suf_val, max_chars=11, key="settings_suffix")
        st.session_state["suffix"] = suf.strip() if suf.strip() else _date.today().isoformat()
    st.caption(f"Exemplo: `{st.session_state['prefix']}ata_{st.session_state['suffix']}.docx`")

    st.markdown("---")
    st.markdown("#### 🤖 Agentes Padrão do Pipeline")
    st.caption("Define quais agentes são ativados por padrão ao abrir o Pipeline.")

    col_a, col_b = st.columns(2)
    with col_a:
        st.session_state["run_quality"]      = st.checkbox("Quality Inspector",  value=st.session_state.get("run_quality", True),      key="settings_rq")
        st.session_state["run_bpmn"]         = st.checkbox("BPMN Architect",     value=st.session_state.get("run_bpmn", True),          key="settings_rb")
        st.session_state["run_minutes"]      = st.checkbox("Meeting Minutes",    value=st.session_state.get("run_minutes", True),       key="settings_rm")
        st.session_state["run_requirements"] = st.checkbox("Requirements",       value=st.session_state.get("run_requirements", True),  key="settings_rr")
    with col_b:
        st.session_state["run_sbvr"]         = st.checkbox("SBVR (vocabulário)", value=st.session_state.get("run_sbvr", False),         key="settings_rs")
        st.session_state["run_bmm"]          = st.checkbox("BMM (motivação)",    value=st.session_state.get("run_bmm", False),          key="settings_rbm")
        st.session_state["run_synthesizer"]  = st.checkbox("Executive Report",   value=st.session_state.get("run_synthesizer", False),  key="settings_rsy")

    st.markdown("---")
    st.markdown("#### 🔄 Pipeline BPMN")
    n_runs = st.select_slider(
        "Optimization Passes",
        options=[1, 3, 5],
        value=st.session_state.get("n_bpmn_runs", 1),
        key="settings_n_bpmn",
        help="Número de rodadas do agente BPMN. Mais rodadas = melhor resultado, mais custo.",
    )
    st.session_state["n_bpmn_runs"] = n_runs

# ╔══════════════════════════════════════════════════════╗
# ║  TAB 6 — API Keys do Domínio (multi-tenant)         ║
# ╚══════════════════════════════════════════════════════╝
with tab_domain:
    tenant_id   = st.session_state.get("_tenant_id")
    role        = st.session_state.get("_role", "user")
    domain_name = st.session_state.get("_tenant_name", st.session_state.get("_domain", ""))
    user_nome   = st.session_state.get("_usuario_nome", "")

    if not tenant_id:
        st.info(
            "Esta seção está disponível apenas para usuários autenticados via **domínio**.\n\n"
            "Faça login informando o campo **Domínio** para acessar as configurações compartilhadas."
        )
    else:
        from modules.tenant_config import (
            load_all_config, save_config, delete_config,
            mask_key, PROVIDER_KEY_MAP, EXTRA_KEY_MAP,
        )
        from modules.session_security import _session_key

        # ── Cabeçalho ─────────────────────────────────────────────────────────
        c_info, c_role = st.columns([4, 1])
        c_info.markdown(f"**Domínio:** {domain_name} &nbsp;&nbsp; **Usuário:** {user_nome}")
        c_role.markdown(
            f"{'🟢 `admin`' if role == 'admin' else '🔵 `user`'}",
            unsafe_allow_html=False,
        )
        st.markdown(
            "Keys salvas aqui são **carregadas automaticamente** para todos os usuários "
            "do domínio ao fazer login — nenhuma configuração manual necessária."
        )
        st.markdown("---")

        # Mensagem de sucesso persistida (sobrevive ao st.rerun())
        if "_domain_save_ok" in st.session_state:
            st.success(f"✅ {st.session_state.pop('_domain_save_ok')}")

        # Carrega config atual do banco (uma vez por renderização)
        current_cfg = load_all_config(tenant_id)

        # ── Perfil user: sem acesso ────────────────────────────────────────────
        if role == "user":
            st.info(
                "🔒 Acesso restrito. "
                "Configurações do domínio são gerenciadas pelo administrador."
            )

        # ── Perfil master: redireciona para MasterAdmin ────────────────────────
        elif role == "master":
            from modules.tenant_config import PREFS_MAP, PREFS_LABELS
            st.info(
                "🛡️ Você tem perfil **master**. "
                "Gerencie domínios, usuários e configurações de todos os tenants na página dedicada."
            )
            safe_page_link("pages/MasterAdmin.py", label="Abrir Master Admin →", icon="🛡️")
            st.markdown("---")
            st.markdown("#### Configurações do seu domínio (leitura)")
            # Fonte única: AVAILABLE_PROVIDERS — skip alias providers (compartilham chave)
            _domain_prov = {
                p: PROVIDER_KEY_MAP[p]
                for p, _cfg in AVAILABLE_PROVIDERS.items()
                if not _cfg.get("api_key_alias") and p in PROVIDER_KEY_MAP
            }
            _master_extra = {"Embedding": ("embedding_key", "asst_embed_key"),
                             "Assistente": ("assistant_key", "asst_api_key")}
            for label, db_key in _domain_prov.items():
                val = current_cfg.get(db_key, "")
                sess_val = st.session_state.get(_session_key(label), "")
                if val:
                    status = f"✅ `{mask_key(val)}`"
                elif sess_val:
                    status = f"🟡 sessão `{mask_key(sess_val)}`"
                else:
                    status = "❌ Não configurada"
                model = AVAILABLE_PROVIDERS.get(label, {}).get("default_model", "")
                st.markdown(f"**{label}** `{model}`: {status}")
            for label, (db_key, ss_key) in _master_extra.items():
                val = current_cfg.get(db_key, "")
                sess_val = st.session_state.get(ss_key, "")
                if val:
                    status = f"✅ `{mask_key(val)}`"
                elif sess_val:
                    status = f"🟡 sessão `{mask_key(sess_val)}`"
                else:
                    status = "❌ Não configurada"
                st.markdown(f"**{label}:** {status}")

        # ── Modo admin ────────────────────────────────────────────────────────
        elif role == "admin":
            from modules.tenant_config import save_all_prefs, PREFS_MAP, PREFS_LABELS
            st.markdown("#### 🤖 Provedores LLM")

            # Fonte única: AVAILABLE_PROVIDERS — skip alias providers
            for provider, pcfg in AVAILABLE_PROVIDERS.items():
                if pcfg.get("api_key_alias"):
                    continue  # compartilha chave com o provider de origem
                key_name = PROVIDER_KEY_MAP.get(provider)
                if not key_name:
                    continue  # provider sem mapeamento de domínio ainda
                cur_val  = current_cfg.get(key_name, "")
                sess_val = st.session_state.get(_session_key(provider), "")
                if cur_val:
                    icon = "✅"        # chave no domínio (Supabase)
                elif sess_val:
                    icon = "🟡"       # chave na sessão, não salva no domínio
                else:
                    icon = "⬜"
                _model = pcfg.get("default_model", "")
                with st.expander(
                    f"{icon} {provider}  ·  `{_model}`",
                    expanded=not bool(cur_val) and not bool(sess_val),
                ):
                    if cur_val:
                        st.success(f"Chave no domínio: `{mask_key(cur_val)}`")
                    elif sess_val:
                        st.info(f"🟡 Chave ativa na sessão (não salva no domínio): `{mask_key(sess_val)}`")

                    col_inp, col_save, col_del = st.columns([5, 1, 1])
                    new_val = col_inp.text_input(
                        provider,
                        type="password",
                        placeholder=(
                            f"{pcfg.get('api_key_prefix', '')}..."
                            + (" (vazio = manter atual)" if cur_val or sess_val else "")
                        ),
                        key=f"dom_inp_{key_name}",
                        label_visibility="collapsed",
                    )
                    with col_save:
                        if st.button("💾", key=f"dom_save_{key_name}",
                                     use_container_width=True, type="primary",
                                     help="Salvar no domínio"):
                            v = new_val.strip()
                            if not v:
                                st.warning("Digite a chave antes de salvar.")
                            elif len(v) < 10:
                                st.error("Chave muito curta.")
                            elif save_config(tenant_id, key_name, v):
                                st.session_state[_session_key(provider)] = v
                                st.session_state["_domain_save_ok"] = f"✅ {provider} salva no domínio."
                                st.rerun()
                            else:
                                st.error("Erro ao salvar no banco.")
                    with col_del:
                        if cur_val and st.button("🗑", key=f"dom_del_{key_name}",
                                                  use_container_width=True,
                                                  help="Remover do domínio"):
                            if delete_config(tenant_id, key_name):
                                st.session_state.pop(_session_key(provider), None)
                                st.session_state["_domain_save_ok"] = f"🗑 {provider} removida do domínio."
                                st.rerun()

            st.markdown("---")
            st.markdown("#### 🔮 Embedding & Assistente")

            _extra_labels = {
                "embedding_key": ("Google Gemini / OpenAI Embedding", "asst_embed_key", "AIza..."),
                "assistant_key": ("LLM do Assistente (asst_api_key)", "asst_api_key", "sk-..."),
                "deepgram_key": ("Deepgram — transcrição de áudio", "deepgram_api_key", "..."),
            }
            for cfg_key, (label, state_key, ph) in _extra_labels.items():
                cur_val = current_cfg.get(cfg_key, "")
                icon    = "✅" if cur_val else "⬜"
                with st.expander(f"{icon} {label}", expanded=not bool(cur_val)):
                    if cur_val:
                        st.success(f"Chave ativa: `{mask_key(cur_val)}`")
                    col_i, col_s, col_d = st.columns([5, 1, 1])
                    nv = col_i.text_input(
                        label, type="password",
                        placeholder=ph + (" (vazio = manter)" if cur_val else ""),
                        key=f"dom_inp_{cfg_key}", label_visibility="collapsed",
                    )
                    with col_s:
                        if st.button("💾", key=f"dom_save_{cfg_key}",
                                     use_container_width=True, type="primary",
                                     help="Salvar no domínio"):
                            v = nv.strip()
                            if not v:
                                st.warning("Digite a chave antes de salvar.")
                            elif len(v) < 10:
                                st.error("Chave muito curta.")
                            elif save_config(tenant_id, cfg_key, v):
                                st.session_state[state_key] = v
                                st.session_state["_domain_save_ok"] = f"✅ {label} salva no domínio."
                                st.rerun()
                            else:
                                st.error("Erro ao salvar no banco.")
                    with col_d:
                        if cur_val and st.button("🗑", key=f"dom_del_{cfg_key}",
                                                  use_container_width=True,
                                                  help="Remover do domínio"):
                            if delete_config(tenant_id, cfg_key):
                                st.session_state.pop(state_key, None)
                                st.session_state["_domain_save_ok"] = f"🗑 {label} removida do domínio."
                                st.rerun()

            # ── Preferências do domínio ───────────────────────────────────────
            st.markdown("---")
            st.markdown("#### ⚙️ Preferências do Domínio")
            st.markdown(
                "Configure as preferências nos outros tabs "
                "(**LLM Principal**, **LLM Assistente**, **Embeddings & Busca**, **Preferências**) "
                "e clique no botão abaixo para persistir o estado atual para todos do domínio."
            )

            # Prévia: o que será salvo
            with st.expander("📋 Prévia — o que será salvo", expanded=False):
                import pandas as pd
                preview_rows = []
                for state_key, (config_key, _) in PREFS_MAP.items():
                    val = st.session_state.get(state_key)
                    saved_val = current_cfg.get(config_key, "")
                    lbl = PREFS_LABELS.get(state_key, state_key)
                    preview_rows.append({
                        "Preferência": lbl,
                        "Valor atual (sessão)": str(val) if val is not None else "—",
                        "Salvo no domínio": str(saved_val) if saved_val else "—",
                    })
                st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)

            if st.button(
                "💾 Salvar preferências atuais no domínio",
                key="dom_save_all_prefs",
                type="primary",
                use_container_width=True,
            ):
                saved, failed = save_all_prefs(tenant_id)
                if failed == 0:
                    st.session_state["_domain_save_ok"] = (
                        f"{saved} preferências salvas no domínio {domain_name}. "
                        "Serão carregadas automaticamente no próximo login."
                    )
                else:
                    st.session_state["_domain_save_ok"] = (
                        f"{saved} preferências salvas, {failed} falharam."
                    )
                st.rerun()

            st.markdown("---")
            st.caption(
                "⚠️ Keys salvas no domínio ficam em texto claro no Supabase. "
                "Para produção pública, habilite a criptografia AES-256 "
                "(ver `docs/auth_evolution_roadmap.html` — Segurança 1)."
            )

# ╔══════════════════════════════════════════════════════╗
# ║  TAB — Integrações (credenciais que não são LLM)     ║
# ╚══════════════════════════════════════════════════════╝
# Mesmo molde de "Embeddings & Busca": credencial fora de AVAILABLE_PROVIDERS,
# para não aparecer nos seletores de LLM (que iteram AVAILABLE_PROVIDERS sem
# filtro de client_type).
with tab_integrations:
    st.markdown(
        "Credenciais de serviços externos que **não são LLM**. "
        "Ficam em `st.session_state` e, para usuários de domínio, são salvas no domínio."
    )
    st.markdown("---")
    st.markdown("#### 🎙️ Deepgram — transcrição de áudio")
    st.caption(
        "Usada no **Processar Transcrição** para transcrever um arquivo de áudio "
        "(mp3, m4a, wav…) com identificação de falantes, modelo Nova-3. "
        "Gere a chave em console.deepgram.com. A conta nova vem com crédito gratuito."
    )
    _render_api_key_section(
        section_title="Deepgram",
        state_key="deepgram_api_key",
        label="Deepgram API Key",
        placeholder="...",
        help_text="Chave da API do Deepgram (console.deepgram.com → API Keys).",
        save_btn_key="settings_save_deepgram_key",
        clear_btn_key="settings_clear_deepgram_key",
        input_key="settings_input_deepgram_key",
        persist_key="deepgram_key",
    )
    st.warning(
        "O áudio enviado sai da sua máquina e é processado pelo Deepgram. "
        "Use apenas com reuniões simuladas ou cujo envio a serviço externo esteja autorizado.",
        icon="⚠️",
    )

# ── Rodapé ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.caption(
    "💡 As configurações são mantidas enquanto a aba do navegador estiver aberta. "
    "Ao fechar ou recarregar a página, as chaves de API precisam ser inseridas novamente "
    "(por segurança, nunca são persistidas em disco). "
    "Usuários autenticados via domínio têm as chaves carregadas automaticamente no login."
)
