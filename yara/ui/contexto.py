"""Objetos compartilhados entre as páginas (criados uma vez por processo)."""

from __future__ import annotations

import base64

import streamlit as st

from yara.config import ASSETS_DIR, MODULOS_VIDEO, Settings, get_settings
from yara.limites import ControleLogin, JanelaDeTempo, tempo_por_extenso
from yara.offline.motores import OllamaCliente, VozOffline
from yara.offline.respostas import trechos_dos_videos
from yara.services import tts
from yara.services.auth import Professor
from yara.services.embeddings import GeminiEmbedder
from yara.services.llm import LLMService
from yara.services.rag import IndiceBusca
from yara.services.speech import SpeechService
from yara.storage import Repositorio, criar_repositorio
from yara.storage.models import STATUS_PUBLICADO


def settings() -> Settings:
    return get_settings()


@st.cache_resource(show_spinner=False)
def repositorio() -> Repositorio:
    return criar_repositorio(get_settings())


@st.cache_resource(show_spinner=False)
def llm() -> LLMService:
    s = get_settings()
    if s.offline:
        return LLMService("", s.llm_model, client=OllamaCliente(s.ollama_url))
    return LLMService(s.groq_api_key, s.llm_model)


@st.cache_resource(show_spinner=False)
def stt() -> SpeechService | VozOffline:
    s = get_settings()
    if s.offline:
        return VozOffline(s.whisper_dir, s.vosk_dir)
    return SpeechService(s.groq_api_key, s.stt_model)


@st.cache_resource(show_spinner=False)
def embedder() -> GeminiEmbedder | None:
    s = get_settings()
    return GeminiEmbedder(s.gemini_api_key, s.embedding_model, s.embedding_dim) if s.usa_embeddings else None


@st.cache_resource(show_spinner=False, ttl=900)
def indice_documentos() -> IndiceBusca:
    """Índice de busca em memória. É refeito após mudanças nos documentos ou a cada 15 min."""
    trechos = repositorio().listar_trechos()
    if get_settings().offline:
        videos = [v for m in MODULOS_VIDEO for v in repositorio().listar_videos(modulo=m) if v.status == STATUS_PUBLICADO]
        trechos = [*trechos, *trechos_dos_videos(videos)]
    return IndiceBusca(trechos, embedder())


def invalidar_indice() -> None:
    indice_documentos.clear()


class _VozFalhou(Exception):
    """Sai do cache sem ser guardada: assim a próxima tentativa gera a voz de novo."""


@st.cache_data(show_spinner=False, max_entries=300)
def _audio_fala_guardado(texto: str) -> bytes:
    audio = tts.sintetizar(texto, get_settings().tts_voice)
    if not audio:
        raise _VozFalhou  # o cache do Streamlit não guarda exceções
    return audio


def audio_fala(texto: str) -> bytes:
    """Voz neural da Yara para um texto. Só os acertos ficam no cache: uma queda da
    internet não deixa a frase muda até o servidor reiniciar."""
    try:
        return _audio_fala_guardado(texto)
    except _VozFalhou:
        return b""


@st.cache_data(show_spinner=False)
def logo_base64() -> str:
    caminho = ASSETS_DIR / "yara_icone.png"
    return base64.b64encode(caminho.read_bytes()).decode() if caminho.exists() else ""


# ----------------------------------------------------------------- limites
@st.cache_resource(show_spinner=False)
def controle_login() -> ControleLogin:
    """Um só para o servidor: recarregar a página não zera as tentativas."""
    return ControleLogin()


@st.cache_resource(show_spinner=False)
def limite_perguntas() -> JanelaDeTempo:
    return JanelaDeTempo(get_settings().limite_perguntas_hora, janela_s=3600)


def ip_cliente() -> str:
    """Endereço de quem está usando. Vem vazio no localhost (e pode ser falsificado)."""
    try:
        ip = st.context.ip_address
    except Exception:
        return "local"
    return ip if isinstance(ip, str) and ip else "local"


def pode_perguntar() -> bool:
    """Conta uma pergunta deste endereço. Se passou do limite da hora, avisa e devolve False.
    Offline não há limite: a IA roda no aparelho e não gasta cota de ninguém."""
    if get_settings().offline:
        return True
    limite, ip = limite_perguntas(), ip_cliente()
    espera = limite.espera(ip)
    if espera:
        st.warning(
            f"Muitas perguntas saíram desta rede na última hora. Tente de novo em {tempo_por_extenso(espera)}.",
            icon="⏳",
        )
        return False
    limite.registrar(ip)
    return True


# ------------------------------------------------------------------ sessão
def professor_logado() -> Professor | None:
    return st.session_state.get("professor")


def entrar(professor: Professor) -> None:
    st.session_state.professor = professor


def sair() -> None:
    st.session_state.pop("professor", None)


# ---------------------------------------------------------------- navegação
def registrar_paginas(paginas: dict) -> None:
    st.session_state["_paginas"] = paginas


def pagina(nome: str):
    return st.session_state["_paginas"][nome]
