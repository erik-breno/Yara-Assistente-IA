"""Repositório local em SQLite (um arquivo ``banco.sqlite3`` + a pasta ``documentos``).

É o banco da versão offline e do desenvolvimento. O SQLite aguenta várias pessoas
lendo e gravando ao mesmo tempo; o JSON de antes perdia gravações no Windows,
que não deixa trocar um arquivo enquanto outra parte do app o está lendo.

ATENÇÃO: em hospedagens gratuitas (Render, Streamlit Cloud) o disco é apagado a
cada reinício, por isso lá use o Supabase.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from yara.storage.models import Documento, Feedback, Trecho, Video
from yara.storage.seed import carregar_videos_iniciais

ESQUEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY, modulo TEXT NOT NULL, titulo TEXT NOT NULL, categoria TEXT NOT NULL,
    duracao TEXT NOT NULL, descricao TEXT NOT NULL, video_url TEXT, topicos_chave TEXT NOT NULL,
    perguntas_rapidas TEXT NOT NULL, status TEXT NOT NULL, origem TEXT NOT NULL,
    criado_por TEXT NOT NULL, criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS videos_modulo_status ON videos (modulo, status);
CREATE TABLE IF NOT EXISTS documentos (
    id TEXT PRIMARY KEY, nome TEXT NOT NULL UNIQUE, caminho TEXT NOT NULL, tamanho_bytes INTEGER NOT NULL,
    total_trechos INTEGER NOT NULL, criado_por TEXT NOT NULL, criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documento_trechos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id TEXT NOT NULL REFERENCES documentos (id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL, pagina INTEGER, texto TEXT NOT NULL, embedding TEXT
);
CREATE INDEX IF NOT EXISTS trechos_documento ON documento_trechos (documento_id);
CREATE TABLE IF NOT EXISTS feedback (
    id TEXT PRIMARY KEY, pergunta TEXT NOT NULL, resposta TEXT NOT NULL, nota INTEGER NOT NULL,
    modo TEXT NOT NULL, criado_em TEXT NOT NULL
);
"""

# Colunas que guardam listas, gravadas como texto JSON
_COLUNAS_JSON = {"topicos_chave", "perguntas_rapidas", "embedding"}


def nome_arquivo_limpo(nome: str) -> str:
    """Remove pastas e caracteres perigosos do nome enviado pelo usuário."""
    base = Path(nome.replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ]", "_", base).strip(" .")
    return base[:120] or "documento"


def _para_linha(dados: dict) -> dict:
    return {k: json.dumps(v, ensure_ascii=False) if k in _COLUNAS_JSON and v is not None else v for k, v in dados.items()}


def _de_linha(linha: sqlite3.Row) -> dict:
    dados = dict(linha)
    for coluna in _COLUNAS_JSON & dados.keys():
        if dados[coluna] is not None:
            dados[coluna] = json.loads(dados[coluna])
    return dados


def _inserir(conexao: sqlite3.Connection, tabela: str, dados: dict, ao_repetir: str = "") -> None:
    linha = _para_linha(dados)
    colunas = ", ".join(linha)
    marcas = ", ".join(f":{c}" for c in linha)
    conexao.execute(f"INSERT INTO {tabela} ({colunas}) VALUES ({marcas}) {ao_repetir}", linha)


class RepositorioLocal:
    nome_backend = "local"
    persistente = False

    def __init__(self, pasta: Path, popular: bool = True):
        self.pasta = Path(pasta)
        self.pasta_docs = self.pasta / "documentos"
        self.arquivo = self.pasta / "banco.sqlite3"
        self.pasta_docs.mkdir(parents=True, exist_ok=True)
        novo = not self.arquivo.exists()
        with self._conexao() as conexao:
            conexao.execute("PRAGMA journal_mode=WAL")  # leituras não esperam as gravações
            conexao.executescript(ESQUEMA)
        if not novo:
            return
        antigo = self.pasta / "banco.json"
        if antigo.exists():
            self._migrar_json(antigo)
        elif popular:
            with self._conexao() as conexao:
                for video in carregar_videos_iniciais():
                    _inserir(conexao, "videos", video.para_dict())

    # ---------------------------------------------------------------- internos
    @contextmanager
    def _conexao(self) -> Iterator[sqlite3.Connection]:
        """Uma conexão por operação: o Streamlit atende cada pessoa numa thread diferente.
        Tudo dentro do ``with`` é gravado junto, ou nada é gravado."""
        conexao = sqlite3.connect(self.arquivo, timeout=30)
        conexao.row_factory = sqlite3.Row
        conexao.execute("PRAGMA foreign_keys=ON")
        try:
            with conexao:
                yield conexao
        finally:
            conexao.close()

    def _migrar_json(self, antigo: Path) -> None:
        """Traz os dados do banco.json da versão anterior. O arquivo fica guardado como .migrado."""
        dados = json.loads(antigo.read_text(encoding="utf-8"))
        with self._conexao() as conexao:
            for v in dados.get("videos", []):
                _inserir(conexao, "videos", Video.de_dict(v).para_dict(), "ON CONFLICT (id) DO NOTHING")
            for d in dados.get("documentos", []):
                _inserir(conexao, "documentos", Documento.de_dict(d).para_dict(), "ON CONFLICT DO NOTHING")
            documentos = {linha["id"] for linha in conexao.execute("SELECT id FROM documentos")}
            for t in dados.get("trechos", []):
                trecho = Trecho.de_dict(t).para_dict()
                trecho.pop("documento_nome")
                if trecho["documento_id"] in documentos:
                    _inserir(conexao, "documento_trechos", trecho)
            for f in dados.get("feedback", []):
                _inserir(conexao, "feedback", Feedback.de_dict(f).para_dict(), "ON CONFLICT (id) DO NOTHING")
        antigo.replace(antigo.with_name(antigo.name + ".migrado"))

    # ------------------------------------------------------------------ vídeos
    def listar_videos(self, modulo: str | None = None, status: str | None = None) -> list[Video]:
        filtros = {"modulo": modulo, "status": status}
        condicoes = " AND ".join(f"{c} = :{c}" for c, v in filtros.items() if v) or "1"
        with self._conexao() as conexao:
            linhas = conexao.execute(
                f"SELECT * FROM videos WHERE {condicoes} ORDER BY criado_em DESC, rowid", filtros
            ).fetchall()
        return [Video.de_dict(_de_linha(linha)) for linha in linhas]

    def obter_video(self, video_id: str) -> Video | None:
        with self._conexao() as conexao:
            linha = conexao.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        return Video.de_dict(_de_linha(linha)) if linha else None

    def salvar_video(self, video: Video) -> Video:
        dados = video.para_dict()
        atualizar = ", ".join(f"{c} = excluded.{c}" for c in dados if c != "id")
        with self._conexao() as conexao:
            _inserir(conexao, "videos", dados, f"ON CONFLICT (id) DO UPDATE SET {atualizar}")
        return video

    def remover_video(self, video_id: str) -> None:
        with self._conexao() as conexao:
            conexao.execute("DELETE FROM videos WHERE id = ?", (video_id,))

    # -------------------------------------------------------------- documentos
    def listar_documentos(self) -> list[Documento]:
        with self._conexao() as conexao:
            linhas = conexao.execute("SELECT * FROM documentos").fetchall()
        return sorted((Documento.de_dict(dict(linha)) for linha in linhas), key=lambda d: d.nome.lower())

    def salvar_documento(self, documento: Documento, conteudo: bytes, trechos: list[Trecho]) -> Documento:
        """Grava o arquivo novo antes de apagar o antigo: se algo falhar, o documento anterior continua."""
        documento.nome = nome_arquivo_limpo(documento.nome)
        caminho = self.pasta_docs / f"{documento.id}_{documento.nome}"
        caminho.write_bytes(conteudo)
        documento.caminho = caminho.name
        documento.tamanho_bytes = len(conteudo)
        documento.total_trechos = len(trechos)
        try:
            with self._conexao() as conexao:
                antigos = conexao.execute("SELECT caminho FROM documentos WHERE nome = ?", (documento.nome,)).fetchall()
                conexao.execute("DELETE FROM documentos WHERE nome = ?", (documento.nome,))  # trechos vão junto
                _inserir(conexao, "documentos", documento.para_dict())
                for trecho in trechos:
                    trecho.documento_id = documento.id
                    trecho.documento_nome = documento.nome
                    linha = trecho.para_dict()
                    linha.pop("documento_nome")
                    _inserir(conexao, "documento_trechos", linha)
        except Exception:
            caminho.unlink(missing_ok=True)
            raise
        for antigo in antigos:
            if antigo["caminho"] and antigo["caminho"] != caminho.name:
                (self.pasta_docs / Path(antigo["caminho"]).name).unlink(missing_ok=True)
        return documento

    def remover_documento(self, documento_id: str) -> None:
        with self._conexao() as conexao:
            linha = conexao.execute("SELECT caminho FROM documentos WHERE id = ?", (documento_id,)).fetchone()
            conexao.execute("DELETE FROM documentos WHERE id = ?", (documento_id,))
        if linha and linha["caminho"]:
            (self.pasta_docs / Path(linha["caminho"]).name).unlink(missing_ok=True)

    def baixar_documento(self, documento: Documento) -> bytes:
        caminho = self.pasta_docs / Path(documento.caminho).name
        return caminho.read_bytes() if caminho.exists() else b""

    def listar_trechos(self) -> list[Trecho]:
        with self._conexao() as conexao:
            linhas = conexao.execute(
                "SELECT t.*, d.nome AS documento_nome FROM documento_trechos t "
                "JOIN documentos d ON d.id = t.documento_id ORDER BY t.id"
            ).fetchall()
        return [Trecho.de_dict(_de_linha(linha)) for linha in linhas]

    # -------------------------------------------------------------- feedback
    def registrar_feedback(self, feedback: Feedback) -> None:
        with self._conexao() as conexao:
            _inserir(conexao, "feedback", feedback.para_dict())

    def listar_feedback(self, limite: int = 200) -> list[Feedback]:
        with self._conexao() as conexao:
            linhas = conexao.execute(
                "SELECT * FROM feedback ORDER BY criado_em DESC, rowid DESC LIMIT ?", (limite,)
            ).fetchall()
        return [Feedback.de_dict(dict(linha)) for linha in linhas]
