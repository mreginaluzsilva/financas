import { useEffect, useState } from "react";
import { api, brl, centsToInput, dateFull, monthName, todayISO } from "../lib.js";
import { AccountSelect, Empty, Modal, Money, useApp, useToast } from "../ui.jsx";

function Ring({ value, max, color }) {
  const p = max ? Math.min(1, value / max) : 0;
  const r = 42, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 100 100" className="ring">
      <circle cx="50" cy="50" r={r} className="ring-bg" />
      <circle cx="50" cy="50" r={r} stroke={color} strokeDasharray={`${c * p} ${c}`} transform="rotate(-90 50 50)" className="ring-fg" />
      <text x="50" y="56" textAnchor="middle">{Math.round(p * 100)}%</text>
    </svg>
  );
}

export default function Goals() {
  const { version, bump } = useApp();
  const [goals, setGoals] = useState(null);
  const [edit, setEdit] = useState(null);
  const [entry, setEntry] = useState(null);
  useEffect(() => { api("/goals").then(setGoals); }, [version]);

  return (
    <div className="page">
      <header className="page-head">
        <div><h1>Metas e reservas</h1><p className="sub">Reserva de emergência, drone novo, viagem… acompanhe quanto falta e quanto guardar por mês.</p></div>
        <button className="btn primary" onClick={() => setEdit({})}>＋ Nova meta</button>
      </header>
      {!goals ? <div className="spinner" /> : goals.length === 0 ? (
        <div className="card"><Empty icon="🎯" title="Nenhuma meta ainda">Uma meta pode ter aportes manuais ou ser ligada a uma conta (ex.: o saldo do 99Pay vira o progresso da reserva).</Empty></div>
      ) : (
        <div className="goals">
          {goals.map((g) => (
            <div key={g.id} className={`card goal ${g.archived ? "inactive" : ""}`}>
              <div className="goal-top">
                <Ring value={g.saved_cents} max={g.target_cents} color={g.color} />
                <div className="grow">
                  <h3>{g.icon} {g.name}</h3>
                  <p><Money cents={g.saved_cents} className="pos" /> de {brl(g.target_cents)}</p>
                  {g.target_date && <small className="muted">até {dateFull(g.target_date)}</small>}
                </div>
                <button className="icon-btn" onClick={() => setEdit(g)} aria-label="Editar">✎</button>
              </div>
              {g.saved_cents >= g.target_cents ? <p className="pos"><b>Meta batida! 🎉</b></p> : g.monthly_needed_cents != null && (
                <p className="hint">Guardando <b>{brl(g.monthly_needed_cents)}</b> por mês você chega lá em {g.months_left} {g.months_left === 1 ? "mês" : "meses"}.</p>
              )}
              {g.account_id ? <small className="muted">Progresso = saldo da conta ligada.</small> : (
                <>
                  <div className="goal-actions">
                    <button className="btn sm" onClick={() => setEntry({ goal: g, sign: 1 })}>＋ Guardar</button>
                    <button className="btn ghost sm" onClick={() => setEntry({ goal: g, sign: -1 })}>− Retirar</button>
                  </div>
                  {g.entries.length > 0 && (
                    <ul className="mini-list">
                      {g.entries.slice(0, 4).map((e) => (
                        <li key={e.id}><span className="muted">{dateFull(e.date)}</span><span className="grow">{e.note}</span><Money cents={e.amount_cents} sign="auto" />
                          <button className="icon-btn xs" onClick={async () => { await api(`/goals/${g.id}/entries/${e.id}`, { method: "DELETE" }); bump(); }}>✕</button></li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </div>
          ))}
        </div>
      )}
      {edit && <GoalModal g={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); bump(); }} />}
      {entry && <EntryModal {...entry} onClose={() => setEntry(null)} onSaved={() => { setEntry(null); bump(); }} />}
    </div>
  );
}

const ICONS = ["🎯", "🛟", "🚁", "✈️", "💻", "📷", "🏍️", "🏠", "🎓", "🎁"];

function GoalModal({ g, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState({ color: "#22c55e", icon: "🎯", ...g, target: g.target_cents ? centsToInput(g.target_cents) : "" });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  async function save(e) {
    e.preventDefault();
    const body = { name: f.name, target: f.target, target_date: f.target_date || null, account_id: f.account_id || null, color: f.color, icon: f.icon, archived: f.archived ? 1 : 0 };
    try {
      if (g.id) await api(`/goals/${g.id}`, { method: "PUT", body }); else await api("/goals", { method: "POST", body });
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  return (
    <Modal title={g.id ? "Editar meta" : "Nova meta"} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="icon-pick">{ICONS.map((i) => <button type="button" key={i} className={f.icon === i ? "on" : ""} onClick={() => set("icon", i)}>{i}</button>)}</div>
        <label className="field"><span>Nome</span><input value={f.name || ""} onChange={(e) => set("name", e.target.value)} required placeholder="ex.: Reserva de emergência" /></label>
        <div className="row2">
          <label className="field"><span>Valor da meta (R$)</span><input value={f.target} onChange={(e) => set("target", e.target.value)} required /></label>
          <label className="field"><span>Data alvo (opcional)</span><input type="date" value={f.target_date || ""} onChange={(e) => set("target_date", e.target.value)} /></label>
        </div>
        <label className="field"><span>Ligar a uma conta (opcional)</span><AccountSelect value={f.account_id} onChange={(v) => set("account_id", v)} allowEmpty placeholder="— não, vou registrar os aportes —" filter={(a) => a.type !== "credit_card"} /></label>
        <label className="field"><span>Cor</span><input type="color" value={f.color} onChange={(e) => set("color", e.target.value)} /></label>
        {g.id && <label className="check"><input type="checkbox" checked={!!f.archived} onChange={(e) => set("archived", e.target.checked)} />Arquivar</label>}
        <div className="form-actions">
          {g.id && <button type="button" className="btn danger ghost" onClick={async () => { if (confirm("Apagar meta?")) { await api(`/goals/${g.id}`, { method: "DELETE" }); onSaved(); } }}>Apagar</button>}
          <span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button>
        </div>
      </form>
    </Modal>
  );
}

function EntryModal({ goal, sign, onClose, onSaved }) {
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [note, setNote] = useState("");
  async function save(e) {
    e.preventDefault();
    const v = String(amount).replace(/^-/, "");
    await api(`/goals/${goal.id}/entries`, { method: "POST", body: { amount: sign < 0 ? `-${v}` : v, date, note } });
    onSaved();
  }
  return (
    <Modal title={`${sign > 0 ? "Guardar em" : "Retirar de"} ${goal.name}`} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="row2">
          <label className="field"><span>Valor (R$)</span><input autoFocus value={amount} onChange={(e) => setAmount(e.target.value)} required /></label>
          <label className="field"><span>Data</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        </div>
        <label className="field"><span>Observação</span><input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <div className="form-actions"><span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button></div>
      </form>
    </Modal>
  );
}
