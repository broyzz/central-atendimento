"""Datas no fuso da loja. Prazos e limites diários dependem dele, não do fuso do servidor."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")


def agora() -> datetime:
    return datetime.now(FUSO)


def hoje() -> date:
    return agora().date()
