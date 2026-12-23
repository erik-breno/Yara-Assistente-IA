"""Limites que valem para o servidor inteiro, e não só para uma aba do navegador.

Antes, o bloqueio do login e o limite de perguntas ficavam na sessão: bastava
recarregar a página para zerar. Aqui a contagem é guardada no processo do app e
dividida entre todas as pessoas conectadas.
"""

from __future__ import annotations

import math
import time
from collections import deque
from threading import Lock
from typing import Callable

LIMPAR_ACIMA_DE = 10_000  # chaves guardadas antes de jogar fora as que já expiraram


class JanelaDeTempo:
    """Conta eventos por chave (ex.: um IP) nos últimos ``janela_s`` segundos. Segura entre threads."""

    def __init__(self, maximo: int, janela_s: float, relogio: Callable[[], float] = time.monotonic):
        self.maximo = maximo
        self.janela_s = janela_s
        self._relogio = relogio
        self._eventos: dict[str, deque[float]] = {}
        self._trava = Lock()

    def _recentes(self, chave: str, agora: float) -> deque[float]:
        eventos = self._eventos.get(chave)
        if eventos is None:
            return deque()
        while eventos and eventos[0] <= agora - self.janela_s:
            eventos.popleft()
        if not eventos:
            del self._eventos[chave]
        return eventos

    def registrar(self, chave: str) -> None:
        with self._trava:
            agora = self._relogio()
            if len(self._eventos) > LIMPAR_ACIMA_DE:
                for antiga in list(self._eventos):
                    self._recentes(antiga, agora)
            self._recentes(chave, agora)
            self._eventos.setdefault(chave, deque()).append(agora)

    def espera(self, chave: str) -> int:
        """Segundos até poder de novo (0 = liberado)."""
        with self._trava:
            agora = self._relogio()
            eventos = self._recentes(chave, agora)
            if len(eventos) < self.maximo:
                return 0
            # libera quando sair da janela o evento que fez passar do limite
            return max(1, math.ceil(eventos[-self.maximo] + self.janela_s - agora))

    def limpar(self, chave: str) -> None:
        with self._trava:
            self._eventos.pop(chave, None)


class ControleLogin:
    """Senhas erradas: limite por endereço e um teto para o servidor todo.

    O IP pode ser falsificado, por isso o teto geral existe: mesmo trocando de IP a
    cada tentativa, ninguém testa mais que ``maximo_geral`` senhas por janela.
    """

    GERAL = "*"

    def __init__(self, maximo_por_ip: int = 5, maximo_geral: int = 20, janela_s: float = 900,
                 relogio: Callable[[], float] = time.monotonic):
        self._por_ip = JanelaDeTempo(maximo_por_ip, janela_s, relogio)
        self._geral = JanelaDeTempo(maximo_geral, janela_s, relogio)

    def espera(self, ip: str) -> int:
        return max(self._por_ip.espera(ip), self._geral.espera(self.GERAL))

    def falhou(self, ip: str) -> None:
        self._por_ip.registrar(ip)
        self._geral.registrar(self.GERAL)

    def acertou(self, ip: str) -> None:
        self._por_ip.limpar(ip)  # o teto geral continua contando


def tempo_por_extenso(segundos: int) -> str:
    if segundos < 60:
        return f"{segundos} segundos"
    minutos = math.ceil(segundos / 60)
    return "1 minuto" if minutos == 1 else f"{minutos} minutos"
