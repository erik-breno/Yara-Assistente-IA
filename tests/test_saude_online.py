"""No modo online, as emergências também usam a resposta pronta: a IA da nuvem não escreve."""

import pytest
from streamlit.testing.v1 import AppTest

from yara.offline.respostas import carregar_respostas
from yara.services.llm import LLMService

COBRA = next(i for i in carregar_respostas() if i["id"] == "picada_cobra")


@pytest.fixture
def ia_vigiada(monkeypatch):
    """Troca a IA por uma falsa que anota cada chamada."""
    chamadas = []

    def gerar_stream(self, historico, modo="geral", contexto_extra=""):
        chamadas.append(historico[-1]["content"])
        yield "Resposta da nuvem."

    def gerar(self, historico, modo="geral", contexto_extra=""):
        chamadas.append(historico[-1]["content"])
        return "Resposta da nuvem."

    monkeypatch.setattr(LLMService, "gerar_stream", gerar_stream)
    monkeypatch.setattr(LLMService, "gerar", gerar)
    return chamadas


def _perguntar_no_chat(pergunta):
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    app.chat_input[0].set_value(pergunta).run()
    assert not app.exception
    return app


def test_chat_online_usa_resposta_pronta_na_emergencia(ia_vigiada):
    app = _perguntar_no_chat("Meu filho foi picado por uma cobra. O que eu faço?")
    assert ia_vigiada == []
    assert any(COBRA["texto"] in m.value for m in app.markdown)
    assert any(COBRA["fonte"] in c.value for c in app.caption)


def test_chat_online_manda_outros_assuntos_para_a_ia(ia_vigiada):
    app = _perguntar_no_chat("O que são os rios voadores?")
    assert ia_vigiada == ["O que são os rios voadores?"]
    assert any("Resposta da nuvem." in m.value for m in app.markdown)


def _tutora_do_video():
    import streamlit as st

    from yara.storage.models import Video
    from yara.ui.pages.modulo_videos import _responder_duvida

    video = Video(modulo="ambiental", titulo="Rios voadores", id="v1")
    _responder_duvida(video, st.session_state.get("pergunta", ""))
    st.markdown(st.session_state["duvida_v1"]["resposta"])


@pytest.mark.parametrize(
    ("pergunta", "usa_ia"),
    [("a cobra mordeu meu pé", False), ("De onde vem a chuva da floresta?", True)],
)
def test_tutora_do_video_online(ia_vigiada, pergunta, usa_ia):
    app = AppTest.from_function(_tutora_do_video, default_timeout=60)
    app.session_state["pergunta"] = pergunta
    app.run()
    assert not app.exception
    assert bool(ia_vigiada) == usa_ia
    esperado = "Resposta da nuvem." if usa_ia else COBRA["texto"]
    assert any(esperado in m.value for m in app.markdown)
