"""Importação de extratos: OFX (qualquer banco) e CSV/XLSX (com mapeamento de colunas).

Fluxo: parse -> preview (com categoria sugerida e aviso de duplicata) -> você revisa -> commit.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from datetime import date, timedelta

import openpyxl

from ..categorizer import Categorizer
from ..services import create_transaction, get_account, invoice_month, make_hash
from ..util import normalize, parse_date, strip_accents, to_cents


def _h(x) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$ ]+", " ", strip_accents(str(x).lower()))).strip()

# ---------------- OFX ----------------


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def parse_ofx(data: bytes) -> list[dict]:
    """Lê OFX 1.x (SGML, sem tags de fechamento) e 2.x (XML)."""
    text = _decode(data)
    out = []
    for block in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", text, re.S | re.I):
        def tag(name):
            m = re.search(rf"<{name}>([^<\r\n]*)", block, re.I)
            return m.group(1).strip() if m else ""
        amount = to_cents(tag("TRNAMT"))
        desc = tag("MEMO") or tag("NAME") or tag("TRNTYPE")
        name = tag("NAME")
        if name and name.lower() not in desc.lower():
            desc = f"{name} {desc}".strip() if tag("MEMO") else name
        out.append({"date": parse_date(tag("DTPOSTED")[:8]), "description": desc, "signed_cents": amount,
                    "fitid": tag("FITID"), "installment": None})
    return out


# ---------------- CSV / XLSX ----------------


def read_table(data: bytes, filename: str) -> list[list[str]]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        ws = wb.worksheets[0]
        return [[("" if v is None else v.isoformat()[:10] if hasattr(v, "isoformat") else str(v)) for v in row]
                for row in ws.iter_rows(values_only=True)]
    text = _decode(data).lstrip("﻿")
    sample = text[:4000]
    delim = max([";", ",", "\t", "|"], key=sample.count)
    return [row for row in csv.reader(io.StringIO(text), delimiter=delim)]


def find_header(table: list[list[str]]) -> int:
    """Primeira linha que parece cabeçalho (tem 'data' e 'valor'/'descrição')."""
    for i, row in enumerate(table[:30]):
        cells = [_h(c) for c in row]
        if any(c.startswith("data") for c in cells) and any(("valor" in c or "descri" in c or "historico" in c or "lancamento" in c) for c in cells):
            return i
    return 0


def guess_mapping(headers: list[str]) -> dict:
    h = [_h(x) for x in headers]

    def pick(*cands, avoid=()):
        for cand in cands:
            for i, x in enumerate(h):
                if cand in x and not any(a in x for a in avoid):
                    return i
        return None

    m = {
        "date": pick("data de compra", "data lancamento", "data", avoid=("vencimento",)),
        "description": pick("descricao", "historico", "lancamento", "estabelecimento", "detalhe", "titulo", "nome"),
        "amount": pick("valor em r", "valor r", "valor", "quantia", "montante", avoid=("us", "cotacao", "dolar")),
        "credit": pick("entrada", "credito"),
        "debit": pick("saida", "debito"),
        "installment": pick("parcela"),
        "category_hint": pick("categoria"),
    }
    if m["amount"] is not None:
        m["credit"] = m["debit"] = None
    # fatura de cartão costuma vir com compras positivas
    m["invert"] = False
    return m


def rows_from_table(table: list[list[str]], mapping: dict, header_row: int) -> list[dict]:
    out = []
    for row in table[header_row + 1:]:
        if not any(str(x).strip() for x in row):
            continue

        def col(key):
            i = mapping.get(key)
            if i is None or i == "" or int(i) >= len(row):
                return ""
            return str(row[int(i)]).strip()

        d = parse_date(col("date"))
        desc = col("description")
        if not d or not desc:
            continue
        try:
            if mapping.get("amount") not in (None, ""):
                cents = to_cents(col("amount"))
            else:
                cents = to_cents(col("credit") or 0) - abs(to_cents(col("debit") or 0))
        except ValueError:
            continue
        if mapping.get("invert"):
            cents = -cents
        inst = None
        m = re.match(r"^\s*(\d+)\s*(?:/|de)\s*(\d+)", col("installment"))
        if m and int(m[2]) > 1:
            inst = (int(m[1]), int(m[2]))
        out.append({"date": d, "description": desc, "signed_cents": cents, "fitid": "", "installment": inst,
                    "category_hint": col("category_hint")})
    return out


# ---------------- preview / commit ----------------


def detect_card_csv(rows: list[dict]) -> bool:
    """Fatura de cartão: maioria dos valores positivos = compras."""
    if not rows:
        return False
    pos = sum(1 for r in rows if r["signed_cents"] > 0)
    return pos / len(rows) > 0.7


def build_preview(c: sqlite3.Connection, parsed: list[dict], account_id: int, invoice: str | None,
                  card_positive_is_expense: bool | None = None) -> list[dict]:
    acc = get_account(c, account_id)
    if not acc:
        raise ValueError("Escolha a conta do extrato")
    is_card = acc["type"] == "credit_card"
    if card_positive_is_expense is None:
        card_positive_is_expense = is_card and detect_card_csv(parsed)
    cat = Categorizer(c)
    out = []
    for i, r in enumerate(parsed):
        cents = r["signed_cents"]
        if card_positive_is_expense:
            cents = -cents
        if cents == 0:
            continue
        kind = "expense" if cents < 0 else "income"
        amount = abs(cents)
        desc = re.sub(r"\s+", " ", r["description"]).strip()
        sug = cat.suggest(desc, kind, account_id)
        item = {"idx": i, "date": r["date"], "description": desc, "amount_cents": amount, "kind": kind,
                "account_id": account_id, "category_id": sug.get("category_id"), "confidence": sug.get("confidence", 0),
                "reason": sug.get("reason"), "to_account_id": None, "installment": r.get("installment"),
                "include": True, "duplicate_of": None}
        # pagamento de fatura dentro da própria fatura é estorno do saldo, não entrada
        if is_card and kind == "income" and re.search(r"pagamento|pgto|pag fatura|inclusao de pagamento", normalize(desc) + " " + desc.lower()):
            item["include"] = False
            item["reason"] = "pagamento da fatura (já entra como transferência quando você paga)"
        if sug.get("kind") == "transfer":
            other = sug.get("to_account_id")
            item["kind"] = "transfer"
            item["category_id"] = None
            if kind == "expense":
                item["to_account_id"] = other
            else:   # dinheiro entrando vindo de outra conta sua
                item["to_account_id"] = account_id
                item["account_id"] = other
        if is_card:
            if invoice:
                item["ref_month"] = invoice
            else:
                item["ref_month"] = invoice_month(acc, r["date"])
        else:
            item["ref_month"] = r["date"][:7]
        item["import_hash"] = make_hash(account_id, r["date"], cents, desc, r.get("fitid") or "")
        item["duplicate_of"] = find_duplicate(c, item, is_card)
        if item["duplicate_of"]:
            item["include"] = False
        out.append(item)
    return out


def find_duplicate(c: sqlite3.Connection, item: dict, is_card: bool) -> dict | None:
    h = c.execute("SELECT id, description, date FROM transactions WHERE import_hash=?", (item["import_hash"],)).fetchone()
    if h:
        return {"id": h[0], "description": h[1], "date": h[2], "exact": True}
    # parcela de compra que já existe (projetada) no app
    if item.get("installment"):
        no, total = item["installment"]
        r = c.execute("""SELECT id, description, date FROM transactions WHERE account_id=? AND installment_no=? AND installment_total=?
                         AND ABS(amount_cents-?)<=2""", (item["account_id"], no, total, item["amount_cents"])).fetchall()
        for x in r:
            if _similar(x[1], item["description"]):
                return {"id": x[0], "description": x[1], "date": x[2], "exact": False}
    d = date.fromisoformat(item["date"])
    lo, hi = (d - timedelta(days=4)).isoformat(), (d + timedelta(days=4)).isoformat()
    accs = [item["account_id"]]
    if item.get("to_account_id"):
        accs.append(item["to_account_id"])
    r = c.execute(f"""SELECT id, description, date FROM transactions WHERE amount_cents=? AND date BETWEEN ? AND ?
                      AND (account_id IN ({','.join('?' * len(accs))}) OR to_account_id IN ({','.join('?' * len(accs))}))
                      ORDER BY ABS(julianday(date)-julianday(?)) LIMIT 1""",
                  (item["amount_cents"], lo, hi, *accs, *accs, item["date"])).fetchone()
    if r:
        return {"id": r[0], "description": r[1], "date": r[2], "exact": False}
    return None


def _similar(a: str, b: str) -> bool:
    ta, tb = set(normalize(a).split()), set(normalize(b).split())
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.5 or normalize(a)[:6] == normalize(b)[:6]


def commit_rows(c: sqlite3.Connection, items: list[dict], source: str) -> dict:
    created, skipped = 0, 0
    for it in items:
        if not it.get("include"):
            skipped += 1
            continue
        data = {"date": it["date"], "ref_month": it.get("ref_month"), "description": it["description"],
                "amount_cents": int(it["amount_cents"]), "kind": it["kind"], "account_id": it.get("account_id"),
                "to_account_id": it.get("to_account_id"), "category_id": it.get("category_id") or None,
                "paid": 1, "source": source, "import_hash": it.get("import_hash")}
        if it["kind"] == "transfer":
            data["category_id"] = None
        inst = it.get("installment")
        if inst:
            data["installment_no"], data["installment_total"] = inst
            data["notes"] = f"parcela {inst[0]}/{inst[1]}"
        if c.execute("SELECT 1 FROM transactions WHERE import_hash=?", (data["import_hash"],)).fetchone():
            skipped += 1
            continue
        create_transaction(c, data)
        created += 1
        # aprende: se você mudou a categoria sugerida, a próxima sugestão já usa o histórico atualizado
    return {"created": created, "skipped": skipped}


def save_preset(c: sqlite3.Connection, name: str, mapping: dict) -> None:
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (f"csv_preset:{name}", json.dumps(mapping)))


def presets(c: sqlite3.Connection) -> dict:
    out = {r[0].split(":", 1)[1]: json.loads(r[1]) for r in c.execute("SELECT key,value FROM settings WHERE key LIKE 'csv_preset:%'")}
    return out
