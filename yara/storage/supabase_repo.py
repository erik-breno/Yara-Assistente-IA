"""Repositório no Supabase (Postgres + Storage): os dados não se perdem entre reinícios.

Usa a chave secreta (service_role), que fica só no servidor Streamlit e
nunca chega ao navegador. As permissões de edição são verificadas pela
própria aplicação (login do professor). Veja ``supabase/schema.sql``.
"""

from __future__ import annotations

from pathlib import Path

from yara.config import Settings
from yara.storage.local_repo import nome_arquivo_limpo
from yara.storage.models import Documento, Feedback, Trecho, Video

TAMANHO_PAGINA = 1000
TAMANHO_LOTE = 200

_COLUNAS_VIDEO = (
    "id, modulo, titulo, categoria, duracao, descricao, video_url, topicos_chave, "
    "perguntas_rapidas, status, origem, criado_por, criado_em"
)


class RepositorioSupabase:
    nome_backend = "supabase"
    persistente = True

    def __init__(self, settings: Settings, client=None):
        if client is None:
            from supabase import create_client

            client = create_client(settings.supabase_url, settings.supabase_key)
        self.db = client
        self.bucket = settings.supabase_bucket

    # ------------------------------------------------------------------ vídeos
    def listar_videos(self, modulo: str | None = None, status: str | None = None) -> list[Video]:
        consulta = self.db.table("videos").select(_COLUNAS_VIDEO)
        if modulo:
            consulta = consulta.eq("modulo", modulo)
        if status:
            consulta = consulta.eq("status", status)
        linhas = consulta.order("criado_em", desc=True).execute().data or []
        return [Video.de_dict(linha) for linha in linhas]

    def obter_video(self, video_id: str) -> Video | None:
        linhas = self.db.table("videos").select(_COLUNAS_VIDEO).eq("id", video_id).limit(1).execute().data
        return Video.de_dict(linhas[0]) if linhas else None

    def salvar_video(self, video: Video) -> Video:
        self.db.table("videos").upsert(video.para_dict()).execute()
        return video

    def remover_video(self, video_id: str) -> None:
        self.db.table("videos").delete().eq("id", video_id).execute()

    # -------------------------------------------------------------- documentos
    def listar_documentos(self) -> list[Documento]:
        linhas = self.db.table("documentos").select("*").order("nome").execute().data or []
        return [Documento.de_dict(linha) for linha in linhas]

    def salvar_documento(self, documento: Documento, conteudo: bytes, trechos: list[Trecho]) -> Documento:
        """Grava o novo por inteiro antes de apagar o antigo: se o envio falhar, o anterior continua.

        A API do Supabase não tem transação e o nome é único no banco; por isso o novo
        entra com um nome provisório e só recebe o nome certo depois que o antigo sai.
        """
        nome = nome_arquivo_limpo(documento.nome)
        extensao = Path(nome).suffix.lower() or ".bin"
        documento.caminho = f"{documento.id}{extensao}"  # chave ASCII, aceita pelo Storage
        documento.tamanho_bytes = len(conteudo)
        documento.total_trechos = len(trechos)
        armazenamento = self.db.storage.from_(self.bucket)
        armazenamento.upload(documento.caminho, conteudo, {"content-type": _tipo_mime(extensao), "upsert": "true"})

        documento.nome = f"{nome}.enviando-{documento.id}"
        linhas = []
        for trecho in trechos:
            linha = trecho.para_dict()
            linha.pop("documento_nome", None)
            linha["documento_id"] = documento.id
            linhas.append(linha)
        try:
            self.db.table("documentos").insert(documento.para_dict()).execute()
            for inicio in range(0, len(linhas), TAMANHO_LOTE):
                self.db.table("documento_trechos").insert(linhas[inicio : inicio + TAMANHO_LOTE]).execute()
        except Exception:
            # desfaz o que entrou; os trechos saem em cascata
            try:
                self.db.table("documentos").delete().eq("id", documento.id).execute()
                armazenamento.remove([documento.caminho])
            except Exception:
                pass
            raise

        antigos = self.db.table("documentos").select("id").eq("nome", nome).execute().data or []
        for antigo in antigos:
            self.remover_documento(antigo["id"])
        self.db.table("documentos").update({"nome": nome}).eq("id", documento.id).execute()
        documento.nome = nome
        return documento

    def remover_documento(self, documento_id: str) -> None:
        linhas = self.db.table("documentos").select("caminho").eq("id", documento_id).execute().data or []
        caminhos = [linha["caminho"] for linha in linhas if linha.get("caminho")]
        if caminhos:
            try:
                self.db.storage.from_(self.bucket).remove(caminhos)
            except Exception:
                pass  # o arquivo pode já ter sido apagado manualmente
        # documento_trechos é apagado em cascata (ON DELETE CASCADE)
        self.db.table("documentos").delete().eq("id", documento_id).execute()

    def baixar_documento(self, documento: Documento) -> bytes:
        try:
            return self.db.storage.from_(self.bucket).download(documento.caminho)
        except Exception:
            return b""

    def listar_trechos(self) -> list[Trecho]:
        trechos: list[Trecho] = []
        inicio = 0
        while True:
            linhas = (
                self.db.table("documento_trechos")
                .select("documento_id, ordem, pagina, texto, embedding, documentos(nome)")
                .order("id")
                .range(inicio, inicio + TAMANHO_PAGINA - 1)
                .execute()
                .data
                or []
            )
            for linha in linhas:
                linha["documento_nome"] = (linha.pop("documentos", None) or {}).get("nome", "")
                trechos.append(Trecho.de_dict(linha))
            if len(linhas) < TAMANHO_PAGINA:
                return trechos
            inicio += TAMANHO_PAGINA

    # -------------------------------------------------------------- feedback
    def registrar_feedback(self, feedback: Feedback) -> None:
        self.db.table("feedback").insert(feedback.para_dict()).execute()

    def listar_feedback(self, limite: int = 200) -> list[Feedback]:
        linhas = self.db.table("feedback").select("*").order("criado_em", desc=True).limit(limite).execute().data
        return [Feedback.de_dict(linha) for linha in linhas or []]

    # -------------------------------------------------------------- professores
    def eh_professor(self, user_id: str) -> bool:
        linhas = self.db.table("professores").select("user_id").eq("user_id", user_id).limit(1).execute().data
        return bool(linhas)


def _tipo_mime(extensao: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }.get(extensao, "application/octet-stream")
