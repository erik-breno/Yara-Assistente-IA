from yara.storage.local_repo import RepositorioLocal, nome_arquivo_limpo
from yara.storage.models import (
    STATUS_PENDENTE,
    STATUS_PUBLICADO,
    Documento,
    Feedback,
    Trecho,
    Video,
)


def test_popula_catalogo_inicial(tmp_path):
    repo = RepositorioLocal(tmp_path)
    videos = repo.listar_videos()
    assert {v.modulo for v in videos} == {"saude", "ambiental", "cultura"}
    assert all(v.status == STATUS_PUBLICADO for v in videos)


def test_crud_de_video_e_filtro_por_status(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    video = repo.salvar_video(Video(modulo="saude", titulo="Lavar as mãos", status=STATUS_PENDENTE))
    assert repo.listar_videos("saude", STATUS_PUBLICADO) == []
    video.status = STATUS_PUBLICADO
    repo.salvar_video(video)
    assert [v.titulo for v in repo.listar_videos("saude", STATUS_PUBLICADO)] == ["Lavar as mãos"]
    assert len(repo.listar_videos()) == 1  # atualizou, não duplicou
    repo.remover_video(video.id)
    assert repo.obter_video(video.id) is None


def test_ids_de_video_sao_unicos(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    ids = {repo.salvar_video(Video(modulo="cultura", titulo=f"v{i}")).id for i in range(20)}
    assert len(ids) == 20


def _trechos(n):
    return [Trecho(documento_id="", documento_nome="", ordem=i, texto=f"trecho {i}") for i in range(n)]


def test_documento_com_mesmo_nome_substitui_o_anterior(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    repo.salvar_documento(Documento(nome="cartilha.pdf"), b"v1", _trechos(3))
    novo = repo.salvar_documento(Documento(nome="cartilha.pdf"), b"versao2", _trechos(2))
    assert [d.nome for d in repo.listar_documentos()] == ["cartilha.pdf"]
    assert len(repo.listar_trechos()) == 2
    assert repo.baixar_documento(novo) == b"versao2"
    assert all(t.documento_nome == "cartilha.pdf" for t in repo.listar_trechos())


def test_remover_documento_apaga_arquivo_e_trechos(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    doc = repo.salvar_documento(Documento(nome="a.txt"), b"x", _trechos(2))
    repo.remover_documento(doc.id)
    assert repo.listar_documentos() == [] and repo.listar_trechos() == []
    assert list((tmp_path / "documentos").iterdir()) == []


def test_nome_de_arquivo_nao_escapa_da_pasta(tmp_path):
    assert nome_arquivo_limpo("../../etc/passwd") == "passwd"
    assert nome_arquivo_limpo("..\\..\\win.ini") == "win.ini"
    assert nome_arquivo_limpo("cartilha <saúde>.pdf") == "cartilha _saúde_.pdf"
    repo = RepositorioLocal(tmp_path, popular=False)
    doc = repo.salvar_documento(Documento(nome="../../fora.txt"), b"x", [])
    assert doc.nome == "fora.txt"
    assert not (tmp_path.parent / "fora.txt").exists()


def test_feedback(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    repo.registrar_feedback(Feedback(pergunta="p", resposta="r", nota=0))
    itens = repo.listar_feedback()
    assert len(itens) == 1 and itens[0].nota == 0


def test_dados_continuam_ao_reabrir(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    doc = repo.salvar_documento(Documento(nome="a.txt"), b"x", _trechos(2))
    repo.registrar_feedback(Feedback(pergunta="p", resposta="r", nota=1))
    de_novo = RepositorioLocal(tmp_path)  # não popula de novo um banco que já existe
    assert de_novo.listar_videos() == []
    assert [d.id for d in de_novo.listar_documentos()] == [doc.id]
    assert len(de_novo.listar_trechos()) == 2 and len(de_novo.listar_feedback()) == 1


def test_leitura_e_gravacao_ao_mesmo_tempo_nao_perdem_dados(tmp_path):
    """No JSON antigo, o Windows recusava ~metade das gravações com PermissionError."""
    import threading

    repo = RepositorioLocal(tmp_path)
    erros = []

    def ler():
        for _ in range(200):
            try:
                repo.listar_videos()
                repo.listar_trechos()
            except Exception as erro:  # noqa: BLE001
                erros.append(erro)

    def gravar(n):
        for i in range(50):
            try:
                repo.registrar_feedback(Feedback(pergunta=f"{n}-{i}", resposta="r", nota=1))
            except Exception as erro:  # noqa: BLE001
                erros.append(erro)

    threads = [threading.Thread(target=ler) for _ in range(3)] + [threading.Thread(target=gravar, args=(n,)) for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert erros == []
    assert len(repo.listar_feedback(limite=1000)) == 100


def test_falha_ao_trocar_documento_mantem_o_anterior(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    antigo = repo.salvar_documento(Documento(nome="cartilha.pdf"), b"v1", _trechos(2))
    quebrado = _trechos(1) + [Trecho(documento_id="", documento_nome="", ordem=1, texto=None)]
    try:
        repo.salvar_documento(Documento(nome="cartilha.pdf"), b"v2", quebrado)
    except Exception:  # noqa: BLE001
        pass
    else:
        raise AssertionError("o trecho sem texto deveria falhar")
    assert [d.id for d in repo.listar_documentos()] == [antigo.id]
    assert len(repo.listar_trechos()) == 2
    assert repo.baixar_documento(antigo) == b"v1"
    assert [p.name for p in (tmp_path / "documentos").iterdir()] == [antigo.caminho]


def test_migra_o_banco_json_da_versao_anterior(tmp_path):
    import json

    video = Video(modulo="saude", titulo="Água limpa", status=STATUS_PUBLICADO, topicos_chave=["hipoclorito"])
    doc = Documento(nome="cartilha.pdf", caminho="d1_cartilha.pdf", total_trechos=1)
    trecho = Trecho(documento_id=doc.id, documento_nome=doc.nome, ordem=0, texto="Ferva a água.", pagina=3)
    sem_dono = Trecho(documento_id="apagado", documento_nome="x", ordem=0, texto="órfão")
    antigo = {
        "videos": [video.para_dict()],
        "documentos": [doc.para_dict()],
        "trechos": [trecho.para_dict(), sem_dono.para_dict()],
        "feedback": [Feedback(pergunta="p", resposta="r", nota=0).para_dict()],
    }
    (tmp_path / "banco.json").write_text(json.dumps(antigo), encoding="utf-8")

    repo = RepositorioLocal(tmp_path)
    assert [(v.titulo, v.topicos_chave) for v in repo.listar_videos()] == [("Água limpa", ["hipoclorito"])]
    assert [d.nome for d in repo.listar_documentos()] == ["cartilha.pdf"]
    assert [(t.texto, t.pagina, t.fonte) for t in repo.listar_trechos()] == [("Ferva a água.", 3, "cartilha.pdf, p. 3")]
    assert len(repo.listar_feedback()) == 1
    assert not (tmp_path / "banco.json").exists() and (tmp_path / "banco.json.migrado").exists()


def test_embedding_volta_igual(tmp_path):
    repo = RepositorioLocal(tmp_path, popular=False)
    trecho = Trecho(documento_id="", documento_nome="", ordem=0, texto="texto com vetor", embedding=[0.1, -0.5, 0.25])
    repo.salvar_documento(Documento(nome="v.txt"), b"x", [trecho])
    assert repo.listar_trechos()[0].embedding == [0.1, -0.5, 0.25]
