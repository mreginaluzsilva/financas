"""Testes rápidos: `cd backend && python -m pytest -q`"""
import os
import tempfile

os.environ["FINANCAS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from app import db, insights, services  # noqa: E402
from app.categorizer import Categorizer  # noqa: E402
from app.importers.planilha import _parse_installment  # noqa: E402
from app.importers.statements import build_preview, parse_ofx  # noqa: E402
from app.util import add_months, normalize, to_cents  # noqa: E402

db.init_db()


def acc(c, name):
    return c.execute("SELECT id FROM accounts WHERE name=?", (name,)).fetchone()[0]


def cat(c, name):
    return c.execute("SELECT id FROM categories WHERE name=?", (name,)).fetchone()[0]


def test_money_and_months():
    assert to_cents("1.234,56") == 123456
    assert to_cents("R$ 12,5") == 1250
    assert to_cents(-45.0) == -4500
    assert to_cents("1,234.56") == 123456
    assert add_months("2026-11", 3) == "2027-02"
    assert normalize("PIX ENVIADO - Toldo Café 123") == "toldo cafe"


def test_installment_from_sheet_date():
    from datetime import datetime
    assert _parse_installment("19/48") == (19, 48)
    assert _parse_installment(datetime(2026, 10, 6)) == (6, 10)   # Sheets transformou "6/10" em data
    assert _parse_installment(None) is None


def test_invoice_month():
    card = {"closing_day": 2, "due_day": 10}
    assert services.invoice_month(card, "2026-11-01") == "2026-11"
    assert services.invoice_month(card, "2026-11-02") == "2026-12"
    late = {"closing_day": 28, "due_day": 5}
    assert services.invoice_month(late, "2026-11-27") == "2026-12"
    assert services.invoice_month(late, "2026-11-28") == "2027-01"


def test_installments_and_invoice_payment():
    with db.tx() as c:
        card, conta = acc(c, "C6 Crédito"), acc(c, "C6 Conta")
        ids = services.create_transaction(c, {"description": "Hélice drone", "amount_cents": 60000, "kind": "expense",
                                              "account_id": card, "date": "2026-11-20", "installments": 3,
                                              "installment_value_is_total": True})
        assert len(ids) == 3
        months = [r[0] for r in c.execute("SELECT ref_month FROM transactions WHERE id IN (?,?,?) ORDER BY id", ids)]
        assert months == ["2026-12", "2027-01", "2027-02"]
        inv = {i["month"]: i for i in services.invoices(c, card)}
        assert inv["2026-12"]["total_cents"] == 20000
        services.pay_invoice(c, card, "2026-12", conta, d="2026-12-10")
        inv = {i["month"]: i for i in services.invoices(c, card)}
        assert inv["2026-12"]["status"] == "paga"
        # pagar fatura não conta como gasto do mês
        assert insights.month_totals(c, "2026-12")["expense_cents"] == 20000


def test_categorizer_learns():
    with db.tx() as c:
        conta = acc(c, "C6 Conta")
        for _ in range(3):
            services.create_transaction(c, {"description": "Toldo Café", "amount_cents": 1720, "kind": "expense",
                                            "account_id": conta, "date": "2026-10-05", "category_id": cat(c, "Lazer")})
        s = Categorizer(c).suggest("PIX ENVIADO toldo cafe", "expense")
        assert s["category_name"] == "Lazer"          # memória vence a palavra-chave "cafe"
        assert Categorizer(c).suggest("UBER *TRIP", "expense")["category_name"] == "Uber/transporte"
        t = Categorizer(c).suggest("Pix enviado 99PAY", "expense", conta)
        assert t.get("kind") == "transfer"


def test_ofx_and_preview_dedupe():
    ofx = b"""<OFX><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261120<TRNAMT>-23.90<FITID>x1<MEMO>Toldo Cafe
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261105<TRNAMT>1800,01<FITID>x2<MEMO>Pix recebido Bradesco
</BANKTRANLIST></OFX>"""
    rows = parse_ofx(ofx)
    assert [r["signed_cents"] for r in rows] == [-2390, 180001]
    with db.tx() as c:
        conta = acc(c, "C6 Conta")
        prev = build_preview(c, rows, conta, None)
        assert prev[0]["kind"] == "expense"
        assert prev[1]["kind"] == "transfer" and prev[1]["to_account_id"] == conta
