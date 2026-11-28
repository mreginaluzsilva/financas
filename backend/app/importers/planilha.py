"""Importa a planilha financeira do Google Sheets (exportada como .xlsx).

Cada aba mensal tem os blocos: Fixos | Parcelas | Gastos do Mês | Entradas | Saídas | Investimentos.
A posição das linhas varia um pouco entre os meses, então os blocos são localizados pelos títulos.
"""
from __future__ import annotations

import io
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime

import openpyxl

from ..services import insert_tx
from ..util import add_months, date_in_month, normalize, parse_date, to_cents

MONTHS_PT = {"janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
             "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}

SKIP_INCOME = ("saldo remanescente", "dinheiro atual", "total")

INCOME_GUESS = [
    (("salario", "bolsa", "estagio", "pibic", "caju"), "Salário/Bolsa"),
    (("venda",), "Vendas"),
    (("resgate", "rendimento", "lucro", "investimento", "pix da rf", "cdb"), "Rendimentos"),
]


def _cents(v):
    try:
        return to_cents(v)
    except (ValueError, TypeError):
        return None


def _s(v) -> str:
    return str(v).strip() if v is not None else ""


def _payment(tipo: str, accounts: dict) -> tuple[int | None, str | None]:
    t = normalize(tipo)
    raw = (tipo or "").lower()
    if "nub" in t:
        return accounts.get("Nubank Crédito"), "credito"
    if "c6" in t and ("cred" in raw or "créd" in raw):
        return accounts.get("C6 Crédito"), "credito"
    if "deb" in raw or "déb" in raw:
        return accounts.get("C6 Conta"), "debito"
    if "pix" in t:
        return accounts.get("C6 Conta"), "pix"
    if "bb" in t.split():
        return accounts.get("C6 Conta"), "pix"
    return accounts.get("C6 Conta"), None


def _parse_installment(v) -> tuple[int, int] | None:
    """'19/48' -> (19, 48). O Google Sheets às vezes converte '6/10' em data (6 de outubro): dia=parcela, mês=total."""
    if v is None or v == "":
        return None
    if isinstance(v, (datetime, date)):
        return v.day, v.month
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", str(v))
    if m:
        return int(m[1]), int(m[2])
    return None


def _sheet_month(ws, year_hint: int) -> str | None:
    h2 = ws["H2"].value
    if isinstance(h2, (datetime, date)):
        return f"{h2.year:04d}-{h2.month:02d}"
    name = normalize(_s(h2))
    for k, v in MONTHS_PT.items():
        if normalize(k) == name:
            return f"{year_hint:04d}-{v:02d}"
    return None


def _find(ws, col: int, text: str, start: int = 1, end: int = 120) -> int | None:
    t = normalize(text)
    for r in range(start, min(end, ws.max_row) + 1):
        if normalize(_s(ws.cell(r, col).value)).startswith(t):
            return r
    return None


def parse_workbook(data: bytes) -> dict:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    years = [_sheet_month(ws, 0) for ws in wb.worksheets]
    year_hint = next((int(y[:4]) for y in years if y and not y.startswith("0000")), date.today().year)
    months: dict[str, dict] = {}
    skipped: list[str] = []
    budgets: dict[str, int] = {}
    openings: dict[str, int] = {}

    for ws in wb.worksheets:
        if ws.title.strip().lower() == "meio zoado":
            continue
        month = _sheet_month(ws, year_hint)
        if not month or normalize(_s(ws["C8"].value)) != "fixos":
            continue
        blk = {"fixed": [], "installments": [], "expenses": [], "income": [], "investments": []}

        # ---- Fixos (C..I), da linha do cabeçalho até "Total de Parcelas"/"Total de Cartão"
        hdr = _find(ws, 3, "Nome", 8, 12) or 9
        stop = _find(ws, 3, "Total de", hdr + 1) or hdr + 13
        for r in range(hdr + 1, stop):
            name, val = _s(ws.cell(r, 3).value), ws.cell(r, 9).value
            if not name or val in (None, ""):
                continue
            day = ws.cell(r, 6).value
            day = day.day if isinstance(day, (datetime, date)) else int(float(day)) if day not in (None, "") else 1
            blk["fixed"].append({"name": name, "paid": bool(ws.cell(r, 5).value), "day": day,
                                 "tipo": _s(ws.cell(r, 7).value), "category": _s(ws.cell(r, 8).value),
                                 "cents": _cents(val), "row": r})

        # ---- Parcelas / Cartão de crédito
        ph = _find(ws, 3, "Nome", stop + 1) or stop + 3
        for r in range(ph + 1, ws.max_row + 1):
            name, val = _s(ws.cell(r, 3).value), ws.cell(r, 9).value
            if not name or val in (None, ""):
                continue
            f = ws.cell(r, 6).value
            blk["installments"].append({
                "name": name, "inst": _parse_installment(ws.cell(r, 4).value),
                "purchase": parse_date(f) if isinstance(f, (datetime, date)) else None,
                "day": int(float(f)) if isinstance(f, (int, float)) else None,
                "tipo": _s(ws.cell(r, 7).value), "category": _s(ws.cell(r, 8).value),
                "cents": _cents(val), "row": r})

        # ---- Gastos do mês (K..O)
        gh = _find(ws, 11, "Nome", 8, 12) or 9
        for r in range(gh + 1, ws.max_row + 1):
            name, val = _s(ws.cell(r, 11).value), ws.cell(r, 15).value
            if not name or val in (None, ""):
                continue
            blk["expenses"].append({"name": name, "date": parse_date(ws.cell(r, 12).value),
                                    "tipo": _s(ws.cell(r, 13).value), "category": _s(ws.cell(r, 14).value),
                                    "cents": _cents(val), "row": r})

        # ---- Entradas (Q..R) até "Total:"
        eh = _find(ws, 17, "Entradas", 6, 12) or 8
        for r in range(eh + 1, eh + 20):
            label = _s(ws.cell(r, 17).value)
            if normalize(label).startswith("total") or normalize(label) == "saidas":
                break
            val = ws.cell(r, 18).value
            if not label or val in (None, "", 0):
                continue
            if normalize(label).startswith("dinheiro atual") and _cents(val) is not None:
                openings[month] = _cents(val)
            if any(normalize(label).startswith(s) for s in SKIP_INCOME):
                skipped.append(f"{month} · Entradas · “{label}” ({val}) — saldo carregado da planilha, não é entrada")
                continue
            blk["income"].append({"name": label, "cents": _cents(val), "row": r})

        # ---- Investimentos
        ih = _find(ws, 17, "Investimentos", 20)
        if ih:
            for r in range(ih + 1, ih + 8):
                label, val = ws.cell(r, 17).value, ws.cell(r, 18).value
                if normalize(_s(label)).startswith("total"):
                    break
                if label in (None, "") or val in (None, ""):
                    continue
                blk["investments"].append({"name": _s(label) if not isinstance(label, datetime) else label.date().isoformat(),
                                           "cents": _cents(val)})

        # ---- Orçamento ("Valor esperado", coluna U)
        for r in range(4, 24):
            cat, exp = _s(ws.cell(r, 20).value), ws.cell(r, 21).value
            if cat and isinstance(exp, (int, float)) and exp > 0:
                budgets[cat] = to_cents(exp)

        for key, items in blk.items():
            for it in [x for x in items if x["cents"] is None]:
                skipped.append(f"{month} · “{it['name']}” — valor não é número, ignorado")
            blk[key] = [x for x in items if x["cents"] is not None]
        n = sum(len(v) for v in blk.values())
        if n == 0:
            continue
        if month in months and sum(len(v) for v in months[month].values()) >= n:
            continue
        months[month] = blk

    first = min(months) if months else None
    return {"months": dict(sorted(months.items())), "skipped": skipped, "budgets": budgets,
            "opening": (first, openings[first]) if first in openings else None}


def _income_category(name: str) -> str:
    n = normalize(name)
    for keys, cat in INCOME_GUESS:
        if any(k in n for k in keys):
            return cat
    return "Reembolso"


def import_planilha(c: sqlite3.Connection, data: bytes, dry_run: bool = True, replace: bool = False) -> dict:
    parsed = parse_workbook(data)
    months = parsed["months"]
    report = {"months": [], "skipped": list(parsed["skipped"]), "created_categories": [], "recurring": [],
              "installment_groups": 0, "projected": 0, "already_imported": False}
    already = c.execute("SELECT COUNT(*) FROM transactions WHERE source LIKE 'planilha%'").fetchone()[0]
    report["already_imported"] = already > 0

    for m, blk in months.items():
        report["months"].append({
            "month": m, "fixed": len(blk["fixed"]), "installments": len(blk["installments"]),
            "expenses": len(blk["expenses"]), "income": len(blk["income"]),
            "expense_cents": sum(x["cents"] for x in blk["fixed"] + blk["installments"] + blk["expenses"]),
            "income_cents": sum(x["cents"] for x in blk["income"] if x["cents"] > 0)})
        for inv in blk["investments"]:
            if "cdb" not in normalize(inv["name"]):
                report["skipped"].append(f"{m} · Investimentos · “{inv['name']}” ({inv['cents'] / 100:.2f}) — revise e lance manualmente se quiser")

    if dry_run:
        return report
    if already and not replace:
        raise ValueError("A planilha já foi importada. Marque 'substituir' para apagar a importação anterior e importar de novo.")
    if replace:
        gids = [r[0] for r in c.execute("SELECT DISTINCT group_id FROM transactions WHERE source LIKE 'planilha%' AND group_id IS NOT NULL")]
        c.execute("DELETE FROM transactions WHERE source LIKE 'planilha%'")
        c.execute("DELETE FROM recurring WHERE id IN (SELECT CAST(value AS INTEGER) FROM settings WHERE key LIKE 'planilha_recurring_%')")
        c.execute("DELETE FROM settings WHERE key LIKE 'planilha_recurring_%'")
        for g in gids:
            c.execute("DELETE FROM installment_groups WHERE id=? AND id NOT IN (SELECT group_id FROM transactions WHERE group_id IS NOT NULL)", (g,))
        c.execute("DELETE FROM investment_entries WHERE note='planilha'")

    accounts = {r["name"]: r["id"] for r in c.execute("SELECT id,name FROM accounts")}
    cats: dict[tuple[str, str], int] = {(normalize(r["name"]), r["kind"]): r["id"] for r in c.execute("SELECT id,name,kind FROM categories")}

    def cat_id(name: str, kind: str = "expense") -> int | None:
        if not name:
            return None
        key = (normalize(name), kind)
        if key not in cats:
            cats[key] = c.execute("INSERT INTO categories(name,kind) VALUES (?,?)", (name, kind)).lastrowid
            report["created_categories"].append(name)
        return cats[key]

    for cat, cents in parsed["budgets"].items():
        c.execute("UPDATE categories SET budget_cents=? WHERE id=?", (cents, cat_id(cat)))

    # ---- contas fixas -> modelos recorrentes (a partir do último mês que tem fixos)
    templates: dict[str, int] = {}
    last_with_fixed = max((m for m, b in months.items() if b["fixed"]), default=None)
    first_seen: dict[str, str] = {}
    for m, b in months.items():
        for f in b["fixed"]:
            first_seen.setdefault(normalize(f["name"]), m)
    if last_with_fixed:
        for f in months[last_with_fixed]["fixed"]:
            acc, method = _payment(f["tipo"], accounts)
            key = normalize(f["name"])
            rid = c.execute(
                "INSERT INTO recurring(description,kind,amount_cents,category_id,account_id,method,day,start_month) VALUES (?,?,?,?,?,?,?,?)",
                (f["name"], "expense", f["cents"], cat_id(f["category"]), acc, method, f["day"], first_seen[key])).lastrowid
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (f"planilha_recurring_{rid}", str(rid)))
            templates[key] = rid
            report["recurring"].append(f["name"])

    groups: dict[tuple[str, int], dict] = defaultdict(lambda: {"seen": {}})
    for m, b in months.items():
        linked: set[int] = set()
        for f in b["fixed"]:
            acc, method = _payment(f["tipo"], accounts)
            rid = templates.get(normalize(f["name"]))
            if rid in linked:
                rid = None
            linked.add(rid)
            insert_tx(c, {"date": date_in_month(m, f["day"]), "ref_month": m, "description": f["name"],
                          "amount_cents": f["cents"], "kind": "expense", "account_id": acc, "method": method,
                          "category_id": cat_id(f["category"]), "paid": 1 if f["paid"] else 0, "is_fixed": 1,
                          "recurring_id": rid, "source": "planilha"})

        for p in b["installments"]:
            acc, method = _payment(p["tipo"], accounts)
            if not p["inst"]:
                # sem "n/N" (ex.: "mãe"): é um gasto fixo do mês
                d = date_in_month(m, p["day"] or 1)
                insert_tx(c, {"date": d, "ref_month": m, "description": p["name"], "amount_cents": p["cents"],
                              "kind": "expense", "account_id": acc, "method": method, "category_id": cat_id(p["category"]),
                              "is_fixed": 1, "source": "planilha"})
                continue
            no, total = p["inst"]
            g = groups[(normalize(p["name"]), total)]
            g.update(name=p["name"], total=total, acc=acc, method=method, category=p["category"],
                     purchase=g.get("purchase") or p["purchase"], cents=p["cents"])
            if no in g["seen"] and g["seen"][no][0] != m:
                # mesmo "n/N" repetido num mês seguinte (esqueceu de atualizar): vira a próxima parcela
                no = max(g["seen"]) + 1
                if no > total:
                    continue
            g["seen"].setdefault(no, (m, p["cents"]))

        for e in b["expenses"]:
            acc, method = _payment(e["tipo"], accounts)
            d = e["date"] or f"{m}-01"
            if e["cents"] < 0:
                insert_tx(c, {"date": d, "ref_month": m, "description": e["name"], "amount_cents": -e["cents"],
                              "kind": "income", "account_id": acc, "method": method,
                              "category_id": cat_id("Reembolso", "income"), "source": "planilha"})
                continue
            insert_tx(c, {"date": d, "ref_month": m, "description": e["name"], "amount_cents": e["cents"],
                          "kind": "expense", "account_id": acc, "method": method, "category_id": cat_id(e["category"]),
                          "source": "planilha"})

        for i in b["income"]:
            d = f"{m}-01"
            n = normalize(i["name"])
            if "99pay" in n.replace(" ", ""):
                insert_tx(c, {"date": d, "ref_month": m, "description": i["name"], "amount_cents": abs(i["cents"]),
                              "kind": "transfer", "account_id": accounts.get("99Pay"), "to_account_id": accounts.get("C6 Conta"),
                              "source": "planilha"})
            elif i["cents"] < 0:
                insert_tx(c, {"date": d, "ref_month": m, "description": i["name"], "amount_cents": -i["cents"],
                              "kind": "expense", "account_id": accounts.get("C6 Conta"),
                              "category_id": cat_id("Despesas eventuais"), "source": "planilha"})
            else:
                insert_tx(c, {"date": d, "ref_month": m, "description": i["name"], "amount_cents": i["cents"],
                              "kind": "income", "account_id": accounts.get("C6 Conta"),
                              "category_id": cat_id(_income_category(i["name"]), "income"), "source": "planilha"})

        for inv in b["investments"]:
            if "cdb" in normalize(inv["name"]) and inv["cents"] > 0:
                iid = c.execute("SELECT id FROM investments WHERE name=?", ("CDB C6 (limite garantido)",)).fetchone()
                iid = iid[0] if iid else c.execute(
                    "INSERT INTO investments(name,type,institution) VALUES (?,?,?)",
                    ("CDB C6 (limite garantido)", "CDB", "C6 Bank")).lastrowid
                c.execute("INSERT INTO investment_entries(investment_id,date,kind,amount_cents,note) VALUES (?,?,?,?,?)",
                          (iid, f"{m}-01", "saldo", inv["cents"], "planilha"))

    last_inst_month = max((m for m, b in months.items() if b["installments"]), default="")
    # ---- grupos de parcelas: grava o que a planilha tem e projeta as parcelas que faltam
    for g in groups.values():
        seen = g["seen"]
        nos = sorted(seen)
        first_no = nos[0]
        first_month = add_months(seen[first_no][0], -(first_no - 1))
        gid = c.execute(
            "INSERT INTO installment_groups(description,total,amount_cents,purchase_date,first_month) VALUES (?,?,?,?,?)",
            (g["name"], g["total"], g["cents"], g["purchase"], first_month)).lastrowid
        report["installment_groups"] += 1
        common = {"description": g["name"], "kind": "expense", "account_id": g["acc"], "method": g["method"],
                  "category_id": cat_id(g["category"]), "group_id": gid, "installment_total": g["total"]}
        used_months = set()
        for no in nos:
            m, cents = seen[no]
            if m in used_months:
                continue
            used_months.add(m)
            insert_tx(c, {**common, "date": g["purchase"] or f"{m}-01", "ref_month": m, "amount_cents": cents,
                          "installment_no": no, "source": "planilha"})
        last_no = nos[-1]
        last_month = seen[last_no][0]
        if last_no < g["total"] and last_month < last_inst_month:
            report["skipped"].append(
                f"Parcelas · “{g['name']}” parou em {last_no}/{g['total']} em {last_month} — não projetei o resto (quitada?)")
            continue
        for no in range(last_no + 1, g["total"] + 1):
            m = add_months(last_month, no - last_no)
            insert_tx(c, {**common, "date": g["purchase"] or f"{m}-01", "ref_month": m, "amount_cents": g["cents"],
                          "installment_no": no, "source": "planilha-projecao"})
            report["projected"] += 1

    # ---- saldo inicial da conta (o "Dinheiro atual" do primeiro mês)
    if parsed["opening"]:
        c.execute("UPDATE accounts SET initial_cents=? WHERE id=?", (parsed["opening"][1], accounts.get("C6 Conta")))
        report["opening"] = {"month": parsed["opening"][0], "cents": parsed["opening"][1]}

    # ---- faturas dos meses passados: considera pagas com a C6 Conta (como na planilha)
    from ..services import invoices, pay_invoice
    from ..util import current_month
    cm = current_month()
    for card in c.execute("SELECT id FROM accounts WHERE type='credit_card'").fetchall():
        for inv in invoices(c, card[0]):
            if inv["month"] < cm and inv["month"] in months and inv["total_cents"] > inv["paid_cents"]:
                tid = pay_invoice(c, card[0], inv["month"], accounts.get("C6 Conta"), d=inv["due_date"])
                c.execute("UPDATE transactions SET source='planilha' WHERE id=?", (tid,))
                report["paid_invoices"] = report.get("paid_invoices", 0) + 1

    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('planilha_imported', datetime('now'))")
    return report
