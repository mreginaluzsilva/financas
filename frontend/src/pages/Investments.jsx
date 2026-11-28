import { useEffect, useMemo, useState } from "react";
import { addMonths, api, brl, dateFull, monthShort, todayISO } from "../lib.js";
import { LineChart } from "../charts.jsx";
import { AccountSelect, Empty, Modal, Money, useApp, useToast } from "../ui.jsx";

const KINDS = { aporte: "Aporte", resgate: "Resgate", rendimento: "Rendimento", saldo: "Saldo atual (informado)" };

export default function Investments() {
  const { version, bump } = useApp();
  const [data, setData] = useState(null);
  const [edit, setEdit] = useState(null);
  const [entry, setEntry] = useState(null);
  useEffect(() => { api("/investments").then(setData); }, [version]);

  return (
    <div className="page">
      <header className="page-head">
        <div><h1>Investimentos</h1><p className="sub">Registre aportes, resgates ou só o saldo atual de cada aplicação.</p></div>
        <button className="btn primary" onClick={() => setEdit({})}>＋ Investimento</button>
      </header>
      {!data ? <div className="spinner" /> : (
        <>
          <section className="grid-2 wide-left">
            <div className="card">
              <div className="card-head"><h2>Patrimônio investido</h2><Money cents={data.total_cents} className="big pos" /></div>
              {data.series.length > 1 ? (
                <LineChart labels={data.series.map((s) => s.month)} formatX={monthShort}
                           series={[{ label: "Total", color: "var(--pos)", fill: true, points: data.series.map((s) => ({ y: s.value_cents })) }]} />
              ) : <Empty title="O gráfico aparece quando houver mais de um mês de histórico" />}
            </div>
            <div className="stack">
              {data.items.length === 0 && <div className="card"><Empty icon="📈" title="Nenhum investimento">CDB, Tesouro, caixinha…</Empty></div>}
              {data.items.map((it) => (
                <div key={it.id} className={`card inv ${it.archived ? "inactive" : ""}`}>
                  <div className="card-head">
                    <div><h3>{it.name}</h3><small className="muted">{[it.type, it.institution, it.rate_note].filter(Boolean).join(" · ")}</small></div>
                    <button className="icon-btn" onClick={() => setEdit(it)}>✎</button>
                  </div>
                  <Money cents={it.value_cents} className="big" />
                  <div className="goal-actions">
                    <button className="btn sm" onClick={() => setEntry({ inv: it, kind: "aporte" })}>＋ Aporte</button>
                    <button className="btn ghost sm" onClick={() => setEntry({ inv: it, kind: "resgate" })}>− Resgate</button>
                    <button className="btn ghost sm" onClick={() => setEntry({ inv: it, kind: "saldo" })}>Atualizar saldo</button>
                  </div>
                  {it.entries.length > 0 && (
                    <ul className="mini-list">
                      {it.entries.slice(0, 4).map((e) => (
                        <li key={e.id}><span className="muted">{dateFull(e.date)}</span><span className="grow">{KINDS[e.kind]}</span>
                          <Money cents={e.kind === "resgate" ? -e.amount_cents : e.amount_cents} sign={e.kind === "saldo" ? "" : "auto"} />
                          <button className="icon-btn xs" onClick={async () => { await api(`/investments/${it.id}/entries/${e.id}`, { method: "DELETE" }); bump(); }}>✕</button></li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </section>
          <Simulator start={data.total_cents} />
        </>
      )}
      {edit && <InvModal it={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); bump(); }} />}
      {entry && <EntryModal {...entry} onClose={() => setEntry(null)} onSaved={() => { setEntry(null); bump(); }} />}
    </div>
  );
}

// Mesmos cenários da aba "Investimento" da sua planilha (taxa de 0,7974% ao mês)
const DEFAULT_SCENARIOS = [
  { name: "Fiz o que deu", monthly: 150, color: "#94a3b8" },
  { name: "Arrasou", monthly: 300, color: "#22c55e" },
  { name: "Cenário do caralho", monthly: 600, color: "#a855f7" },
];

function Simulator({ start }) {
  const [initial, setInitial] = useState(Math.round(start / 100) || 1200);
  const [rate, setRate] = useState(0.7974);
  const [months, setMonths] = useState(36);
  const [scen, setScen] = useState(() => {
    try { return JSON.parse(localStorage.getItem("sim_scen")) || DEFAULT_SCENARIOS; } catch { return DEFAULT_SCENARIOS; }
  });
  useEffect(() => { try { localStorage.setItem("sim_scen", JSON.stringify(scen)); } catch {} }, [scen]);
  const base = todayISO().slice(0, 7);
  const labels = Array.from({ length: months + 1 }, (_, i) => addMonths(base, i));
  const series = useMemo(() => scen.map((s) => {
    let v = +initial;
    const pts = [{ y: Math.round(v * 100) }];
    for (let i = 1; i <= months; i++) { v = v * (1 + rate / 100) + +s.monthly; pts.push({ y: Math.round(v * 100) }); }
    return { label: s.name, color: s.color, points: pts, final: v, invested: +initial + s.monthly * months };
  }), [scen, initial, rate, months]);

  return (
    <section className="card">
      <div className="card-head"><h2>Simulador de cenários</h2><small className="muted">juros compostos mensais</small></div>
      <div className="sim-controls">
        <label className="field"><span>Começando com (R$)</span><input type="number" value={initial} onChange={(e) => setInitial(e.target.value)} /></label>
        <label className="field"><span>Rendimento ao mês (%)</span><input type="number" step="0.01" value={rate} onChange={(e) => setRate(+e.target.value)} /></label>
        <label className="field"><span>Por quantos meses</span><input type="number" value={months} min="1" max="360" onChange={(e) => setMonths(Math.max(1, Math.min(360, +e.target.value)))} /></label>
      </div>
      <LineChart labels={labels} formatX={monthShort} series={series} height={230} />
      <div className="scen-list">
        {scen.map((s, i) => (
          <div key={i} className="scen">
            <i style={{ background: s.color }} />
            <input className="scen-name" value={s.name} onChange={(e) => setScen(scen.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
            <label>aporte/mês R$ <input type="number" value={s.monthly} onChange={(e) => setScen(scen.map((x, j) => (j === i ? { ...x, monthly: +e.target.value } : x)))} /></label>
            <span className="grow" />
            <div className="scen-result">
              <b>{brl(series[i].final * 100)}</b>
              <small className="muted">você colocou {brl(series[i].invested * 100)} · juros {brl((series[i].final - series[i].invested) * 100)} · rende {brl(series[i].final * rate)} /mês</small>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function InvModal({ it, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState({ type: "Renda fixa", ...it });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  async function save(e) {
    e.preventDefault();
    const body = { name: f.name, type: f.type, institution: f.institution, rate_note: f.rate_note, archived: f.archived ? 1 : 0 };
    try {
      if (it.id) await api(`/investments/${it.id}`, { method: "PUT", body }); else await api("/investments", { method: "POST", body });
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  return (
    <Modal title={it.id ? "Editar investimento" : "Novo investimento"} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <label className="field"><span>Nome</span><input value={f.name || ""} onChange={(e) => set("name", e.target.value)} required placeholder="ex.: CDB C6, Tesouro Selic, Caixinha" /></label>
        <div className="row2">
          <label className="field"><span>Tipo</span><input value={f.type || ""} onChange={(e) => set("type", e.target.value)} list="inv-types" />
            <datalist id="inv-types">{["CDB", "Tesouro Direto", "LCI/LCA", "Poupança", "Caixinha", "Ações", "FII", "Cripto"].map((x) => <option key={x} value={x} />)}</datalist></label>
          <label className="field"><span>Instituição</span><input value={f.institution || ""} onChange={(e) => set("institution", e.target.value)} /></label>
        </div>
        <label className="field"><span>Rentabilidade (anotação)</span><input value={f.rate_note || ""} onChange={(e) => set("rate_note", e.target.value)} placeholder="ex.: 102% do CDI" /></label>
        {it.id && <label className="check"><input type="checkbox" checked={!!f.archived} onChange={(e) => set("archived", e.target.checked)} />Arquivar (resgatei tudo)</label>}
        <div className="form-actions">
          {it.id && <button type="button" className="btn danger ghost" onClick={async () => { if (confirm("Apagar investimento e histórico?")) { await api(`/investments/${it.id}`, { method: "DELETE" }); onSaved(); } }}>Apagar</button>}
          <span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button>
        </div>
      </form>
    </Modal>
  );
}

function EntryModal({ inv, kind: k0, onClose, onSaved }) {
  const [kind, setKind] = useState(k0);
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayISO());
  const [account, setAccount] = useState(null);
  const toast = useToast();
  async function save(e) {
    e.preventDefault();
    try {
      await api(`/investments/${inv.id}/entries`, { method: "POST", body: { kind, amount, date, account_id: account } });
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  return (
    <Modal title={inv.name} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="seg">{Object.entries(KINDS).map(([k, l]) => <button type="button" key={k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{l.split(" ")[0]}</button>)}</div>
        <div className="row2">
          <label className="field"><span>{kind === "saldo" ? "Saldo total hoje (R$)" : "Valor (R$)"}</span><input autoFocus value={amount} onChange={(e) => setAmount(e.target.value)} required /></label>
          <label className="field"><span>Data</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        </div>
        {(kind === "aporte" || kind === "resgate") && (
          <label className="field"><span>{kind === "aporte" ? "Saiu de qual conta? (opcional)" : "Voltou pra qual conta? (opcional)"}</span>
            <AccountSelect value={account} onChange={setAccount} allowEmpty placeholder="— não mexer no saldo das contas —" filter={(a) => a.type !== "credit_card"} /></label>
        )}
        {kind === "saldo" && <p className="hint">Use quando abrir o app do banco e ver o saldo: o rendimento fica embutido.</p>}
        <div className="form-actions"><span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button></div>
      </form>
    </Modal>
  );
}
