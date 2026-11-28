"""Resumo do mês, panorama anual, alertas e previsão de saldo."""
from __future__ import annotations

import sqlite3
import statistics
from datetime import date

from .db import rows
from .services import account_balances, invoices
from .util import add_months, current_month, days_in_month, normalize


def brl(cents: int) -> str:
    v = f"{abs(cents) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if cents < 0 else "") + "R$ " + v


def month_totals(c: sqlite3.Connection, month: str) -> dict:
    r = c.execute(
        """SELECT SUM(CASE WHEN kind='income' THEN amount_cents ELSE 0 END),
                  SUM(CASE WHEN kind='expense' THEN amount_cents ELSE 0 END),
                  SUM(CASE WHEN kind='expense' AND is_fixed=1 THEN amount_cents ELSE 0 END),
                  SUM(CASE WHEN kind='expense' AND group_id IS NOT NULL THEN amount_cents ELSE 0 END),
                  SUM(CASE WHEN kind='expense' AND paid=0 THEN amount_cents ELSE 0 END),
                  SUM(CASE WHEN kind='income' AND paid=0 THEN amount_cents ELSE 0 END)
           FROM transactions WHERE ref_month=?""", (month,)).fetchone()
    inc, exp, fixed, inst, pend_exp, pend_inc = [x or 0 for x in r]
    return {"income_cents": inc, "expense_cents": exp, "balance_cents": inc - exp, "fixed_cents": fixed,
            "installments_cents": inst, "variable_cents": exp - fixed - inst,
            "pending_expense_cents": pend_exp, "pending_income_cents": pend_inc}


def by_category(c: sqlite3.Connection, month: str, kind: str = "expense") -> list[dict]:
    data = rows(c.execute(
        """SELECT cat.id, COALESCE(cat.name,'Sem categoria') AS name, COALESCE(cat.color,'#9ca3af') AS color,
                  COALESCE(cat.icon,'•') AS icon, cat.budget_cents, SUM(t.amount_cents) AS total_cents, COUNT(*) AS n,
                  SUM(CASE WHEN t.group_id IS NULL AND t.is_fixed=0 THEN t.amount_cents ELSE 0 END) AS variable_cents
           FROM transactions t LEFT JOIN categories cat ON cat.id=t.category_id
           WHERE t.ref_month=? AND t.kind=? GROUP BY cat.id ORDER BY total_cents DESC""", (month, kind)))
    if kind == "expense":
        # categorias com orçamento mas sem gasto também aparecem
        seen = {d["id"] for d in data}
        for cat in rows(c.execute("SELECT * FROM categories WHERE kind='expense' AND budget_cents>0 AND archived=0")):
            if cat["id"] not in seen:
                data.append({"id": cat["id"], "name": cat["name"], "color": cat["color"], "icon": cat["icon"],
                             "budget_cents": cat["budget_cents"], "total_cents": 0, "n": 0, "variable_cents": 0})
    return data


def by_method(c: sqlite3.Connection, month: str) -> list[dict]:
    """Equivalente ao bloco 'Saídas' da planilha (C6 Crédito, C6 Débito, Pix C6...)."""
    return rows(c.execute(
        """SELECT COALESCE(a.name,'?') || CASE WHEN t.method IS NOT NULL AND a.type!='credit_card' THEN ' · ' || t.method ELSE '' END AS label,
                  SUM(t.amount_cents) AS total_cents
           FROM transactions t LEFT JOIN accounts a ON a.id=t.account_id
           WHERE t.ref_month=? AND t.kind='expense' GROUP BY label ORDER BY total_cents DESC""", (month,)))


def daily_series(c: sqlite3.Connection, month: str) -> list[dict]:
    """Gasto variável acumulado por dia do mês (compras do cartão feitas antes do mês contam no dia 1)."""
    data: dict[int, int] = {}
    for d, cents in c.execute(
            """SELECT date, amount_cents FROM transactions
               WHERE kind='expense' AND ref_month=? AND group_id IS NULL AND is_fixed=0""", (month,)):
        day = int(d[8:10]) if d[:7] == month else (1 if d[:7] < month else days_in_month(month))
        data[day] = data.get(day, 0) + cents
    acc, out = 0, []
    for d in range(1, days_in_month(month) + 1):
        acc += data.get(d, 0)
        out.append({"day": d, "cents": data.get(d, 0), "cumulative_cents": acc})
    return out


def yearly(c: sqlite3.Connection, year: str) -> dict:
    months = [f"{year}-{m:02d}" for m in range(1, 13)]
    per = {m: month_totals(c, m) for m in months}
    cats = rows(c.execute(
        """SELECT t.ref_month AS month, COALESCE(cat.name,'Sem categoria') AS name, COALESCE(cat.color,'#9ca3af') AS color,
                  SUM(t.amount_cents) AS total_cents
           FROM transactions t LEFT JOIN categories cat ON cat.id=t.category_id
           WHERE t.kind='expense' AND t.ref_month LIKE ? GROUP BY 1,2 ORDER BY 2""", (f"{year}-%",)))
    matrix: dict[str, dict] = {}
    for r in cats:
        row = matrix.setdefault(r["name"], {"name": r["name"], "color": r["color"], "months": {}, "total_cents": 0})
        row["months"][r["month"]] = r["total_cents"]
        row["total_cents"] += r["total_cents"]
    return {"months": [{"month": m, **per[m]} for m in months],
            "categories": sorted(matrix.values(), key=lambda r: -r["total_cents"])}


def _liquid_accounts(balances):
    return [b for b in balances if b["type"] in ("checking", "savings", "cash") and not b["archived"]]


def forecast(c: sqlite3.Connection, month: str) -> dict | None:
    """Previsão de saldo no fim do mês (contas correntes + 99Pay + dinheiro)."""
    cm = current_month()
    if month != cm:
        return None
    balances = account_balances(c)
    liquid = sum(b["balance_cents"] for b in _liquid_accounts(balances))
    liquid_ids = tuple(b["id"] for b in _liquid_accounts(balances)) or (0,)
    ph = ",".join("?" * len(liquid_ids))
    pend_inc = c.execute(f"SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE ref_month=? AND paid=0 AND kind='income' AND account_id IN ({ph})",
                         (month, *liquid_ids)).fetchone()[0]
    pend_exp = c.execute(f"SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE ref_month=? AND paid=0 AND kind='expense' AND account_id IN ({ph})",
                         (month, *liquid_ids)).fetchone()[0]
    # faturas que vencem neste mês e ainda não foram pagas
    open_inv = 0
    for card in [b for b in balances if b["type"] == "credit_card" and not b["archived"]]:
        for inv in invoices(c, card["id"]):
            if inv["month"] == month:
                open_inv += max(0, inv["total_cents"] - inv["paid_cents"])
    # ritmo de gastos variáveis à vista (média dos últimos 3 meses, por dia)
    today = date.today()
    dim = days_in_month(month)
    remaining_days = dim - today.day
    hist = []
    for i in range(1, 4):
        m = add_months(month, -i)
        v = c.execute(f"""SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE ref_month=? AND kind='expense'
                          AND is_fixed=0 AND group_id IS NULL AND account_id IN ({ph})""", (m, *liquid_ids)).fetchone()[0]
        if v:
            hist.append(v / days_in_month(m))
    daily = statistics.mean(hist) if hist else 0
    projected_variable = int(daily * remaining_days)
    end = liquid + pend_inc - pend_exp - open_inv - projected_variable
    return {"liquid_now_cents": liquid, "pending_income_cents": pend_inc, "pending_expense_cents": pend_exp,
            "open_invoices_cents": open_inv, "projected_variable_cents": projected_variable,
            "end_of_month_cents": end, "remaining_days": remaining_days}


def alerts(c: sqlite3.Connection, month: str) -> list[dict]:
    out: list[dict] = []
    cm = current_month()
    totals = month_totals(c, month)
    cats = by_category(c, month)
    dim = days_in_month(month)
    elapsed = date.today().day if month == cm else dim
    frac = max(elapsed / dim, 0.05)

    def project(cat):
        """Parcelas e fixos já são conhecidos; só o gasto variável é extrapolado pelo ritmo."""
        if month != cm:
            return cat["total_cents"]
        var = cat.get("variable_cents") or 0
        return cat["total_cents"] - var + var / frac

    # 1) orçamento
    for cat in cats:
        b = cat.get("budget_cents") or 0
        if b <= 0:
            continue
        spent = cat["total_cents"]
        if spent > b:
            out.append({"level": "danger", "icon": "🚨", "title": f"{cat['name']}: orçamento estourado",
                        "text": f"Gastou {brl(spent)} de {brl(b)} ({spent * 100 // b}%)."})
        elif month == cm and project(cat) > b * 1.05 and spent > b * 0.3:
            out.append({"level": "warn", "icon": "⏳", "title": f"{cat['name']}: ritmo acima do orçamento",
                        "text": f"No ritmo atual você fecha o mês em ~{brl(int(project(cat)))} (orçamento {brl(b)})."})

    # 2) comparação com a média dos 3 meses anteriores
    prev = [add_months(month, -i) for i in range(1, 4)]
    hist = {}
    for r in c.execute(
            f"""SELECT category_id, ref_month, SUM(amount_cents) FROM transactions WHERE kind='expense'
                AND group_id IS NULL AND is_fixed=0 AND ref_month IN ({','.join('?' * 3)}) GROUP BY 1,2""", prev):
        hist.setdefault(r[0], []).append(r[2])
    for cat in cats:
        h = hist.get(cat["id"])
        if not h or len(h) < 2:
            continue
        # compara só o gasto variável (parcelas e fixos não são "gastar mais")
        avg = sum(h) / 3
        spent = cat.get("variable_cents") or 0
        projected = spent / frac if month == cm else spent
        if avg > 5000 and projected > avg * 1.4 and spent - avg > 3000:
            pct = int((projected / avg - 1) * 100)
            verb = "deve fechar" if month == cm else "fechou"
            out.append({"level": "warn", "icon": "📈", "title": f"{cat['name']} acima do normal",
                        "text": f"Você {verb} o mês ~{pct}% acima da média dos últimos 3 meses ({brl(int(avg))})."})
        elif month != cm and avg > 5000 and spent < avg * 0.6:
            out.append({"level": "good", "icon": "👏", "title": f"Economizou em {cat['name']}",
                        "text": f"{brl(spent)} contra média de {brl(int(avg))}."})

    # 3) gasto grande fora do padrão
    for r in rows(c.execute(
            """SELECT t.description, t.amount_cents, t.category_id, cat.name AS cat FROM transactions t
               LEFT JOIN categories cat ON cat.id=t.category_id
               WHERE t.ref_month=? AND t.kind='expense' AND t.group_id IS NULL AND t.is_fixed=0""", (month,))):
        vals = [x[0] for x in c.execute(
            "SELECT amount_cents FROM transactions WHERE category_id IS ? AND kind='expense' AND group_id IS NULL AND ref_month<?",
            (r["category_id"], month))]
        if len(vals) >= 8:
            mu, sd = statistics.mean(vals), statistics.pstdev(vals)
            if r["amount_cents"] > mu + 3 * sd and r["amount_cents"] > 8000:
                out.append({"level": "info", "icon": "🔎", "title": "Gasto fora do padrão",
                            "text": f"“{r['description']}” ({brl(r['amount_cents'])}) é bem maior que o normal em {r['cat'] or 'sem categoria'}."})

    # 4) sem categoria
    n = c.execute("SELECT COUNT(*) FROM transactions WHERE ref_month=? AND kind IN ('expense','income') AND category_id IS NULL",
                  (month,)).fetchone()[0]
    if n:
        out.append({"level": "info", "icon": "🏷️", "title": f"{n} lançamento(s) sem categoria",
                    "text": "Categorize para os relatórios e o aprendizado automático ficarem melhores.", "action": "uncategorized"})

    # 5) fixos pendentes vencidos
    if month == cm:
        late = rows(c.execute("""SELECT t.description, t.amount_cents, t.date FROM transactions t
                                 JOIN accounts a ON a.id=t.account_id
                                 WHERE t.ref_month=? AND t.paid=0 AND t.kind='expense' AND t.date<?
                                 AND a.type!='credit_card' ORDER BY t.date""",
                              (month, date.today().isoformat())))
        for r in late[:5]:
            out.append({"level": "warn", "icon": "📅", "title": f"{r['description']} ainda não marcado como pago",
                        "text": f"Previsto para {r['date'][8:10]}/{r['date'][5:7]} · {brl(r['amount_cents'])}."})

    # 6) saldo do mês
    if totals["income_cents"] and totals["balance_cents"] < 0:
        out.append({"level": "danger", "icon": "🔻", "title": "Mês no vermelho",
                    "text": f"Os gastos passam as entradas em {brl(-totals['balance_cents'])}."})
    order = {"danger": 0, "warn": 1, "info": 2, "good": 3}
    return sorted(out, key=lambda a: order[a["level"]])


def detect_subscriptions(c: sqlite3.Connection) -> list[dict]:
    """Encontra gastos que se repetem todo mês com valor parecido e ainda não são 'fixos'."""
    cm = current_month()
    since = add_months(cm, -6)
    groups: dict[str, list] = {}
    for r in rows(c.execute(
            """SELECT description, amount_cents, ref_month, category_id, account_id, method, date FROM transactions
               WHERE kind='expense' AND recurring_id IS NULL AND group_id IS NULL AND ref_month>=?""", (since,))):
        groups.setdefault(normalize(r["description"]), []).append(r)
    existing = {normalize(r[0]) for r in c.execute("SELECT description FROM recurring")}
    out = []
    for norm, items in groups.items():
        if not norm or norm in existing:
            continue
        months = {i["ref_month"] for i in items}
        if len(months) < 3 or len(items) > len(months) + 1:
            continue
        amounts = [i["amount_cents"] for i in items]
        mu = statistics.mean(amounts)
        if mu < 500 or statistics.pstdev(amounts) > mu * 0.15:
            continue
        last = max(items, key=lambda i: i["date"])
        out.append({"description": last["description"], "amount_cents": last["amount_cents"], "months": len(months),
                    "category_id": last["category_id"], "account_id": last["account_id"], "method": last["method"],
                    "day": int(last["date"][8:10])})
    return sorted(out, key=lambda x: -x["amount_cents"])


def top_merchants(c: sqlite3.Connection, month: str, limit: int = 6) -> list[dict]:
    agg: dict[str, dict] = {}
    for r in c.execute("SELECT description, amount_cents FROM transactions WHERE ref_month=? AND kind='expense' AND is_fixed=0 AND group_id IS NULL",
                       (month,)):
        key = normalize(r[0]) or r[0]
        a = agg.setdefault(key, {"name": r[0], "total_cents": 0, "n": 0})
        a["total_cents"] += r[1]
        a["n"] += 1
    return sorted(agg.values(), key=lambda x: -x["total_cents"])[:limit]


def summary(c: sqlite3.Connection, month: str) -> dict:
    prev = add_months(month, -1)
    return {
        "month": month,
        "totals": month_totals(c, month),
        "previous": month_totals(c, prev),
        "categories": by_category(c, month),
        "income_categories": by_category(c, month, "income"),
        "methods": by_method(c, month),
        "daily": daily_series(c, month),
        "accounts": account_balances(c),
        "forecast": forecast(c, month),
        "alerts": alerts(c, month),
        "top_merchants": top_merchants(c, month),
        "history": [{"month": add_months(month, -i), **month_totals(c, add_months(month, -i))} for i in range(11, -1, -1)],
    }
