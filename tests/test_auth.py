import pytest

from yara.config import get_settings
from yara.services.auth import (
    AuthError,
    autenticar,
    gerar_hash_senha,
    login_configurado,
    verificar_senha,
)


def test_hash_e_verificacao():
    hash_ = gerar_hash_senha("segredo-forte")
    assert hash_.startswith("scrypt$")
    assert "segredo-forte" not in hash_
    assert verificar_senha("segredo-forte", hash_)
    assert not verificar_senha("errada", hash_)


def test_hash_com_sal_diferente_a_cada_vez():
    assert gerar_hash_senha("abc12345") != gerar_hash_senha("abc12345")


@pytest.mark.parametrize("invalido", ["", "texto", "md5$abc", "scrypt$x$y$z$a$b"])
def test_hash_invalido_nao_autentica(invalido):
    assert not verificar_senha("qualquer", invalido)


def test_login_local(monkeypatch):
    monkeypatch.setenv("PROFESSOR_SENHA_HASH", gerar_hash_senha("senha-da-escola"))
    get_settings.cache_clear()
    settings = get_settings()
    assert login_configurado(settings)
    assert autenticar(settings, "", "senha-da-escola") is not None
    assert autenticar(settings, "", "outra") is None
    assert autenticar(settings, "", "") is None


def test_login_sem_configuracao_avisa():
    settings = get_settings()
    assert not login_configurado(settings)
    with pytest.raises(AuthError):
        autenticar(settings, "", "qualquer")


def test_hash_novo_usa_custo_maior_e_antigo_continua_valendo():
    import base64
    import hashlib

    assert gerar_hash_senha("abc12345").split("$")[1:4] == ["16384", "8", "5"]
    # hash gerado pela versão anterior (p=1)
    sal = b"0123456789abcdef"
    chave = hashlib.scrypt(b"senha-antiga", salt=sal, n=2**14, r=8, p=1, dklen=32)
    antigo = f"scrypt$16384$8$1${base64.b64encode(sal).decode()}${base64.b64encode(chave).decode()}"
    assert verificar_senha("senha-antiga", antigo) and not verificar_senha("outra", antigo)
