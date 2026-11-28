import { useEffect, useState } from "react";
import { api, brl, brlShort, monthShort } from "../lib.js";
import { BarChart } from "../charts.jsx";
import { Money, useApp } from "../ui.jsx";

export default function Year() {
  const { meta, version, setMonth } = useApp();
  const [year, setYear] = useState(meta.current_month.slice(0, 4));
  const [d, setD] = useState(null);
  useEffect(() => { api(`/yearly?year=${year}`).then(setD); }, [year, version]);
  if (!d) return <div className="page"><div className="spinner" /></div>;
  const tot = d.months.reduce((a, m) => ({ inc: a.inc + m.income_cents, exp: a.exp + m.expense_cents }), { inc: 0, exp: 0 });
  const used = d.months.filter((m) => m.expense_cents || m.income_cents);
  const maxCell = Math.max(1, ...d.categories.flatMap((c) => Object.values(c.months)));
  const go = (m) => { setMonth(m); location.hash = "#/lancamentos"; };

  return (
    <div className="page">
      <header className="page-head">
        <div><h1>Panorama anual</h1><p className="sub">Igual à aba da planilha, mas calculado sozinho.</p></div>
        <div className="month-nav">
          <button className="icon-btn" onClick={() => setYear(String(+year - 1))}>‹</button>
          <span className="month-label"><span>{year}</span></span>
          <button className="icon-btn" onClick={() => setYear(String(+year + 1))}>›</button>
        </div>
      </header>

      <section className="kpis three">
        <div className="kpi"><span>Entradas no ano</span><Money cents={tot.inc} className="big pos" /></div>
        <div className="kpi"><span>Gastos no ano</span><Money cents={tot.exp} className="big" /></div>
        <div className="kpi"><span>Média de gasto/mês</span><Money cents={used.length ? tot.exp / used.length : 0} className="big" /><small className="muted">em {used.length} meses com dados</small></div>
      </section>

      <section className="card">
        <BarChart data={d.months.map((m) => ({ month: m.month, income: m.income_cents, expense: m.expense_cents }))}
                  series={[{ key: "income", label: "Entradas", color: "var(--pos)" }, { key: "expense", label: "Gastos", color: "var(--accent)" }]}
                  onSelect={go} />
      </section>

      <section className="card table-card">
        <div className="card-head"><h2>Mês a mês</h2></div>
        <div className="scroll-x">
          <table className="tx-table year">
            <thead><tr><th>Mês</th><th className="num">Gastos</th><th className="num">Entradas</th><th className="num">Diferença</th><th className="num">Fixos</th><th className="num">Parcelas</th><th className="num">Variáveis</th></tr></thead>
            <tbody>
              {d.months.map((m) => (
                <tr key={m.month} onClick={() => go(m.month)} className={m.expense_cents || m.income_cents ? "" : "inactive"}>
                  <td className="cap">{monthShort(m.month)}</td>
                  <td className="num">{brl(m.expense_cents)}</td>
                  <td className="num pos">{brl(m.income_cents)}</td>
                  <td className="num"><Money cents={m.balance_cents} sign="auto" /></td>
                  <td className="num muted">{brl(m.fixed_cents)}</td>
                  <td className="num muted">{brl(m.installments_cents)}</td>
                  <td className="num muted">{brl(m.variable_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card table-card">
        <div className="card-head"><h2>Gastos por categoria</h2><small className="muted">quanto mais forte a cor, maior o gasto</small></div>
        <div className="scroll-x">
          <table className="tx-table heat">
            <thead><tr><th>Categoria</th>{d.months.map((m) => <th key={m.month} className="num cap">{monthShort(m.month)}</th>)}<th className="num">Total</th></tr></thead>
            <tbody>
              {d.categories.map((c) => (
                <tr key={c.name}>
                  <td className="nowrap"><span className="dot" style={{ background: c.color }} />{c.name}</td>
                  {d.months.map((m) => {
                    const v = c.months[m.month] || 0;
                    return <td key={m.month} className="num" style={{ background: v ? `color-mix(in srgb, ${c.color} ${Math.round(8 + (v / maxCell) * 55)}%, transparent)` : undefined }}>{v ? brlShort(v) : ""}</td>;
                  })}
                  <td className="num"><b>{brl(c.total_cents)}</b></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
