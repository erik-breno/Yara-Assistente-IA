"""Os componentes em HTML usam st.iframe: o st.components.v1.html está obsoleto e vai sair do Streamlit."""

from streamlit.testing.v1 import AppTest

from yara.config import ROOT_DIR


def test_codigo_nao_usa_components_html():
    usos = [str(p.relative_to(ROOT_DIR)) for p in (ROOT_DIR / "yara").rglob("*.py") if "components.v1" in p.read_text(encoding="utf-8")]
    assert usos == []


def _componentes():
    from yara.services import tts
    from yara.ui import componentes
    from yara.ui.pages import alfabetizacao

    original = tts.sintetizar_varios
    tts.sintetizar_varios = lambda textos, voz, velocidade="+0%": [b""] * len(textos)  # sem rede
    try:
        componentes.botao_copiar("Resposta com </script> no meio")
        componentes.botao_audio(b"ID3audio", "🔊 Ouvir")
        componentes.botao_audio(b"", "não aparece")
        alfabetizacao.render()
    finally:
        tts.sintetizar_varios = original


def test_componentes_viram_iframes_com_o_html_certo():
    app = AppTest.from_function(_componentes, default_timeout=60).run()
    assert not app.exception
    iframes = [e.proto.srcdoc for e in app.get("iframe")]
    assert len(iframes) == 3  # copiar, áudio e escolinha; áudio vazio não desenha nada
    copiar, audio, escolinha = iframes
    assert "navigator.clipboard" in copiar and "</script> no meio" not in copiar  # texto escapado
    assert "data:audio/mp3;base64," in audio and "🔊 Ouvir" in audio
    assert "Escolinha de Voz da Professora Yara" in escolinha and "__DADOS__" not in escolinha
    assert all("margin: 0" in html for html in (copiar, audio))

