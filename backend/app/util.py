"""Funções utilitárias: dinheiro, meses e normalização de texto."""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, datetime


# ---------- dinheiro (sempre em centavos, inteiro) ----------

def to_cents(value) -> int:
    """Converte número/str ("1.234,56", "1234.56", 12.5) para centavos."""
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValueError("valor inválido")
    if isinstance(value, int):
        return value * 100
    if isinstance(value, float):
        return int(round(value * 100))
    s = str(value).strip().replace("R$", "").replace(" ", "").replace(" ", "")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("-()+")
    if "," in s and "." in s:
        # o separador que aparece por último é o decimal
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    cents = int(round(float(s) * 100))
    return -cents if neg else cents


# ---------- meses ----------

def month_of(d: date | str) -> str:
    if isinstance(d, str):
        return d[:7]
    return f"{d.year:04d}-{d.month:02d}"


def add_months(month: str, n: int) -> str:
    y, m = int(month[:4]), int(month[5:7])
    idx = y * 12 + (m - 1) + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_diff(a: str, b: str) -> int:
    """Quantos meses de a até b."""
    return (int(b[:4]) * 12 + int(b[5:7])) - (int(a[:4]) * 12 + int(a[5:7]))


def days_in_month(month: str) -> int:
    return calendar.monthrange(int(month[:4]), int(month[5:7]))[1]


def date_in_month(month: str, day: int) -> str:
    day = max(1, min(int(day), days_in_month(month)))
    return f"{month}-{day:02d}"


def parse_date(value) -> str | None:
    """Aceita date/datetime, 'YYYY-MM-DD', 'DD/MM/YYYY', 'DD/MM/YY', 'YYYYMMDD...'."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    s = str(value).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        y = int(m[3])
        if y < 100:
            y += 2000
        return f"{y:04d}-{int(m[2]):02d}-{int(m[1]):02d}"
    m = re.match(r"^(\d{4})(\d{2})(\d{2})", s)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    return None


def today() -> str:
    return date.today().isoformat()


def current_month() -> str:
    return month_of(date.today())


# ---------- texto ----------

def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


_NOISE = [
    r"\bpix (enviado|recebido)\b", r"\btransferencia (enviada|recebida)\b", r"\bcompra (no )?(debito|credito)\b",
    r"\bpagamento\b", r"\bpag\b", r"\bpgto\b", r"\bdebito\b", r"\bcredito\b", r"\bparcela\b",
    r"\bltda\b", r"\bme\b", r"\beireli\b", r"\bs/?a\b", r"\bcom br\b",
]


def normalize(desc: str | None) -> str:
    """Normaliza descrições para comparar e aprender ('IFD*PAIVA PIZZ' -> 'ifd paiva pizz')."""
    if not desc:
        return ""
    s = strip_accents(str(desc).lower())
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\b\d+\b", " ", s)          # números soltos (datas, parcelas, ids)
    for pat in _NOISE:
        s = re.sub(pat, " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tokens(desc: str | None) -> list[str]:
    return [t for t in normalize(desc).split() if len(t) >= 3]
