"""Regras de negócio: lançamentos, parcelas, faturas, saldos e recorrentes."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import date

from .db import one, rows
from .util import add_months, current_month, date_in_month, month_of, normalize, today


class BadRequest(ValueError):
    pass


# ---------- cartão de crédito ----------

def invoice_month(card: dict, purchase_date: str) -> str:
    """Mês (de vencimento) da fatura onde cai uma compra.

    Compra até o dia anterior ao fechamento entra na fatura que fecha naquele mês;
    no dia do fechamento ou depois, vai pra próxima. A fatura é identificada pelo
    mês do vencimento (é o mês em que o dinheiro sai da conta).
    """
    closing = card.get("closing_day")
    due = card.get("due_day")
    if not closing or not due:
        return month_of(purchase_date)
    d = date.fromisoformat(purchase_date)
    close_month = month_of(d) if d.day < closing else add_months(month_of(d), 1)
    return close_month if due > closing else add_months(close_month, 1)


def get_account(c: sqlite3.Connection, account_id) -> dict | None:
    if account_id in (None, ""):
        return None
    return one(c.execute("SELECT * FROM accounts WHERE id=?", (account_id,)))


def ref_month_for(c: sqlite3.Connection, account_id, d: str) -> str:
    acc = get_account(c, account_id)
    if acc and acc["type"] == "credit_card":
        return invoice_month(acc, d)
    return month_of(d)


def make_hash(account_id, d: str, amount_cents: int, description: str, extra: str = "") -> str:
    key = f"{account_id}|{d}|{amount_cents}|{normalize(description)}|{extra}"
    return hashlib.sha1(key.encode()).hexdigest()


# ---------- lançamentos ----------

TX_FIELDS = ("date", "ref_month", "description", "amount_cents", "kind", "account_id", "to_account_id",
             "category_id", "method", "paid", "is_fixed", "recurring_id", "group_id", "installment_no",
             "installment_total", "notes", "source", "import_hash")


def insert_tx(c: sqlite3.Connection, data: dict) -> int:
    data = {k: data.get(k) for k in TX_FIELDS if k in data}
    data.setdefault("paid", 1)
    data.setdefault("source", "manual")
    data.setdefault("notes", "")
    cols = ",".join(data)
    cur = c.execute(f"INSERT INTO transactions({cols}) VALUES ({','.join('?' * len(data))})", tuple(data.values()))
    return cur.lastrowid


def validate_tx(data: dict) -> None:
    if not data.get("description"):
        raise BadRequest("Descrição obrigatória")
    if data.get("kind") not in ("expense", "income", "transfer", "adjust"):
        raise BadRequest("Tipo inválido")
    if not data.get("date"):
        raise BadRequest("Data obrigatória")
    if data["kind"] != "adjust" and int(data.get("amount_cents") or 0) <= 0:
        raise BadRequest("Valor precisa ser maior que zero")
    if data["kind"] == "transfer":
        if not data.get("account_id") or not data.get("to_account_id"):
            raise BadRequest("Transferência precisa de conta de origem e destino")
        if str(data["account_id"]) == str(data["to_account_id"]):
            raise BadRequest("Origem e destino iguais")


def create_transaction(c: sqlite3.Connection, data: dict) -> list[int]:
    """Cria um lançamento. Com installments > 1, cria uma parcela por mês."""
    validate_tx(data)
    n = int(data.pop("installments", 1) or 1)
    total_mode = data.pop("installment_value_is_total", False)
    if not data.get("ref_month"):
        data["ref_month"] = ref_month_for(c, data.get("account_id"), data["date"])
    if n <= 1:
        return [insert_tx(c, data)]

    amount = int(data["amount_cents"])
    if total_mode:   # usuário digitou o valor total, dividimos
        base = amount // n
        parts = [base] * n
        parts[0] += amount - base * n
    else:
        parts = [amount] * n
    gid = c.execute(
        "INSERT INTO installment_groups(description,total,amount_cents,purchase_date,first_month) VALUES (?,?,?,?,?)",
        (data["description"], n, parts[-1], data["date"], data["ref_month"]),
    ).lastrowid
    ids = []
    for i in range(n):
        d = dict(data)
        d.update(amount_cents=parts[i], ref_month=add_months(data["ref_month"], i), group_id=gid,
                 installment_no=i + 1, installment_total=n)
        ids.append(insert_tx(c, d))
    return ids


def update_transaction(c: sqlite3.Connection, tx_id: int, patch: dict, scope: str = "one") -> None:
    cur = one(c.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)))
    if not cur:
        raise BadRequest("Lançamento não encontrado")
    allowed = {k: v for k, v in patch.items() if k in TX_FIELDS and k not in ("group_id", "import_hash")}
    merged = {**cur, **allowed}
    validate_tx(merged)
    if ("date" in allowed or "account_id" in allowed) and "ref_month" not in allowed and not cur["group_id"]:
        allowed["ref_month"] = ref_month_for(c, merged["account_id"], merged["date"])
    if not allowed:
        return
    targets = [tx_id]
    if scope == "future" and cur["group_id"]:
        targets = [r["id"] for r in c.execute(
            "SELECT id FROM transactions WHERE group_id=? AND installment_no>=?", (cur["group_id"], cur["installment_no"]))]
        allowed.pop("date", None)
        allowed.pop("ref_month", None)
    sets = ",".join(f"{k}=?" for k in allowed)
    for t in targets:
        c.execute(f"UPDATE transactions SET {sets} WHERE id=?", (*allowed.values(), t))


def delete_transaction(c: sqlite3.Connection, tx_id: int, scope: str = "one") -> int:
    cur = one(c.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)))
    if not cur:
        return 0
    if scope == "future" and cur["group_id"]:
        n = c.execute("DELETE FROM transactions WHERE group_id=? AND installment_no>=?",
                      (cur["group_id"], cur["installment_no"])).rowcount
    elif scope == "group" and cur["group_id"]:
        n = c.execute("DELETE FROM transactions WHERE group_id=?", (cur["group_id"],)).rowcount
    else:
        n = c.execute("DELETE FROM transactions WHERE id=?", (tx_id,)).rowcount
    c.execute("DELETE FROM installment_groups WHERE id NOT IN (SELECT DISTINCT group_id FROM transactions WHERE group_id IS NOT NULL)")
    return n


TX_SELECT = """
SELECT t.*, a.name AS account_name, a.type AS account_type, ta.name AS to_account_name,
       cat.name AS category_name, cat.color AS category_color, cat.icon AS category_icon
FROM transactions t
LEFT JOIN accounts a ON a.id=t.account_id
LEFT JOIN accounts ta ON ta.id=t.to_account_id
LEFT JOIN categories cat ON cat.id=t.category_id
"""


def list_transactions(c: sqlite3.Connection, month=None, account_id=None, category_id=None, kind=None,
                      q=None, group_id=None, limit=2000) -> list[dict]:
    where, args = [], []
    if month:
        where.append("t.ref_month=?"); args.append(month)
    if account_id:
        where.append("(t.account_id=? OR t.to_account_id=?)"); args += [account_id, account_id]
    if category_id:
        if category_id == "none":
            where.append("t.category_id IS NULL AND t.kind IN ('expense','income')")
        else:
            where.append("t.category_id=?"); args.append(category_id)
    if kind:
        where.append("t.kind=?"); args.append(kind)
    if group_id:
        where.append("t.group_id=?"); args.append(group_id)
    if q:
        where.append("(t.description LIKE ? OR t.notes LIKE ?)"); args += [f"%{q}%", f"%{q}%"]
    sql = TX_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.date DESC, t.id DESC LIMIT ?"
    return rows(c.execute(sql, (*args, limit)))


# ---------- saldos ----------

def account_balances(c: sqlite3.Connection, until: str | None = None) -> list[dict]:
    """Saldo de cada conta. Cartão: valor em aberto (todas as compras - pagamentos)."""
    until = until or "9999-12-31"
    accs = rows(c.execute("SELECT * FROM accounts ORDER BY archived, sort, id"))
    out = []
    for a in accs:
        aid = a["id"]
        card = a["type"] == "credit_card"
        date_filter = "" if card else " AND date<=?"
        args = (aid,) if card else (aid, until)
        q = lambda sql: c.execute(sql + date_filter, args).fetchone()[0] or 0  # noqa: E731
        inc = q("SELECT SUM(amount_cents) FROM transactions WHERE paid=1 AND kind='income' AND account_id=?")
        exp = q("SELECT SUM(amount_cents) FROM transactions WHERE paid=1 AND kind='expense' AND account_id=?")
        out_t = q("SELECT SUM(amount_cents) FROM transactions WHERE paid=1 AND kind='transfer' AND account_id=?")
        in_t = q("SELECT SUM(amount_cents) FROM transactions WHERE paid=1 AND kind='transfer' AND to_account_id=?")
        adj = q("SELECT SUM(amount_cents) FROM transactions WHERE paid=1 AND kind='adjust' AND account_id=?")
        if card:
            # dívida do cartão (positivo = você deve)
            bal = exp - inc - in_t + out_t - adj + (a["initial_cents"] or 0)
        else:
            bal = (a["initial_cents"] or 0) + inc - exp - out_t + in_t + adj
        out.append({**a, "balance_cents": bal})
    return out


def adjust_balance(c: sqlite3.Connection, account_id: int, real_cents: int, d: str | None = None) -> int | None:
    """Cria um lançamento de ajuste para o saldo do app bater com o saldo real do banco."""
    d = d or today()
    bal = next(b for b in account_balances(c) if b["id"] == int(account_id))
    diff = real_cents - bal["balance_cents"]
    if bal["type"] == "credit_card":
        diff = -diff
    if diff == 0:
        return None
    return insert_tx(c, {"date": d, "ref_month": month_of(d), "description": "Ajuste de saldo", "amount_cents": diff,
                         "kind": "adjust", "account_id": account_id, "paid": 1})


# ---------- faturas ----------

def invoices(c: sqlite3.Connection, card_id: int) -> list[dict]:
    card = get_account(c, card_id)
    if not card or card["type"] != "credit_card":
        raise BadRequest("Conta não é cartão")
    totals = rows(c.execute(
        """SELECT ref_month AS month,
                  SUM(CASE WHEN kind='expense' THEN amount_cents WHEN kind='income' THEN -amount_cents ELSE 0 END) AS total_cents,
                  COUNT(*) AS items
           FROM transactions WHERE account_id=? AND kind IN ('expense','income') GROUP BY ref_month ORDER BY ref_month""",
        (card_id,)))
    paid = {r["invoice_month"]: r["paid_cents"] for r in c.execute(
        """SELECT cp.invoice_month, SUM(t.amount_cents) AS paid_cents FROM card_payments cp
           JOIN transactions t ON t.id=cp.transaction_id WHERE cp.card_id=? GROUP BY cp.invoice_month""", (card_id,))}
    cm = current_month()
    for t in totals:
        t["paid_cents"] = paid.get(t["month"], 0)
        t["due_date"] = date_in_month(t["month"], card["due_day"] or 1)
        t["status"] = ("paga" if t["paid_cents"] >= t["total_cents"] else
                       "futura" if t["month"] > cm else "aberta" if t["month"] == cm else "atrasada" if t["paid_cents"] == 0 else "parcial")
    return totals


def pay_invoice(c: sqlite3.Connection, card_id: int, month: str, from_account_id: int, amount_cents: int | None = None,
                d: str | None = None) -> int:
    inv = next((i for i in invoices(c, card_id) if i["month"] == month), None)
    if not inv:
        raise BadRequest("Fatura não encontrada")
    amount = amount_cents or (inv["total_cents"] - inv["paid_cents"])
    if amount <= 0:
        raise BadRequest("Fatura já paga")
    card = get_account(c, card_id)
    d = d or today()
    tid = insert_tx(c, {"date": d, "ref_month": month_of(d), "description": f"Pagamento fatura {card['name']} {month}",
                        "amount_cents": amount, "kind": "transfer", "account_id": from_account_id,
                        "to_account_id": card_id, "method": "pix", "paid": 1})
    c.execute("INSERT INTO card_payments(card_id,invoice_month,transaction_id) VALUES (?,?,?)", (card_id, month, tid))
    return tid


# ---------- recorrentes ----------

def generate_recurring(c: sqlite3.Connection, month: str) -> int:
    """Cria os lançamentos previstos das contas fixas para o mês (se ainda não existem)."""
    created = 0
    for r in rows(c.execute("SELECT * FROM recurring WHERE active=1")):
        if r["start_month"] > month or (r["end_month"] and r["end_month"] < month):
            continue
        d = date_in_month(month, r["day"])
        acc = get_account(c, r["account_id"])
        # no cartão, o mês de referência é o da fatura
        ref = invoice_month(acc, d) if acc and acc["type"] == "credit_card" else month
        exists = c.execute("SELECT 1 FROM transactions WHERE recurring_id=? AND ref_month=?", (r["id"], ref)).fetchone()
        if exists:
            continue
        insert_tx(c, {"date": d, "ref_month": ref, "description": r["description"], "amount_cents": r["amount_cents"],
                      "kind": r["kind"], "account_id": r["account_id"], "category_id": r["category_id"],
                      # no cartão a cobrança é automática; nas contas fica "previsto" até você marcar
                      "method": r["method"], "paid": 1 if acc and acc["type"] == "credit_card" else 0, "is_fixed": 1, "recurring_id": r["id"], "source": "recorrente"})
        created += 1
    return created


def ensure_recurring_window(c: sqlite3.Connection, month: str | None = None) -> None:
    """Garante que os fixos do mês atual e do próximo existam."""
    cm = current_month()
    for m in {cm, add_months(cm, 1), month or cm}:
        if m >= cm:  # não cria fixos no passado automaticamente
            generate_recurring(c, m)


# ---------- parcelas ----------

def installment_overview(c: sqlite3.Connection) -> dict:
    cm = current_month()
    groups = rows(c.execute(
        """SELECT g.*, MAX(t.installment_no) AS last_no, MIN(t.ref_month) AS start_month, MAX(t.ref_month) AS end_month,
                  SUM(CASE WHEN t.ref_month>=? THEN t.amount_cents ELSE 0 END) AS remaining_cents,
                  SUM(CASE WHEN t.ref_month>=? THEN 1 ELSE 0 END) AS remaining_count,
                  MAX(a.name) AS account_name, MAX(cat.name) AS category_name, MAX(cat.color) AS category_color
           FROM installment_groups g JOIN transactions t ON t.group_id=g.id
           LEFT JOIN accounts a ON a.id=t.account_id LEFT JOIN categories cat ON cat.id=t.category_id
           GROUP BY g.id ORDER BY end_month DESC""", (cm, cm)))
    for g in groups:
        cur = c.execute("SELECT installment_no FROM transactions WHERE group_id=? AND ref_month=?", (g["id"], cm)).fetchone()
        g["current_no"] = cur[0] if cur else None
    future = rows(c.execute(
        """SELECT ref_month AS month, SUM(amount_cents) AS total_cents FROM transactions
           WHERE group_id IS NOT NULL AND ref_month>=? GROUP BY ref_month ORDER BY ref_month LIMIT 36""", (cm,)))
    return {"groups": groups, "future": future}
