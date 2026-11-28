import { useEffect, useState } from "react";
import { api, brl, monthName, pct } from "../lib.js";
import { BarChart, Donut, LineChart, Progress } from "../charts.jsx";
import { Empty, Money, MonthNav, useApp } from "../ui.jsx";

function Delta({ now, before, invert }) {
  if (!before) return null;
  const d = Math.round(((now - before) / before) * 100);
  if (!isFinite(d) || d === 0) return <small className="delta">= mês anterior</small>;
  const good = invert ? d < 0 : d > 0;
  return <small className={`delta ${good ? "good" : "bad"}`}>{d > 0 ? "▲" : "▼"} {Math.abs(d)}% vs mês anterior</small>;
}

export default function Dashboard() {
  const { month, setMonth, version, meta, openTx } = useApp();
  const [s, setS] = useState(null);
  useEffect(() => { api(`/summary?month=${month}`).then(setS); }, [month, version]);
  if (!s) return <div className="page"><div className="spinner" /></div>;

  const t = s.totals;
  const hasData = s.history.some((h) => h.expense_cents || h.income_cents);
  const cats = s.categories.filter((c) => c.total_cents > 0 || c.budget_cents);
  const donut = cats.filter((c) => c.total_cents > 0).map((c) => ({ name: c.name, color: c.color, value: c.total_cents }));
  const accounts = s.accounts.filter((a) => !a.archived);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Painel</h1>
          <p className="sub">Como está {monthName(month)}</p>
        </div>
        <MonthNav month={month} setMonth={setMonth} />
      </header>

      {!hasData && (
        <div className="card callout">
          <Empty icon="📥" title="Comece trazendo seus dados">
            Importe a sua planilha do Google Sheets (.xlsx) em <a href="#/importar">Importar</a>, ou aperte <kbd>N</kbd> para lançar algo.
          </Empty>
        </div>
      )}

      <section className="kpis">
        <div className="kpi">
          <span>Entradas</span>
          <Money cents={t.income_cents} className="big pos" />
          <Delta now={t.income_cents} before={s.previous.income_cents} />
          {t.pending_income_cents > 0 && <small className="muted">{brl(t.pending_income_cents)} ainda a receber</small>}
        </div>
        <div className="kpi">
          <span>Gastos</span>
          <Money cents={t.expense_cents} className="big" />
          <Delta now={t.expense_cents} before={s.previous.expense_cents} invert />
          {t.pending_expense_cents > 0 && <small className="muted">{brl(t.pending_expense_cents)} previstos ainda não pagos</small>}
        </div>
        <div className="kpi">
          <span>Saldo do mês</span>
          <Money cents={t.balance_cents} sign="auto" className="big" />
          <small className="muted">entradas − gastos</small>
        </div>
        {s.forecast ? (
          <div className={`kpi accent ${s.forecast.end_of_month_cents < 0 ? "warn" : ""}`}>
            <span>Previsão p/ fim do mês ✨</span>
            <Money cents={s.forecast.end_of_month_cents} sign="auto" className="big" />
            <small title="Saldo das contas + entradas previstas − fixos pendentes − faturas em aberto − gasto médio diário × dias restantes">
              hoje {brl(s.forecast.liquid_now_cents)} · faturas {brl(-s.forecast.open_invoices_cents)} · ritmo {brl(-s.forecast.projected_variable_cents)}
            </small>
          </div>
        ) : (
          <div className="kpi">
            <span>Composição</span>
            <small>Fixos <b>{brl(t.fixed_cents)}</b></small>
            <small>Parcelas <b>{brl(t.installments_cents)}</b></small>
            <small>Variáveis <b>{brl(t.variable_cents)}</b></small>
          </div>
        )}
      </section>

      {s.alerts.length > 0 && (
        <section className="alerts">
          {s.alerts.slice(0, 6).map((a, i) => (
            <a key={i} className={`alert ${a.level}`} href={a.action === "uncategorized" ? `#/lancamentos?category=none` : undefined}>
              <span className="alert-icon">{a.icon}</span>
              <div><b>{a.title}</b><p>{a.text}</p></div>
            </a>
          ))}
        </section>
      )}

      <section className="grid-2">
        <div className="card">
          <div className="card-head"><h2>Para onde foi o dinheiro</h2><a href="#/lancamentos">ver lançamentos →</a></div>
          {donut.length ? (
            <div className="donut-wrap">
              <Donut data={donut} center={{ label: "gastos", value: brl(t.expense_cents) }} />
              <ul className="cat-list">
                {cats.slice(0, 9).map((c) => (
                  <li key={c.name}>
                    <a href={`#/lancamentos?category=${c.id ?? "none"}`}>
                      <span className="dot" style={{ background: c.color }} />
                      <span className="grow">{c.icon} {c.name}</span>
                      <b>{brl(c.total_cents)}</b>
                    </a>
                    {c.budget_cents ? (
                      <div className="budget-line">
                        <Progress value={c.total_cents} max={c.budget_cents} color={c.color} />
                        <small className={c.total_cents > c.budget_cents ? "neg" : "muted"}>{pct(c.total_cents, c.budget_cents)}% de {brl(c.budget_cents)}</small>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : <Empty title="Nenhum gasto neste mês" />}
        </div>

        <div className="card">
          <div className="card-head"><h2>Contas e cartões</h2><a href="#/config">gerenciar →</a></div>
          <ul className="acc-list">
            {accounts.map((a) => (
              <li key={a.id}>
                <span className="acc-badge" style={{ background: a.color }}>{a.name.slice(0, 2)}</span>
                <div className="grow">
                  <b>{a.name}</b>
                  <small className="muted">{a.type === "credit_card" ? "em aberto no cartão" : a.type === "savings" ? "guardado" : "saldo"}</small>
                </div>
                {a.type === "credit_card" ? (
                  <a href={`#/cartoes?id=${a.id}`}><Money cents={-a.balance_cents} sign="auto" /></a>
                ) : <Money cents={a.balance_cents} sign="auto" />}
              </li>
            ))}
          </ul>
          <div className="split-bar">
            <h3>Saídas por forma de pagamento</h3>
            {s.methods.map((m) => (
              <div key={m.label} className="hbar">
                <span>{m.label}</span>
                <Progress value={m.total_cents} max={s.methods[0]?.total_cents} />
                <b>{brl(m.total_cents)}</b>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-head"><h2>Últimos 12 meses</h2><small className="muted">clique num mês para abrir</small></div>
        <BarChart
          data={s.history.map((h) => ({ month: h.month, income: h.income_cents, expense: h.expense_cents }))}
          series={[{ key: "income", label: "Entradas", color: "var(--pos)" }, { key: "expense", label: "Gastos", color: "var(--accent)" }]}
          selected={month}
          onSelect={setMonth}
        />
      </section>

      <section className="grid-2">
        <div className="card">
          <div className="card-head"><h2>Ritmo do mês</h2><small className="muted">gastos variáveis acumulados por dia</small></div>
          <LineChart
            labels={s.daily.map((d) => d.day)}
            formatX={(d) => `dia ${d}`}
            series={[{ label: "Acumulado", color: "var(--accent)", fill: true, points: s.daily.map((d) => ({ y: d.cumulative_cents })) }]}
            dashedFrom={s.month === meta.current_month ? new Date().getDate() - 1 : null}
            height={180}
          />
          <div className="composition">
            <div><span className="dot" style={{ background: "#64748b" }} />Fixos <b>{brl(t.fixed_cents)}</b></div>
            <div><span className="dot" style={{ background: "#a78bfa" }} />Parcelas <b>{brl(t.installments_cents)}</b></div>
            <div><span className="dot" style={{ background: "var(--accent)" }} />Variáveis <b>{brl(t.variable_cents)}</b></div>
          </div>
        </div>
        <div className="card">
          <div className="card-head"><h2>Onde mais gastou</h2></div>
          {s.top_merchants.length ? (
            <ol className="top-list">
              {s.top_merchants.map((m) => (
                <li key={m.name}><span className="grow">{m.name}</span><small className="muted">{m.n}×</small><b>{brl(m.total_cents)}</b></li>
              ))}
            </ol>
          ) : <Empty title="Nada por aqui ainda" />}
          <button className="btn ghost full" onClick={() => openTx()}>＋ Lançar gasto</button>
        </div>
      </section>
    </div>
  );
}
