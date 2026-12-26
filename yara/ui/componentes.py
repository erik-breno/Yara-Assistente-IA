"""Pequenos componentes visuais reutilizados pelas páginas."""

from __future__ import annotations

import base64

import streamlit as st

from yara.config import get_settings
from yara.seguranca import esc, js_string, youtube_id
from yara.services.tts import formato_audio
from yara.storage.models import Video

_ICONE_MODULO = {"saude": "🩺", "ambiental": "🌱", "cultura": "🛶"}


# O iframe agora rola quando o conteúdo passa da altura: sem a margem padrão
# da página (8 px), os botões cabem certinho e não aparece barra de rolagem.
_SEM_MARGEM = "<style>html, body { margin: 0; overflow: hidden; }</style>"


def html_botao_copiar(texto: str) -> str:
    return f"""{_SEM_MARGEM}
        <button id="b" style="background:transparent;border:none;color:#8E9297;cursor:pointer;
            font:12.5px Inter,sans-serif;padding:6px 8px;border-radius:8px;">📋 Copiar</button>
        <script>
          const texto = {js_string(texto)};
          const b = document.getElementById('b');
          b.onclick = async () => {{
            try {{ await navigator.clipboard.writeText(texto); b.innerText = '✅ Copiado!'; }}
            catch (e) {{ b.innerText = 'Não foi possível copiar'; }}
            setTimeout(() => b.innerText = '📋 Copiar', 1800);
          }};
        </script>
        """


def botao_copiar(texto: str) -> None:
    """Botão 'Copiar' (roda dentro de um iframe, pois precisa da área de transferência)."""
    st.iframe(html_botao_copiar(texto), height=34)


def html_botao_audio(audio: bytes, rotulo_ouvir: str, rotulo_pausar: str = "⏸️ Pausar") -> str:
    dados = base64.b64encode(audio).decode()
    return f"""{_SEM_MARGEM}
        <div style="display:flex;justify-content:center;">
        <audio id="a" src="data:{formato_audio(audio)};base64,{dados}" preload="auto"></audio>
        <button id="b" style="background:#16181B;color:#6EE7B7;border:1px solid #23262A;border-radius:999px;
            padding:8px 18px;font:500 13.5px Inter,sans-serif;cursor:pointer;">{esc(rotulo_ouvir)}</button>
        </div>
        <script>
          const a = document.getElementById('a'), b = document.getElementById('b');
          const ouvir = {js_string(rotulo_ouvir)}, pausar = {js_string(rotulo_pausar)};
          b.onclick = () => a.paused ? a.play() : a.pause();
          a.onplay = () => b.innerText = pausar;
          a.onpause = a.onended = () => b.innerText = ouvir;
        </script>
        """


def botao_audio(audio: bytes, rotulo_ouvir: str, rotulo_pausar: str = "⏸️ Pausar") -> None:
    """Botão redondo que toca/pausa um áudio já gerado."""
    if audio:
        st.iframe(html_botao_audio(audio, rotulo_ouvir, rotulo_pausar), height=44)


def html_cartao_video(video: Video, ativo: bool, offline: bool = False) -> str:
    # Sem internet, a capa do YouTube viraria imagem quebrada: mostra o ícone do módulo.
    vid = None if offline else youtube_id(video.video_url)
    capa = (
        f'<img src="https://img.youtube.com/vi/{vid}/hqdefault.jpg" alt="">'
        if vid
        else f'<div class="sem-capa">{_ICONE_MODULO.get(video.modulo, "🎬")}</div>'
    )
    meta = esc(video.categoria) + (f" • {esc(video.duracao)}" if video.duracao else "")
    return f"""
        <div class="yara-card{' ativo' if ativo else ''}">
            {capa}
            <div class="yara-card-corpo">
                <div class="yara-card-meta">{meta}</div>
                <div class="yara-card-titulo">{esc(video.titulo)}</div>
            </div>
        </div>
        """


def cartao_video(video: Video, ativo: bool) -> None:
    st.markdown(html_cartao_video(video, ativo, get_settings().offline), unsafe_allow_html=True)


def pilulas(topicos: list[str]) -> None:
    if topicos:
        st.markdown("".join(f'<span class="yara-pilula">✓ {esc(t)}</span>' for t in topicos), unsafe_allow_html=True)


def banner(titulo: str, texto: str) -> None:
    st.markdown(f'<div class="yara-banner"><h2>{esc(titulo)}</h2><p>{esc(texto)}</p></div>', unsafe_allow_html=True)
