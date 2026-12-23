"""Uma falha da voz (internet caiu) não pode ficar guardada no cache até reiniciar o app."""

import pytest

from yara.alfabetizacao import carregar_trilha, textos_para_audio
from yara.services import tts
from yara.ui import contexto as ctx
from yara.ui.pages import alfabetizacao


@pytest.fixture(autouse=True)
def cache_vazio():
    ctx._audio_fala_guardado.clear()
    alfabetizacao._audios_completos.clear()
    yield
    ctx._audio_fala_guardado.clear()
    alfabetizacao._audios_completos.clear()


def test_falha_da_voz_nao_fica_no_cache(monkeypatch):
    respostas = iter([b"", b"audio-ok"])
    chamadas = []

    def sintetizar(texto, voz, velocidade="+0%"):
        chamadas.append(texto)
        return next(respostas)

    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    assert ctx.audio_fala("Olá!") == b""  # internet caiu
    assert ctx.audio_fala("Olá!") == b"audio-ok"  # voltou: gera de novo
    assert ctx.audio_fala("Olá!") == b"audio-ok"  # agora vem do cache
    assert len(chamadas) == 2


def test_trilha_incompleta_nao_fica_no_cache(monkeypatch):
    total = len(textos_para_audio(carregar_trilha()))
    lotes = iter([[b"a"] * (total - 1) + [b""], [b"a"] * total])
    chamadas = []

    def sintetizar_varios(textos, voz, velocidade="+0%"):
        chamadas.append(len(textos))
        return next(lotes)

    monkeypatch.setattr(tts, "sintetizar_varios", sintetizar_varios)
    primeira = alfabetizacao._audios_da_trilha("voz")
    assert len(primeira) == total and primeira[-1] == ""  # usa o que veio; o navegador fala o resto
    assert all(alfabetizacao._audios_da_trilha("voz"))  # tentou de novo e veio completa
    assert all(alfabetizacao._audios_da_trilha("voz"))  # agora vem do cache
    assert chamadas == [total, total]
