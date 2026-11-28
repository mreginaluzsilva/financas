"""API HTTP + servidor dos arquivos do frontend."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import db, insights, services
from .categorizer import Categorizer
from .db import one, rows
from .importers import planilha, statements
from .services import BadRequest
from .util import current_month, normalize, to_cents, today

STATIC_DIR = Path(os.environ.get("FINANCAS_STATIC", Path(__file__).resolve().parents[2] / "frontend" / "dist"))


# ---------------- helpers ----------------

def ok(data=None, status=200):
    return JSONResponse(data if data is not None else {"ok": True}, status_code=status)


async def body(request: Request) -> dict:
    try:
        return await request.json()
    except Exception:
        return {}


def cents_field(d: dict, *names):
    """O frontend manda valores em reais ('12,50' ou 12.5); aqui viram centavos."""
    for n in names:
        if n in d and not n.endswith("_cents"):
            v = d.pop(n)
            d[f"{n}_cents"] = None if v in (None, "") else to_cents(v)
    return d


def handler(fn):
    async def wrapped(request: Request):
        try:
            return await fn(request)
        except BadRequest as e:
            return ok({"error": str(e)}, 400)
        except ValueError as e:
            return ok({"error": str(e)}, 400)
        except sqlite3.IntegrityError as e:
            return ok({"error": f"Conflito no banco: {e}"}, 409)
    return wrapped


def crud_update(c, table: str, item_id, data: dict, allowed: tuple):
    fields = {k: v for k, v in data.items() if k in allowed}
    if not fields:
        return
    c.execute(f"UPDATE {table} SET {','.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), item_id))


def crud_insert(c, table: str, data: dict, allowed: tuple) -> int:
    fields = {k: v for k, v in data.items() if k in allowed}
    return c.execute(f"INSERT INTO {table}({','.join(fields)}) VALUES ({','.join('?' * len(fields))})",
                     tuple(fields.values())).lastrowid


# ---------------- meta ----------------

@handler
async def meta(request: Request):
    with db.tx() as c:
        return ok({
            "accounts": services.account_balances(c),
            "categories": rows(c.execute("SELECT * FROM categories ORDER BY kind, archived, name")),
            "today": today(), "current_month": current_month(),
            "planilha_imported": bool(c.execute("SELECT value FROM settings WHERE key='planilha_imported'").fetchone()),
        })


# ---------------- contas ----------------

ACCOUNT_FIELDS = ("name", "type", "initial_cents", "closing_day", "due_day", "limit_cents", "color", "aliases", "archived", "sort")


@handler
async def accounts_create(request: Request):
    d = cents_field(await body(request), "initial", "limit")
    with db.tx() as c:
        return ok({"id": crud_insert(c, "accounts", d, ACCOUNT_FIELDS)}, 201)


@handler
async def accounts_update(request: Request):
    d = cents_field(await body(request), "initial", "limit")
    with db.tx() as c:
        crud_update(c, "accounts", request.path_params["id"], d, ACCOUNT_FIELDS)
    return ok()


@handler
async def accounts_delete(request: Request):
    aid = request.path_params["id"]
    with db.tx() as c:
        n = c.execute("SELECT COUNT(*) FROM transactions WHERE account_id=? OR to_account_id=?", (aid, aid)).fetchone()[0]
        if n:
            c.execute("UPDATE accounts SET archived=1 WHERE id=?", (aid,))
            return ok({"archived": True, "message": f"A conta tem {n} lançamentos, então foi arquivada em vez de apagada."})
        c.execute("DELETE FROM accounts WHERE id=?", (aid,))
    return ok()


@handler
async def accounts_adjust(request: Request):
    d = await body(request)
    with db.tx() as c:
        tid = services.adjust_balance(c, int(request.path_params["id"]), to_cents(d.get("balance")), d.get("date"))
    return ok({"transaction_id": tid})


# ---------------- categorias e regras ----------------

CATEGORY_FIELDS = ("name", "kind", "color", "icon", "budget_cents", "description", "archived")


@handler
async def categories_create(request: Request):
    d = cents_field(await body(request), "budget")
    with db.tx() as c:
        return ok({"id": crud_insert(c, "categories", d, CATEGORY_FIELDS)}, 201)


@handler
async def categories_update(request: Request):
    d = cents_field(await body(request), "budget")
    with db.tx() as c:
        crud_update(c, "categories", request.path_params["id"], d, CATEGORY_FIELDS)
    return ok()


@handler
async def categories_delete(request: Request):
    cid = request.path_params["id"]
    d = await body(request)
    with db.tx() as c:
        target = d.get("move_to")
        c.execute("UPDATE transactions SET category_id=? WHERE category_id=?", (target, cid))
        c.execute("UPDATE recurring SET category_id=? WHERE category_id=?", (target, cid))
        c.execute("DELETE FROM categories WHERE id=?", (cid,))
    return ok()


@handler
async def rules_list(request: Request):
    with db.tx() as c:
        return ok(rows(c.execute("""SELECT r.*, cat.name AS category_name FROM rules r LEFT JOIN categories cat ON cat.id=r.category_id
                                    ORDER BY r.priority DESC, r.pattern""")))


@handler
async def rules_create(request: Request):
    d = await body(request)
    d["pattern"] = normalize(d.get("pattern", ""))
    if not d["pattern"]:
        raise BadRequest("Informe um trecho da descrição")
    d.setdefault("priority", 10)
    with db.tx() as c:
        rid = crud_insert(c, "rules", d, ("pattern", "category_id", "kind", "priority"))
        applied = 0
        if d.get("apply_existing") and d.get("category_id"):
            for t in rows(c.execute("SELECT id, description FROM transactions WHERE kind IN ('expense','income')")):
                if Categorizer._match(d["pattern"], normalize(t["description"])):
                    c.execute("UPDATE transactions SET category_id=? WHERE id=?", (d["category_id"], t["id"]))
                    applied += 1
    return ok({"id": rid, "applied": applied}, 201)


@handler
async def rules_delete(request: Request):
    with db.tx() as c:
        c.execute("DELETE FROM rules WHERE id=?", (request.path_params["id"],))
    return ok()


# ---------------- lançamentos ----------------

@handler
async def tx_list(request: Request):
    p = request.query_params
    with db.tx() as c:
        if p.get("month"):
            services.ensure_recurring_window(c, p["month"])
        return ok(services.list_transactions(c, month=p.get("month"), account_id=p.get("account"),
                                             category_id=p.get("category"), kind=p.get("kind"), q=p.get("q"),
                                             group_id=p.get("group"), limit=int(p.get("limit", 3000))))


@handler
async def tx_create(request: Request):
    d = cents_field(await body(request), "amount")
    for k in ("account_id", "to_account_id", "category_id"):
        if d.get(k) in ("", None):
            d[k] = None
    with db.tx() as c:
        ids = services.create_transaction(c, d)
    return ok({"ids": ids}, 201)


@handler
async def tx_update(request: Request):
    d = cents_field(await body(request), "amount")
    scope = d.pop("scope", "one")
    for k in ("account_id", "to_account_id", "category_id"):
        if k in d and d[k] == "":
            d[k] = None
    with db.tx() as c:
        services.update_transaction(c, int(request.path_params["id"]), d, scope)
    return ok()


@handler
async def tx_delete(request: Request):
    scope = request.query_params.get("scope", "one")
    with db.tx() as c:
        n = services.delete_transaction(c, int(request.path_params["id"]), scope)
    return ok({"deleted": n})


@handler
async def tx_bulk(request: Request):
    """Atualiza vários de uma vez (ex.: categoria, pago)."""
    d = await body(request)
    ids = [int(i) for i in d.get("ids", [])]
    patch = {k: v for k, v in d.get("patch", {}).items() if k in ("category_id", "paid", "account_id")}
    with db.tx() as c:
        for i in ids:
            if d.get("delete"):
                services.delete_transaction(c, i)
            elif patch:
                services.update_transaction(c, i, patch)
    return ok({"count": len(ids)})


@handler
async def suggest(request: Request):
    p = request.query_params
    desc = p.get("description", "")
    with db.tx() as c:
        sug = Categorizer(c).suggest(desc, p.get("kind", "expense"), p.get("account"))
        # autocompletar: descrições parecidas já usadas, com o último valor/conta
        similar = rows(c.execute(
            """SELECT description, MAX(date) AS last_date, category_id, account_id, method, amount_cents, kind
               FROM transactions WHERE description LIKE ? AND kind IN ('expense','income')
               GROUP BY lower(description) ORDER BY COUNT(*) DESC, last_date DESC LIMIT 6""", (f"%{desc}%",))) if len(desc) >= 2 else []
    return ok({**sug, "similar": similar})


# ---------------- resumo e relatórios ----------------

@handler
async def summary(request: Request):
    month = request.query_params.get("month") or current_month()
    with db.tx() as c:
        services.ensure_recurring_window(c, month)
        return ok(insights.summary(c, month))


@handler
async def yearly(request: Request):
    year = request.query_params.get("year") or current_month()[:4]
    with db.tx() as c:
        return ok(insights.yearly(c, year))


@handler
async def subscriptions(request: Request):
    with db.tx() as c:
        return ok(insights.detect_subscriptions(c))


# ---------------- cartões ----------------

@handler
async def card_invoices(request: Request):
    with db.tx() as c:
        return ok(services.invoices(c, int(request.path_params["id"])))


@handler
async def card_pay(request: Request):
    d = await body(request)
    with db.tx() as c:
        tid = services.pay_invoice(c, int(request.path_params["id"]), d["month"], int(d["from_account_id"]),
                                   to_cents(d["amount"]) if d.get("amount") else None, d.get("date"))
    return ok({"transaction_id": tid})


@handler
async def card_unpay(request: Request):
    d = await body(request)
    with db.tx() as c:
        for (tid,) in c.execute("SELECT transaction_id FROM card_payments WHERE card_id=? AND invoice_month=?",
                                (request.path_params["id"], d["month"])).fetchall():
            c.execute("DELETE FROM transactions WHERE id=?", (tid,))
        c.execute("DELETE FROM card_payments WHERE card_id=? AND invoice_month=?", (request.path_params["id"], d["month"]))
    return ok()


@handler
async def installments(request: Request):
    with db.tx() as c:
        return ok(services.installment_overview(c))


# ---------------- recorrentes ----------------

RECURRING_FIELDS = ("description", "kind", "amount_cents", "category_id", "account_id", "method", "day", "start_month", "end_month", "active")


@handler
async def recurring_list(request: Request):
    with db.tx() as c:
        return ok(rows(c.execute(
            """SELECT r.*, a.name AS account_name, cat.name AS category_name, cat.icon AS category_icon, cat.color AS category_color
               FROM recurring r LEFT JOIN accounts a ON a.id=r.account_id LEFT JOIN categories cat ON cat.id=r.category_id
               ORDER BY r.active DESC, r.kind DESC, r.day""")))


@handler
async def recurring_create(request: Request):
    d = cents_field(await body(request), "amount")
    d.setdefault("start_month", current_month())
    for k in ("account_id", "category_id", "end_month"):
        if d.get(k) == "":
            d[k] = None
    if not d.get("description") or not d.get("amount_cents"):
        raise BadRequest("Descrição e valor são obrigatórios")
    with db.tx() as c:
        rid = crud_insert(c, "recurring", d, RECURRING_FIELDS)
        services.ensure_recurring_window(c)
    return ok({"id": rid}, 201)


@handler
async def recurring_update(request: Request):
    d = cents_field(await body(request), "amount")
    rid = request.path_params["id"]
    for k in ("account_id", "category_id", "end_month"):
        if d.get(k) == "":
            d[k] = None
    with db.tx() as c:
        crud_update(c, "recurring", rid, d, RECURRING_FIELDS)
        # atualiza também os previstos ainda não pagos deste mês em diante
        fields = {k: d[k] for k in ("description", "amount_cents", "category_id", "account_id", "method") if k in d}
        if fields:
            c.execute(f"UPDATE transactions SET {','.join(f'{k}=?' for k in fields)} WHERE recurring_id=? AND paid=0 AND ref_month>=?",
                      (*fields.values(), rid, current_month()))
        if d.get("active") in (0, False):
            c.execute("DELETE FROM transactions WHERE recurring_id=? AND paid=0 AND ref_month>?", (rid, current_month()))
        services.ensure_recurring_window(c)
    return ok()


@handler
async def recurring_delete(request: Request):
    rid = request.path_params["id"]
    with db.tx() as c:
        c.execute("DELETE FROM transactions WHERE recurring_id=? AND paid=0 AND ref_month>=?", (rid, current_month()))
        c.execute("DELETE FROM recurring WHERE id=?", (rid,))
    return ok()


@handler
async def recurring_generate(request: Request):
    month = request.query_params.get("month") or current_month()
    with db.tx() as c:
        return ok({"created": services.generate_recurring(c, month)})


# ---------------- metas ----------------

GOAL_FIELDS = ("name", "target_cents", "target_date", "account_id", "color", "icon", "archived")


@handler
async def goals_list(request: Request):
    with db.tx() as c:
        bal = {b["id"]: b["balance_cents"] for b in services.account_balances(c)}
        goals = rows(c.execute("SELECT * FROM goals ORDER BY archived, target_date IS NULL, target_date"))
        for g in goals:
            g["entries"] = rows(c.execute("SELECT * FROM goal_entries WHERE goal_id=? ORDER BY date DESC", (g["id"],)))
            g["saved_cents"] = bal.get(g["account_id"], 0) if g["account_id"] else sum(e["amount_cents"] for e in g["entries"])
            # quanto guardar por mês para chegar na data
            if g["target_date"]:
                from .util import month_diff
                months_left = max(1, month_diff(current_month(), g["target_date"][:7]))
                g["months_left"] = months_left
                g["monthly_needed_cents"] = max(0, (g["target_cents"] - g["saved_cents"]) // months_left)
        return ok(goals)


@handler
async def goals_create(request: Request):
    d = cents_field(await body(request), "target")
    if d.get("account_id") == "":
        d["account_id"] = None
    with db.tx() as c:
        return ok({"id": crud_insert(c, "goals", d, GOAL_FIELDS)}, 201)


@handler
async def goals_update(request: Request):
    d = cents_field(await body(request), "target")
    if d.get("account_id") == "":
        d["account_id"] = None
    with db.tx() as c:
        crud_update(c, "goals", request.path_params["id"], d, GOAL_FIELDS)
    return ok()


@handler
async def goals_delete(request: Request):
    with db.tx() as c:
        c.execute("DELETE FROM goals WHERE id=?", (request.path_params["id"],))
    return ok()


@handler
async def goal_entry_create(request: Request):
    d = await body(request)
    with db.tx() as c:
        c.execute("INSERT INTO goal_entries(goal_id,date,amount_cents,note) VALUES (?,?,?,?)",
                  (request.path_params["id"], d.get("date") or today(), to_cents(d.get("amount")), d.get("note", "")))
    return ok(status=201)


@handler
async def goal_entry_delete(request: Request):
    with db.tx() as c:
        c.execute("DELETE FROM goal_entries WHERE id=?", (request.path_params["entry_id"],))
    return ok()


# ---------------- investimentos ----------------

INVEST_FIELDS = ("name", "type", "institution", "rate_note", "color", "archived")


def investment_value(entries: list[dict]) -> int:
    """Último 'saldo' informado + aportes/rendimentos - resgates depois dele."""
    value = 0
    for e in sorted(entries, key=lambda e: (e["date"], e["id"])):
        if e["kind"] == "saldo":
            value = e["amount_cents"]
        elif e["kind"] in ("aporte", "rendimento"):
            value += e["amount_cents"]
        elif e["kind"] == "resgate":
            value -= e["amount_cents"]
    return value


@handler
async def investments_list(request: Request):
    from .util import add_months, month_of
    with db.tx() as c:
        items = rows(c.execute("SELECT * FROM investments ORDER BY archived, name"))
        all_months = set()
        for it in items:
            it["entries"] = rows(c.execute("SELECT * FROM investment_entries WHERE investment_id=? ORDER BY date DESC, id DESC", (it["id"],)))
            it["value_cents"] = investment_value(it["entries"])
            it["invested_cents"] = sum(e["amount_cents"] for e in it["entries"] if e["kind"] == "aporte") - \
                sum(e["amount_cents"] for e in it["entries"] if e["kind"] == "resgate")
            all_months |= {month_of(e["date"]) for e in it["entries"]}
        series = []
        if all_months:
            m, end = min(all_months), max(max(all_months), current_month())
            while m <= end:
                last_day = f"{m}-31"
                total = sum(investment_value([e for e in it["entries"] if e["date"] <= last_day]) for it in items if not it["archived"])
                series.append({"month": m, "value_cents": total})
                m = add_months(m, 1)
        return ok({"items": items, "series": series,
                   "total_cents": sum(i["value_cents"] for i in items if not i["archived"])})


@handler
async def investments_create(request: Request):
    d = await body(request)
    with db.tx() as c:
        return ok({"id": crud_insert(c, "investments", d, INVEST_FIELDS)}, 201)


@handler
async def investments_update(request: Request):
    d = await body(request)
    with db.tx() as c:
        crud_update(c, "investments", request.path_params["id"], d, INVEST_FIELDS)
    return ok()


@handler
async def investments_delete(request: Request):
    with db.tx() as c:
        c.execute("DELETE FROM investments WHERE id=?", (request.path_params["id"],))
    return ok()


@handler
async def investment_entry_create(request: Request):
    d = await body(request)
    if d.get("kind") not in ("aporte", "resgate", "rendimento", "saldo"):
        raise BadRequest("Tipo inválido")
    with db.tx() as c:
        c.execute("INSERT INTO investment_entries(investment_id,date,kind,amount_cents,note) VALUES (?,?,?,?,?)",
                  (request.path_params["id"], d.get("date") or today(), d["kind"], abs(to_cents(d.get("amount"))), d.get("note", "")))
        # aporte/resgate também mexe na conta de origem, se informada
        if d.get("account_id") and d["kind"] in ("aporte", "resgate"):
            inv = one(c.execute("SELECT name FROM investments WHERE id=?", (request.path_params["id"],)))
            amount = abs(to_cents(d.get("amount")))
            dt = d.get("date") or today()
            signed = -amount if d["kind"] == "aporte" else amount
            label = "Aporte" if d["kind"] == "aporte" else "Resgate"
            services.insert_tx(c, {"date": dt, "ref_month": dt[:7], "description": f"{label} {inv['name']}",
                                   "amount_cents": signed, "kind": "adjust", "account_id": int(d["account_id"]),
                                   "notes": "investimento"})
    return ok(status=201)


@handler
async def investment_entry_delete(request: Request):
    with db.tx() as c:
        c.execute("DELETE FROM investment_entries WHERE id=?", (request.path_params["entry_id"],))
    return ok()


# ---------------- importação ----------------

async def _upload(request: Request) -> tuple[bytes, str, dict]:
    form = await request.form()
    f = form.get("file")
    if not f:
        raise BadRequest("Envie um arquivo")
    data = await f.read()
    return data, f.filename or "", {k: v for k, v in form.items() if k != "file"}


@handler
async def import_planilha(request: Request):
    data, _, form = await _upload(request)
    dry = form.get("dry_run", "1") in ("1", "true")
    replace = form.get("replace", "0") in ("1", "true")
    with db.tx() as c:
        report = planilha.import_planilha(c, data, dry_run=dry, replace=replace)
        if not dry:
            services.ensure_recurring_window(c)
    return ok(report)


@handler
async def import_statement_preview(request: Request):
    data, filename, form = await _upload(request)
    account_id = int(form.get("account_id") or 0)
    invoice = form.get("invoice_month") or None
    flip = form.get("card_positive_is_expense")
    flip = None if flip in (None, "", "auto") else flip in ("1", "true")
    with db.tx() as c:
        if filename.lower().endswith((".ofx", ".qfx")) or b"<OFX>" in data[:5000].upper():
            parsed = statements.parse_ofx(data)
            info = {"format": "ofx"}
        else:
            table = statements.read_table(data, filename)
            header_row = int(form["header_row"]) if form.get("header_row") not in (None, "") else statements.find_header(table)
            headers = table[header_row] if table else []
            mapping = json.loads(form["mapping"]) if form.get("mapping") else None
            preset = form.get("preset")
            if not mapping and preset:
                mapping = statements.presets(c).get(preset)
            mapping = mapping or statements.guess_mapping(headers)
            parsed = statements.rows_from_table(table, mapping, header_row)
            if form.get("save_preset"):
                statements.save_preset(c, form["save_preset"], mapping)
            info = {"format": "table", "headers": headers, "header_row": header_row, "mapping": mapping,
                    "sample": table[header_row + 1: header_row + 6], "presets": list(statements.presets(c))}
        items = statements.build_preview(c, parsed, account_id, invoice, flip)
    return ok({**info, "items": items})


@handler
async def import_statement_commit(request: Request):
    d = await body(request)
    with db.tx() as c:
        return ok(statements.commit_rows(c, d.get("items", []), d.get("source", "extrato")))


# ---------------- backup ----------------

async def backup(request: Request):
    tmp = Path(tempfile.mkdtemp()) / f"financas-backup-{today()}.db"
    src = db.connect()
    dst = sqlite3.connect(tmp)
    src.backup(dst)
    dst.close()
    src.close()
    return FileResponse(tmp, filename=tmp.name, media_type="application/octet-stream")


async def export_csv(request: Request):
    with db.tx() as c:
        data = services.list_transactions(c, limit=1_000_000)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["data", "mes_referencia", "descricao", "tipo", "valor", "conta", "conta_destino", "categoria", "pago", "parcela", "obs"])
    for t in data:
        w.writerow([t["date"], t["ref_month"], t["description"], t["kind"], f"{t['amount_cents'] / 100:.2f}".replace(".", ","),
                    t["account_name"] or "", t["to_account_name"] or "", t["category_name"] or "", "sim" if t["paid"] else "não",
                    f"{t['installment_no']}/{t['installment_total']}" if t["installment_no"] else "", t["notes"] or ""])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="lancamentos-{today()}.csv"'})


@handler
async def restore(request: Request):
    data, _, _ = await _upload(request)
    if not data.startswith(b"SQLite format 3"):
        raise BadRequest("Arquivo não é um backup válido (.db)")
    tmp = Path(tempfile.mkdtemp()) / "restore.db"
    tmp.write_bytes(data)
    test = sqlite3.connect(tmp)
    test.execute("SELECT COUNT(*) FROM transactions").fetchone()
    test.close()
    safety = db.DB_PATH.with_suffix(f".antes-de-restaurar-{today()}.db")
    if db.DB_PATH.exists():
        shutil.copy(db.DB_PATH, safety)
    for suffix in ("-wal", "-shm"):
        Path(str(db.DB_PATH) + suffix).unlink(missing_ok=True)
    shutil.copy(tmp, db.DB_PATH)
    db.init_db()
    return ok({"ok": True, "safety_copy": safety.name})


# ---------------- app ----------------

async def spa(request: Request):
    index = STATIC_DIR / "index.html"
    if not index.exists():
        return Response("Frontend não compilado. Rode `docker compose up --build`.", status_code=503)
    return FileResponse(index)


async def not_found_api(request: Request):
    raise HTTPException(404)


routes = [
    Route("/api/meta", meta),
    Route("/api/accounts", accounts_create, methods=["POST"]),
    Route("/api/accounts/{id:int}", accounts_update, methods=["PUT"]),
    Route("/api/accounts/{id:int}", accounts_delete, methods=["DELETE"]),
    Route("/api/accounts/{id:int}/adjust", accounts_adjust, methods=["POST"]),
    Route("/api/categories", categories_create, methods=["POST"]),
    Route("/api/categories/{id:int}", categories_update, methods=["PUT"]),
    Route("/api/categories/{id:int}", categories_delete, methods=["DELETE"]),
    Route("/api/rules", rules_list, methods=["GET"]),
    Route("/api/rules", rules_create, methods=["POST"]),
    Route("/api/rules/{id:int}", rules_delete, methods=["DELETE"]),
    Route("/api/transactions", tx_list, methods=["GET"]),
    Route("/api/transactions", tx_create, methods=["POST"]),
    Route("/api/transactions/bulk", tx_bulk, methods=["POST"]),
    Route("/api/transactions/{id:int}", tx_update, methods=["PUT"]),
    Route("/api/transactions/{id:int}", tx_delete, methods=["DELETE"]),
    Route("/api/suggest", suggest),
    Route("/api/summary", summary),
    Route("/api/yearly", yearly),
    Route("/api/subscriptions", subscriptions),
    Route("/api/cards/{id:int}/invoices", card_invoices),
    Route("/api/cards/{id:int}/pay", card_pay, methods=["POST"]),
    Route("/api/cards/{id:int}/unpay", card_unpay, methods=["POST"]),
    Route("/api/installments", installments),
    Route("/api/recurring", recurring_list, methods=["GET"]),
    Route("/api/recurring", recurring_create, methods=["POST"]),
    Route("/api/recurring/generate", recurring_generate, methods=["POST"]),
    Route("/api/recurring/{id:int}", recurring_update, methods=["PUT"]),
    Route("/api/recurring/{id:int}", recurring_delete, methods=["DELETE"]),
    Route("/api/goals", goals_list, methods=["GET"]),
    Route("/api/goals", goals_create, methods=["POST"]),
    Route("/api/goals/{id:int}", goals_update, methods=["PUT"]),
    Route("/api/goals/{id:int}", goals_delete, methods=["DELETE"]),
    Route("/api/goals/{id:int}/entries", goal_entry_create, methods=["POST"]),
    Route("/api/goals/{id:int}/entries/{entry_id:int}", goal_entry_delete, methods=["DELETE"]),
    Route("/api/investments", investments_list, methods=["GET"]),
    Route("/api/investments", investments_create, methods=["POST"]),
    Route("/api/investments/{id:int}", investments_update, methods=["PUT"]),
    Route("/api/investments/{id:int}", investments_delete, methods=["DELETE"]),
    Route("/api/investments/{id:int}/entries", investment_entry_create, methods=["POST"]),
    Route("/api/investments/{id:int}/entries/{entry_id:int}", investment_entry_delete, methods=["DELETE"]),
    Route("/api/import/planilha", import_planilha, methods=["POST"]),
    Route("/api/import/statement/preview", import_statement_preview, methods=["POST"]),
    Route("/api/import/statement/commit", import_statement_commit, methods=["POST"]),
    Route("/api/backup", backup),
    Route("/api/restore", restore, methods=["POST"]),
    Route("/api/export.csv", export_csv),
    Route("/api/{rest:path}", not_found_api),
]
routes.append(Mount("/assets", StaticFiles(directory=STATIC_DIR / "assets", check_dir=False), name="assets"))
routes.append(Route("/{path:path}", spa))

@contextlib.asynccontextmanager
async def lifespan(app):
    db.init_db()
    yield


app = Starlette(routes=routes, lifespan=lifespan)
