import { useEffect, useState } from "react";
import { api, brl, centsToInput, METHODS, monthName, monthShort } from "../lib.js";
import { BarChart, Progress } from "../charts.jsx";
import { AccountSelect, CategorySelect, Empty, Modal, Money, useApp, useToast } from "../ui.jsx";

export default function Fixed() {
  const { version, bump, meta } = useApp();
  const toast = useToast();
  const [rec, setRec] = useState(null);
  const [subs, setSubs] = useState([]);
  const [inst, setInst] = useState(null);
  const [edit, setEdit] = useState(null);
  const [monthTx, setMonthTx] = useState([]);

  useEffect(() => {
    api("/recurring").then(setRec);
    api("/subscriptions").then(setSubs);
    api("/installments").then(setInst);
    api(`/transactions?month=${meta.current_month}`).then((l) => setMonthTx(l.filter((t) => t.recurring_id)));
  }, [version]);

  const statusOf = (r) => monthTx.find((t) => t.recurring_id === r.id);
  async function togglePaid(t) {
    await api(`/transactions/${t.id}`, { method: "PUT", body: { paid: t.paid ? 0 : 1 } });
    bump();
  }
  async function fromSub(s) {
    await api("/recurring", { method: "POST", body: { description: s.description, amount: centsToInput(s.amount_cents), category_id: s.category_id, account_id: s.account_id, method: s.method, day: s.day, kind: "expense" } });
    toast(`“${s.description}” virou conta fixa`);
    bump();
  }

  const active = (rec || []).filter((r) => r.active);
  const monthlyExp = active.filter((r) => r.kind === "expense").reduce((a, r) => a + r.amount_cents, 0);
  const monthlyInc = active.filter((r) => r.kind === "income").reduce((a, r) => a + r.amount_cents, 0);
  const activeGroups = (inst?.groups || []).filter((g) => g.remaining_count > 0);
  const doneGroups = (inst?.groups || []).filter((g) => g.remaining_count === 0);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Fixos e parcelas</h1>
          <p className="sub">Contas fixas viram lançamentos “previstos” todo mês; você só marca quando pagar.</p>
        </div>
        <button className="btn primary" onClick={() => setEdit({})}>＋ Conta fixa / entrada fixa</button>
      </header>

      <section className="kpis three">
        <div className="kpi"><span>Fixos por mês</span><Money cents={monthlyExp} className="big" /></div>
        <div className="kpi"><span>Entradas fixas</span><Money cents={monthlyInc} className="big pos" /></div>
        <div className="kpi"><span>Parcelas a pagar (total)</span><Money cents={activeGroups.reduce((a, g) => a + g.remaining_cents, 0)} className="big" /><small className="muted">{activeGroups.length} compras parceladas em andamento</small></div>
      </section>

      {subs.length > 0 && (
        <section className="card callout">
          <h3>✨ Isso parece uma conta fixa</h3>
          <p className="muted">Gastos que se repetiram em vários meses com valor parecido:</p>
          <div className="sugg-list">
            {subs.slice(0, 6).map((s) => (
              <div key={s.description} className="sugg">
                <div><b>{s.description}</b><small className="muted"> · {brl(s.amount_cents)} · em {s.months} meses</small></div>
                <button className="btn sm" onClick={() => fromSub(s)}>Tornar fixa</button>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="card table-card">
        <div className="card-head"><h2>Contas fixas</h2><small className="muted">status de {monthName(meta.current_month)}</small></div>
        {!rec ? <div className="spinner" /> : rec.length === 0 ? <Empty icon="↻" title="Nenhuma conta fixa ainda">Spotify, faculdade, aluguel, salário… cadastre aqui e elas aparecem sozinhas todo mês.</Empty> : (
          <table className="tx-table">
            <thead><tr><th>Dia</th><th>Descrição</th><th>Categoria</th><th>Conta</th><th className="num">Valor</th><th>Este mês</th></tr></thead>
            <tbody>
              {rec.map((r) => {
                const t = statusOf(r);
                return (
                  <tr key={r.id} className={r.active ? "" : "inactive"}>
                    <td className="muted" onClick={() => setEdit(r)}>{r.day}</td>
                    <td className="desc" onClick={() => setEdit(r)}><span>{r.description}</span>{r.kind === "income" && <span className="badge pos">entrada</span>}{!r.active && <span className="badge">pausada</span>}</td>
                    <td onClick={() => setEdit(r)}>{r.category_name ? <span className="chip" style={{ "--c": r.category_color }}>{r.category_icon} {r.category_name}</span> : "—"}</td>
                    <td className="muted" onClick={() => setEdit(r)}>{r.account_name}</td>
                    <td className="num"><Money cents={r.kind === "income" ? r.amount_cents : -r.amount_cents} sign="auto" /></td>
                    <td>
                      {t ? <label className={`check small paid-toggle ${t.paid ? "on" : ""}`}><input type="checkbox" checked={!!t.paid} onChange={() => togglePaid(t)} />{t.paid ? "pago" : "pendente"}</label>
                        : <small className="muted">{r.active ? "na próxima fatura" : "—"}</small>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <div className="card-head"><h2>Parcelas comprometidas nos próximos meses</h2></div>
        {inst?.future?.length ? (
          <BarChart data={inst.future.map((f) => ({ month: f.month, total: f.total_cents }))} series={[{ key: "total", label: "Parcelas", color: "#a78bfa" }]} height={180} />
        ) : <Empty title="Nenhuma parcela futura 🎉" />}
      </section>

      <section className="card">
        <div className="card-head"><h2>Compras parceladas</h2></div>
        <div className="inst-grid">
          {activeGroups.map((g) => (
            <div key={g.id} className="inst">
              <div className="inst-head"><b>{g.description}</b><span className="badge">{g.current_no ? `${g.current_no}/${g.total}` : `${g.total - g.remaining_count}/${g.total}`}</span></div>
              <Progress value={g.total - g.remaining_count} max={g.total} color={g.category_color || "var(--accent)"} />
              <small className="muted">{brl(g.amount_cents)}/mês · faltam {g.remaining_count} ({brl(g.remaining_cents)}) · termina em {monthShort(g.end_month)}</small>
            </div>
          ))}
          {!activeGroups.length && <Empty title="Sem parcelas em andamento" />}
        </div>
        {doneGroups.length > 0 && (
          <details className="done-list"><summary>{doneGroups.length} parceladas já quitadas</summary>
            <ul>{doneGroups.map((g) => <li key={g.id}>{g.description} · {g.total}x de {brl(g.amount_cents)}</li>)}</ul>
          </details>
        )}
      </section>

      {edit && <RecurringModal r={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); bump(); }} />}
    </div>
  );
}

function RecurringModal({ r, onClose, onSaved }) {
  const { meta } = useApp();
  const toast = useToast();
  const [f, setF] = useState({ kind: "expense", day: 10, method: "pix", active: 1, start_month: meta.current_month,
    account_id: meta.accounts.find((a) => a.type === "checking")?.id, ...r, amount: r.amount_cents != null ? centsToInput(r.amount_cents) : "" });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const acc = meta.accounts.find((a) => a.id === f.account_id);
  async function save(e) {
    e.preventDefault();
    const body = { description: f.description, kind: f.kind, amount: f.amount, category_id: f.category_id, account_id: f.account_id,
      method: acc?.type === "credit_card" ? "credito" : f.method, day: +f.day, start_month: f.start_month, end_month: f.end_month || null, active: f.active ? 1 : 0 };
    try {
      if (r.id) await api(`/recurring/${r.id}`, { method: "PUT", body });
      else await api("/recurring", { method: "POST", body });
      toast("Salvo");
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  async function remove() {
    if (!confirm("Apagar esta conta fixa? (os lançamentos já pagos continuam)")) return;
    await api(`/recurring/${r.id}`, { method: "DELETE" });
    onSaved();
  }
  return (
    <Modal title={r.id ? "Editar conta fixa" : "Nova conta fixa"} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="seg">
          {[["expense", "Gasto fixo"], ["income", "Entrada fixa"]].map(([k, l]) => <button type="button" key={k} className={f.kind === k ? `on ${k}` : ""} onClick={() => set("kind", k)}>{l}</button>)}
        </div>
        <label className="field"><span>Descrição</span><input value={f.description || ""} onChange={(e) => set("description", e.target.value)} required placeholder="ex.: Spotify, faculdade, bolsa estágio" /></label>
        <div className="row2">
          <label className="field"><span>Valor (R$)</span><input value={f.amount} onChange={(e) => set("amount", e.target.value)} required /></label>
          <label className="field"><span>Dia do mês</span><input type="number" min="1" max="31" value={f.day} onChange={(e) => set("day", e.target.value)} /></label>
        </div>
        <div className="row2">
          <label className="field"><span>Conta / cartão</span><AccountSelect value={f.account_id} onChange={(v) => set("account_id", v)} /></label>
          <label className="field"><span>Forma</span>
            <select value={f.method || ""} onChange={(e) => set("method", e.target.value)} disabled={acc?.type === "credit_card"}>{METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </label>
        </div>
        <label className="field"><span>Categoria</span><CategorySelect kind={f.kind} value={f.category_id} onChange={(v) => set("category_id", v)} /></label>
        <div className="row2">
          <label className="field"><span>A partir de</span><input type="month" value={f.start_month} onChange={(e) => set("start_month", e.target.value)} /></label>
          <label className="field"><span>Até (opcional)</span><input type="month" value={f.end_month || ""} onChange={(e) => set("end_month", e.target.value)} /></label>
        </div>
        {r.id && <label className="check"><input type="checkbox" checked={!!f.active} onChange={(e) => set("active", e.target.checked)} />Ativa</label>}
        <div className="form-actions">
          {r.id && <button type="button" className="btn danger ghost" onClick={remove}>Apagar</button>}
          <span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button>
        </div>
      </form>
    </Modal>
  );
}
