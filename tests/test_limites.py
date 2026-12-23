"""Limites do servidor inteiro: recarregar a página (sessão nova) não zera a contagem."""

import pytest
from streamlit.testing.v1 import AppTest

from yara.config import get_settings
from yara.limites import ControleLogin, JanelaDeTempo, tempo_por_extenso
from yara.services.auth import gerar_hash_senha
from yara.services.llm import LLMService
from yara.ui import contexto as ctx


class Relogio:
    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


def test_janela_conta_por_chave_e_libera_com_o_tempo():
    relogio = Relogio()
    janela = JanelaDeTempo(maximo=3, janela_s=60, relogio=relogio)
    for _ in range(3):
        assert janela.espera("a") == 0
        janela.registrar("a")
        relogio.agora += 10
    assert janela.espera("a") == 30  # o 1º evento sai da janela em 30 s
    assert janela.espera("b") == 0  # outra chave não é afetada
    relogio.agora += 30
    assert janela.espera("a") == 0
    janela.limpar("a")
    assert janela._eventos == {}


def test_janela_esquece_chaves_antigas():
    relogio = Relogio()
    janela = JanelaDeTempo(maximo=1, janela_s=60, relogio=relogio)
    janela.registrar("velha")
    relogio.agora += 61
    assert janela.espera("velha") == 0 and "velha" not in janela._eventos


def test_login_bloqueia_por_ip_e_acerto_libera():
    controle = ControleLogin(maximo_por_ip=3, maximo_geral=100, janela_s=900, relogio=Relogio())
    for _ in range(3):
        controle.falhou("1.1.1.1")
    assert controle.espera("1.1.1.1") > 0
    assert controle.espera("2.2.2.2") == 0
    controle.acertou("1.1.1.1")
    assert controle.espera("1.1.1.1") == 0


def test_login_tem_teto_geral_mesmo_trocando_de_ip():
    controle = ControleLogin(maximo_por_ip=3, maximo_geral=5, janela_s=900, relogio=Relogio())
    for i in range(5):
        controle.falhou(f"10.0.0.{i}")  # um IP diferente a cada tentativa
    assert controle.espera("10.0.0.99") > 0


def test_tempo_por_extenso():
    assert tempo_por_extenso(45) == "45 segundos"
    assert tempo_por_extenso(60) == "1 minuto"
    assert tempo_por_extenso(61) == "2 minutos"


# ------------------------------------------------------------ app de verdade
@pytest.fixture
def limites_zerados():
    ctx.controle_login.clear()
    ctx.limite_perguntas.clear()
    ctx.repositorio.clear()
    yield
    ctx.controle_login.clear()
    ctx.limite_perguntas.clear()
    ctx.repositorio.clear()


def _login():
    from yara.ui.pages import professor

    professor.render()


def _tentar_senha(senha):
    app = AppTest.from_function(_login, default_timeout=60).run()  # cada AppTest é uma sessão nova
    if not app.text_input:  # já está bloqueado: nem mostra o formulário
        return app
    app.text_input[1].input(senha)
    app.button[0].click().run()
    assert not app.exception
    return app


def test_bloqueio_do_login_continua_depois_de_recarregar(monkeypatch, limites_zerados):
    monkeypatch.setenv("PROFESSOR_SENHA_HASH", gerar_hash_senha("senha-certa"))
    get_settings.cache_clear()
    for _ in range(5):
        app = _tentar_senha("errada")
        assert any("incorretos" in e.value for e in app.error)
    bloqueado = _tentar_senha("senha-certa")  # sessão nova, senha certa: continua bloqueado
    assert any("Muitas tentativas" in e.value for e in bloqueado.error)
    assert "professor" not in bloqueado.session_state


def test_limite_de_perguntas_vale_entre_sessoes(monkeypatch, limites_zerados):
    monkeypatch.setenv("YARA_LIMITE_PERGUNTAS_HORA", "2")
    get_settings.cache_clear()
    chamadas = []

    def gerar_stream(self, historico, modo="geral", contexto_extra=""):
        chamadas.append(historico[-1]["content"])
        yield "ok"

    monkeypatch.setattr(LLMService, "gerar_stream", gerar_stream)
    for i in range(3):
        app = AppTest.from_file("../app.py", default_timeout=60).run()  # recarregou a página
        app.chat_input[0].set_value(f"pergunta {i}").run()
        assert not app.exception
    assert chamadas == ["pergunta 0", "pergunta 1"]
    assert any("Muitas perguntas" in w.value for w in app.warning)


def test_offline_nao_tem_limite_de_perguntas(monkeypatch, limites_zerados):
    monkeypatch.setenv("YARA_MODO", "offline")
    get_settings.cache_clear()
    assert all(ctx.pode_perguntar() for _ in range(500))
