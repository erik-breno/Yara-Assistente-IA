"""No modo offline, a página não pode depender de nada da internet (capas, fontes, player do YouTube)."""

from streamlit.testing.v1 import AppTest

from yara.config import get_settings
from yara.storage.models import Video
from yara.ui import contexto as ctx
from yara.ui.componentes import html_cartao_video
from yara.ui.pages.modulo_videos import limpar_cache_videos
from yara.ui.tema import css_global

VIDEO = Video(modulo="cultura", titulo="Lenda do Boto", video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ")


def test_cartao_sem_internet_usa_icone_do_modulo():
    assert "img.youtube.com" in html_cartao_video(VIDEO, ativo=False)
    offline = html_cartao_video(VIDEO, ativo=False, offline=True)
    assert "img.youtube.com" not in offline and "🛶" in offline and "Lenda do Boto" in offline


def test_css_sem_internet_nao_busca_fonte():
    assert "fonts.googleapis.com" in css_global()
    offline = css_global(offline=True)
    assert "googleapis" not in offline and "__FONTE_WEB__" not in offline and ".stApp" in offline


def _modulo_cultura():
    from yara.ui.pages import modulo_videos
    from yara.ui.tema import aplicar_css

    aplicar_css()
    modulo_videos.render("cultura")


def test_pagina_de_videos_offline_nao_usa_internet(monkeypatch):
    monkeypatch.setenv("YARA_MODO", "offline")
    get_settings.cache_clear()
    ctx.repositorio.clear()  # o repositório guardado pode ser de outro teste, com outra pasta
    limpar_cache_videos()

    app = AppTest.from_function(_modulo_cultura, default_timeout=60).run()
    assert not app.exception
    html = " ".join(m.value for m in app.markdown)
    assert "sem-capa" in html  # os cartões dos outros vídeos apareceram
    assert "img.youtube.com" not in html and "googleapis" not in html
    assert any("precisa de internet" in i.value for i in app.info)  # no lugar do player

    ctx.repositorio.clear()
    limpar_cache_videos()


def _curadoria():
    from yara.ui.pages import professor

    professor.render()


def _abrir_curadoria(monkeypatch, modo):
    from yara.services.auth import Professor

    monkeypatch.setenv("YARA_MODO", modo)
    get_settings.cache_clear()
    ctx.repositorio.clear()
    app = AppTest.from_function(_curadoria, default_timeout=60)
    app.session_state["professor"] = Professor(id="local", nome="Prof")
    app.run()
    ctx.repositorio.clear()
    assert not app.exception
    return app


def test_curadoria_offline_nao_abre_player_do_youtube(monkeypatch):
    assert _abrir_curadoria(monkeypatch, "").get("video")  # online, a prévia aparece
    assert not _abrir_curadoria(monkeypatch, "offline").get("video")
