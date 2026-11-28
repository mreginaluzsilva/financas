"""Banco SQLite local: conexão, schema e dados iniciais."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("FINANCAS_DB", Path(__file__).resolve().parents[2] / "data" / "financas.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL CHECK (type IN ('checking','savings','credit_card','cash','investment')),
    initial_cents INTEGER NOT NULL DEFAULT 0,
    closing_day INTEGER,          -- cartão: dia de fechamento
    due_day INTEGER,              -- cartão: dia de vencimento
    limit_cents INTEGER,          -- cartão: limite
    color TEXT DEFAULT '#7c5cff',
    aliases TEXT DEFAULT '',      -- palavras que identificam transferências para esta conta
    archived INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('expense','income')),
    color TEXT DEFAULT '#888888',
    icon TEXT DEFAULT '•',
    budget_cents INTEGER,         -- orçamento mensal ("valor esperado" da planilha)
    description TEXT DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0,
    UNIQUE(name, kind)
);

CREATE TABLE IF NOT EXISTS recurring (
    id INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'expense' CHECK (kind IN ('expense','income')),
    amount_cents INTEGER NOT NULL,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    method TEXT,
    day INTEGER NOT NULL DEFAULT 1,
    start_month TEXT NOT NULL,
    end_month TEXT,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS installment_groups (
    id INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    total INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,     -- valor de cada parcela
    purchase_date TEXT,
    first_month TEXT NOT NULL          -- mês da parcela 1
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,                -- data da compra/movimento
    ref_month TEXT NOT NULL,           -- mês em que conta (fatura, no caso de cartão)
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,     -- sempre positivo, exceto em 'adjust'
    kind TEXT NOT NULL CHECK (kind IN ('expense','income','transfer','adjust')),
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    to_account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    method TEXT,                       -- pix, debito, credito, boleto, dinheiro, transferencia
    paid INTEGER NOT NULL DEFAULT 1,   -- 0 = previsto/pendente
    is_fixed INTEGER NOT NULL DEFAULT 0,
    recurring_id INTEGER REFERENCES recurring(id) ON DELETE SET NULL,
    group_id INTEGER REFERENCES installment_groups(id) ON DELETE CASCADE,
    installment_no INTEGER,
    installment_total INTEGER,
    notes TEXT DEFAULT '',
    source TEXT DEFAULT 'manual',
    import_hash TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_tx_month ON transactions(ref_month);
CREATE INDEX IF NOT EXISTS ix_tx_account ON transactions(account_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_tx_hash ON transactions(import_hash) WHERE import_hash IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_tx_recurring ON transactions(recurring_id, ref_month) WHERE recurring_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS card_payments (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    invoice_month TEXT NOT NULL,
    transaction_id INTEGER REFERENCES transactions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY,
    pattern TEXT NOT NULL,             -- trecho (já normalizado) da descrição
    category_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
    kind TEXT,                         -- opcional: força expense/income/transfer
    priority INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    target_cents INTEGER NOT NULL,
    target_date TEXT,
    account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,  -- se ligada a uma conta, o progresso é o saldo dela
    color TEXT DEFAULT '#22c55e',
    icon TEXT DEFAULT '🎯',
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS goal_entries (
    id INTEGER PRIMARY KEY,
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,     -- negativo = retirada
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS investments (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    type TEXT DEFAULT 'Renda fixa',
    institution TEXT DEFAULT '',
    rate_note TEXT DEFAULT '',
    color TEXT DEFAULT '#0ea5e9',
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS investment_entries (
    id INTEGER PRIMARY KEY,
    investment_id INTEGER NOT NULL REFERENCES investments(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('aporte','resgate','rendimento','saldo')),
    amount_cents INTEGER NOT NULL,
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

# (nome, cor, ícone, descrição) — vindas da aba "Categorias" e do "Panorama anual" da planilha
EXPENSE_CATEGORIES = [
    ("Mercado", "#22c55e", "🛒", "Alimentos, bebidas, limpeza comprados no mercado"),
    ("Restaurante/Lanchonete/Bar", "#f97316", "🍔", "Restaurantes, delivery, cafés, bares"),
    ("Necessidades", "#14b8a6", "🧴", "Farmácia, higiene pessoal, itens da casa"),
    ("Saúde", "#ef4444", "🩺", "Academia, consultas, terapia, suplementos"),
    ("Uber/transporte", "#eab308", "🚕", "Uber, ônibus, passagens"),
    ("Gasolina", "#a16207", "⛽", "Combustível"),
    ("Moto", "#78716c", "🏍️", "Manutenção da moto"),
    ("Financiamento", "#64748b", "🏦", "Financiamentos e empréstimos"),
    ("Contas", "#0ea5e9", "🧾", "Internet, água, luz, ajuda em casa"),
    ("Assinaturas", "#8b5cf6", "📺", "Streaming, iCloud, Google, celular"),
    ("Desenvolvimento", "#6366f1", "📚", "Faculdade, cursos, livros"),
    ("Lazer", "#ec4899", "🎉", "Festas, cinema, shows, rolês"),
    ("Roupa", "#d946ef", "👕", "Roupas e calçados"),
    ("Beleza", "#f472b6", "💅", "Cabelo, maquiagem, cosméticos"),
    ("Presentes", "#fb7185", "🎁", "Presentes para outras pessoas"),
    ("Eletrônicos", "#3b82f6", "💻", "Computador, celular, acessórios, consertos"),
    ("Pitica", "#f59e0b", "🐾", "Pet: ração, banho, veterinário"),
    ("Despesas eventuais", "#94a3b8", "❓", "Gastos não planejados ou não identificados"),
]

INCOME_CATEGORIES = [
    ("Salário/Bolsa", "#16a34a", "💰", "Salário, bolsa de estágio, bolsas"),
    ("Vendas", "#0d9488", "🏷️", "Vendas e trabalhos extras"),
    ("Reembolso", "#0284c7", "↩️", "Alguém te pagou de volta (racha, parcela, etc.)"),
    ("Rendimentos", "#7c3aed", "📈", "Rendimentos e resgates de investimentos"),
    ("Outras entradas", "#64748b", "➕", "Outras entradas"),
]

# (nome, tipo, fechamento, vencimento, cor, aliases)
ACCOUNTS = [
    ("C6 Conta", "checking", None, None, "#242424", "c6 bank,c6"),
    ("C6 Crédito", "credit_card", 2, 10, "#3f3f46", ""),
    ("Bradesco", "checking", None, None, "#cc092f", "bradesco"),
    ("99Pay", "savings", None, None, "#facc15", "99pay,99 pay,99 tecnologia,noventa e nove"),
    ("Nubank Crédito", "credit_card", 1, 8, "#820ad1", ""),
    ("Dinheiro", "cash", None, None, "#16a34a", ""),
]

# palavras-chave iniciais (antes de o app aprender com o seu histórico)
SEED_RULES = [
    ("uber", "Uber/transporte"), ("99app", "Uber/transporte"), ("onibus", "Uber/transporte"), ("passagem", "Uber/transporte"),
    ("ifood", "Restaurante/Lanchonete/Bar"), ("ifd", "Restaurante/Lanchonete/Bar"), ("cafe", "Restaurante/Lanchonete/Bar"),
    ("coffee", "Restaurante/Lanchonete/Bar"), ("restaurante", "Restaurante/Lanchonete/Bar"), ("lanchonete", "Restaurante/Lanchonete/Bar"),
    ("pizza", "Restaurante/Lanchonete/Bar"), ("burger", "Restaurante/Lanchonete/Bar"), ("hamburg", "Restaurante/Lanchonete/Bar"),
    ("mercado", "Mercado"), ("supermercado", "Mercado"), ("atacad", "Mercado"), ("hortifruti", "Mercado"),
    ("posto", "Gasolina"), ("combust", "Gasolina"), ("shell", "Gasolina"), ("ipiranga", "Gasolina"),
    ("farmacia", "Necessidades"), ("drogaria", "Necessidades"), ("panvel", "Necessidades"), ("raia", "Necessidades"),
    ("academia", "Saúde"), ("terapia", "Saúde"), ("clinica", "Saúde"),
    ("spotify", "Assinaturas"), ("netflix", "Assinaturas"), ("icloud", "Assinaturas"), ("apple com bill", "Assinaturas"),
    ("google", "Assinaturas"), ("prime", "Assinaturas"), ("vivo", "Assinaturas"), ("claro", "Assinaturas"), ("tim", "Assinaturas"),
    ("faculdade", "Desenvolvimento"), ("uniasselvi", "Desenvolvimento"), ("udemy", "Desenvolvimento"), ("livraria", "Desenvolvimento"),
    ("renner", "Roupa"), ("shein", "Roupa"), ("marisa", "Roupa"), ("riachuelo", "Roupa"), ("decathlon", "Roupa"),
    ("natura", "Beleza"), ("boticario", "Beleza"), ("barb", "Beleza"), ("salao", "Beleza"),
    ("racao", "Pitica"), ("petshop", "Pitica"), ("pet shop", "Pitica"), ("veterin", "Pitica"),
    ("motos", "Moto"), ("cinema", "Lazer"), ("ingresso", "Lazer"), ("sympla", "Lazer"),
    ("kabum", "Eletrônicos"), ("internet", "Contas"), ("energia", "Contas"), ("celesc", "Contas"), ("casan", "Contas"),
]


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0:
            seed(c)


def seed(c: sqlite3.Connection) -> None:
    for i, (name, typ, close, due, color, aliases) in enumerate(ACCOUNTS):
        c.execute(
            "INSERT INTO accounts(name,type,closing_day,due_day,color,aliases,sort,archived) VALUES (?,?,?,?,?,?,?,?)",
            (name, typ, close, due, color, aliases, i, 1 if name == "Nubank Crédito" else 0),
        )
    for name, color, icon, desc in EXPENSE_CATEGORIES:
        c.execute("INSERT INTO categories(name,kind,color,icon,description) VALUES (?,?,?,?,?)",
                  (name, "expense", color, icon, desc))
    for name, color, icon, desc in INCOME_CATEGORIES:
        c.execute("INSERT INTO categories(name,kind,color,icon,description) VALUES (?,?,?,?,?)",
                  (name, "income", color, icon, desc))
    cats = {r["name"]: r["id"] for r in c.execute("SELECT id,name FROM categories WHERE kind='expense'")}
    for pattern, cat in SEED_RULES:
        c.execute("INSERT INTO rules(pattern,category_id,priority) VALUES (?,?,-1)", (pattern, cats[cat]))
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('seeded','1')")


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def one(cur) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None
