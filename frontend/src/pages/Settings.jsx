import { useEffect, useState } from "react";
import { ACCOUNT_TYPES, api, brl, centsToInput } from "../lib.js";
import { CategorySelect, Modal, Money, useApp, useToast } from "../ui.jsx";

export default function Settings() {
  return (
    <div className="page">
      <header className="page-head"><div><h1>Configurações</h1><p className="sub">Contas, categorias, orçamento, regras e backup.</p></div></header>
      <Accounts />
      <Categories />
      <Rules />
      <Backup />
    </div>
  );
}

function Accounts() {
  const { meta, refreshMeta, bump } = useApp();
  const [edit, setEdit] = useState(null);
  const [adjust, setAdjust] = useState(null);
  return (
    <section className="card table-card">
      <div className="card-head"><h2>Contas e cartões</h2><button className="btn sm" onClick={() => setEdit({ type: "checking" })}>＋ Conta</button></div>
      <table className="tx-table">
        <thead><tr><th>Conta</th><th>Tipo</th><th>Detalhes</th><th className="num">Saldo no app</th><th></th></tr></thead>
        <tbody>
          {meta.accounts.map((a) => (
            <tr key={a.id} className={a.archived ? "inactive" : ""}>
              <td onClick={() => setEdit(a)}><span className="acc-badge sm" style={{ background: a.color }}>{a.name.slice(0, 2)}</span> <b>{a.name}</b>{a.archived ? <span className="badge">arquivada</span> : null}</td>
              <td className="muted" onClick={() => setEdit(a)}>{ACCOUNT_TYPES[a.type]}</td>
              <td className="muted" onClick={() => setEdit(a)}>
                {a.type === "credit_card" ? `fecha dia ${a.closing_day ?? "?"} · vence dia ${a.due_day ?? "?"}` : a.aliases ? `reconhece: ${a.aliases}` : ""}
              </td>
              <td className="num"><Money cents={a.type === "credit_card" ? -a.balance_cents : a.balance_cents} sign="auto" /></td>
              <td className="num"><button className="btn ghost sm" onClick={() => setAdjust(a)}>Ajustar saldo</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {edit && <AccountModal a={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refreshMeta(); bump(); }} />}
      {adjust && <AdjustModal a={adjust} onClose={() => setAdjust(null)} onSaved={() => { setAdjust(null); refreshMeta(); bump(); }} />}
    </section>
  );
}

function AccountModal({ a, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState({ color: "#7c5cff", aliases: "", ...a, initial: centsToInput(a.initial_cents || 0) });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const card = f.type === "credit_card";
  async function save(e) {
    e.preventDefault();
    const body = { name: f.name, type: f.type, color: f.color, aliases: f.aliases, initial: f.initial, archived: f.archived ? 1 : 0,
      closing_day: card ? +f.closing_day || null : null, due_day: card ? +f.due_day || null : null };
    try {
      if (a.id) await api(`/accounts/${a.id}`, { method: "PUT", body }); else await api("/accounts", { method: "POST", body });
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  async function remove() {
    if (!confirm("Remover conta? Se tiver lançamentos, ela só será arquivada.")) return;
    const r = await api(`/accounts/${a.id}`, { method: "DELETE" });
    if (r.message) toast(r.message);
    onSaved();
  }
  return (
    <Modal title={a.id ? `Editar ${a.name}` : "Nova conta"} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="row2">
          <label className="field"><span>Nome</span><input value={f.name || ""} onChange={(e) => set("name", e.target.value)} required /></label>
          <label className="field"><span>Tipo</span><select value={f.type} onChange={(e) => set("type", e.target.value)}>{Object.entries(ACCOUNT_TYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        </div>
        {card && (
          <div className="row2">
            <label className="field"><span>Dia do fechamento</span><input type="number" min="1" max="31" value={f.closing_day || ""} onChange={(e) => set("closing_day", e.target.value)} /></label>
            <label className="field"><span>Dia do vencimento</span><input type="number" min="1" max="31" value={f.due_day || ""} onChange={(e) => set("due_day", e.target.value)} /></label>
          </div>
        )}
        {card && <p className="hint">Compras a partir do dia do fechamento caem na fatura seguinte. Está no app do banco, em Cartões → Fatura.</p>}
        {!card && (
          <label className="field"><span>Palavras que identificam transferências para esta conta</span>
            <input value={f.aliases || ""} onChange={(e) => set("aliases", e.target.value)} placeholder="ex.: 99pay, seu nome completo" />
            <small className="muted">Separadas por vírgula. Quando um extrato tiver isso na descrição, o app marca como transferência entre suas contas, e não como gasto ou entrada.</small></label>
        )}
        <div className="row2">
          <label className="field"><span>Saldo inicial (R$)</span><input value={f.initial} onChange={(e) => set("initial", e.target.value)} /></label>
          <label className="field"><span>Cor</span><input type="color" value={f.color} onChange={(e) => set("color", e.target.value)} /></label>
        </div>
        {a.id && <label className="check"><input type="checkbox" checked={!!f.archived} onChange={(e) => set("archived", e.target.checked)} />Arquivada (some dos seletores)</label>}
        <div className="form-actions">
          {a.id && <button type="button" className="btn danger ghost" onClick={remove}>Remover</button>}
          <span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button>
        </div>
      </form>
    </Modal>
  );
}

function AdjustModal({ a, onClose, onSaved }) {
  const card = a.type === "credit_card";
  const [v, setV] = useState(centsToInput(a.balance_cents));
  async function save(e) {
    e.preventDefault();
    await api(`/accounts/${a.id}/adjust`, { method: "POST", body: { balance: v } });
    onSaved();
  }
  return (
    <Modal title={`Ajustar saldo · ${a.name}`} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <p className="muted">No app você tem <b>{brl(a.balance_cents)}</b>{card ? " em aberto" : ""}. Digite o valor que aparece no banco agora. O app cria um lançamento de “ajuste” com a diferença.</p>
        <label className="field"><span>{card ? "Valor em aberto no cartão (R$)" : "Saldo real hoje (R$)"}</span><input autoFocus value={v} onChange={(e) => setV(e.target.value)} /></label>
        <div className="form-actions"><span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Ajustar</button></div>
      </form>
    </Modal>
  );
}

function Categories() {
  const { meta, refreshMeta, bump } = useApp();
  const toast = useToast();
  const [kind, setKind] = useState("expense");
  const [edit, setEdit] = useState(null);
  const cats = meta.categories.filter((c) => c.kind === kind);
  async function saveBudget(c, value) {
    await api(`/categories/${c.id}`, { method: "PUT", body: { budget: value } });
    refreshMeta(); bump();
    toast(`Orçamento de ${c.name} salvo`);
  }
  return (
    <section className="card table-card">
      <div className="card-head">
        <h2>Categorias e orçamento</h2>
        <div className="seg sm">{[["expense", "Gastos"], ["income", "Entradas"]].map(([k, l]) => <button key={k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{l}</button>)}</div>
        <button className="btn sm" onClick={() => setEdit({ kind, color: "#7c5cff", icon: "•" })}>＋ Categoria</button>
      </div>
      {kind === "expense" && <p className="hint pad">O orçamento é o “valor esperado” da planilha: o painel avisa quando o ritmo de gasto vai estourar.</p>}
      <table className="tx-table">
        <tbody>
          {cats.map((c) => (
            <tr key={c.id} className={c.archived ? "inactive" : ""}>
              <td onClick={() => setEdit(c)}><span className="chip" style={{ "--c": c.color }}>{c.icon} {c.name}</span></td>
              <td className="muted" onClick={() => setEdit(c)}>{c.description}</td>
              {kind === "expense" && (
                <td className="num budget-cell">
                  <label>orçamento/mês R$ <input defaultValue={c.budget_cents ? centsToInput(c.budget_cents) : ""} placeholder="—"
                    onBlur={(e) => e.target.value !== (c.budget_cents ? centsToInput(c.budget_cents) : "") && saveBudget(c, e.target.value)} /></label>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {edit && <CategoryModal c={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refreshMeta(); bump(); }} />}
    </section>
  );
}

function CategoryModal({ c, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState({ ...c });
  const [moveTo, setMoveTo] = useState(null);
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  async function save(e) {
    e.preventDefault();
    const body = { name: f.name, kind: f.kind, color: f.color, icon: f.icon, description: f.description, archived: f.archived ? 1 : 0 };
    try {
      if (c.id) await api(`/categories/${c.id}`, { method: "PUT", body }); else await api("/categories", { method: "POST", body });
      onSaved();
    } catch (err) { toast(err.message, "error"); }
  }
  async function remove() {
    if (!confirm(moveTo ? "Apagar e mover os lançamentos?" : "Apagar? Os lançamentos ficam sem categoria.")) return;
    await api(`/categories/${c.id}`, { method: "DELETE", body: { move_to: moveTo } });
    onSaved();
  }
  return (
    <Modal title={c.id ? "Editar categoria" : "Nova categoria"} onClose={onClose}>
      <form className="form" onSubmit={save}>
        <div className="row2">
          <label className="field"><span>Nome</span><input value={f.name || ""} onChange={(e) => set("name", e.target.value)} required /></label>
          <label className="field"><span>Ícone (emoji)</span><input value={f.icon || ""} onChange={(e) => set("icon", e.target.value)} maxLength={4} /></label>
        </div>
        <label className="field"><span>Descrição</span><input value={f.description || ""} onChange={(e) => set("description", e.target.value)} /></label>
        <label className="field"><span>Cor</span><input type="color" value={f.color} onChange={(e) => set("color", e.target.value)} /></label>
        {c.id && <label className="check"><input type="checkbox" checked={!!f.archived} onChange={(e) => set("archived", e.target.checked)} />Arquivada</label>}
        {c.id && <label className="field"><span>Ao apagar, mover lançamentos para</span><CategorySelect kind={c.kind} value={moveTo} onChange={setMoveTo} /></label>}
        <div className="form-actions">
          {c.id && <button type="button" className="btn danger ghost" onClick={remove}>Apagar</button>}
          <span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Salvar</button>
        </div>
      </form>
    </Modal>
  );
}

function Rules() {
  const { version, bump } = useApp();
  const toast = useToast();
  const [rules, setRules] = useState([]);
  const [pattern, setPattern] = useState("");
  const [cat, setCat] = useState(null);
  const [apply, setApply] = useState(true);
  const [showSeed, setShowSeed] = useState(false);
  useEffect(() => { api("/rules").then(setRules); }, [version]);
  async function add(e) {
    e.preventDefault();
    try {
      const r = await api("/rules", { method: "POST", body: { pattern, category_id: cat, apply_existing: apply } });
      toast(`Regra criada${r.applied ? ` · ${r.applied} lançamentos atualizados` : ""}`);
      setPattern("");
      bump();
    } catch (err) { toast(err.message, "error"); }
  }
  const mine = rules.filter((r) => r.priority >= 0);
  const seed = rules.filter((r) => r.priority < 0);
  return (
    <section className="card">
      <div className="card-head"><h2>Regras de categorização</h2></div>
      <p className="muted">O app já aprende sozinho com as categorias que você escolhe. Regras servem para forçar: “tudo que tiver <i>uber</i> é Transporte”.</p>
      <form className="rule-form" onSubmit={add}>
        <input placeholder="se a descrição contém…" value={pattern} onChange={(e) => setPattern(e.target.value)} required />
        <CategorySelect value={cat} onChange={setCat} allowEmpty={false} />
        <label className="check small"><input type="checkbox" checked={apply} onChange={(e) => setApply(e.target.checked)} />aplicar nos lançamentos que já existem</label>
        <button className="btn primary sm" disabled={!cat}>Criar regra</button>
      </form>
      <ul className="rules">
        {mine.map((r) => <li key={r.id}><code>{r.pattern}</code> → {r.category_name || r.kind}<button className="icon-btn xs" onClick={async () => { await api(`/rules/${r.id}`, { method: "DELETE" }); bump(); }}>✕</button></li>)}
        {!mine.length && <li className="muted">Nenhuma regra sua ainda.</li>}
      </ul>
      <button className="btn ghost sm" onClick={() => setShowSeed(!showSeed)}>{showSeed ? "Esconder" : "Ver"} as {seed.length} palavras-chave de fábrica</button>
      {showSeed && <ul className="rules seed">{seed.map((r) => <li key={r.id}><code>{r.pattern}</code> → {r.category_name}<button className="icon-btn xs" onClick={async () => { await api(`/rules/${r.id}`, { method: "DELETE" }); bump(); }}>✕</button></li>)}</ul>}
    </section>
  );
}

function Backup() {
  const toast = useToast();
  async function restore(e) {
    const f = e.target.files[0];
    if (!f || !confirm("Restaurar este backup? Os dados atuais serão substituídos (uma cópia de segurança é guardada na pasta data/).")) return;
    const form = new FormData();
    form.append("file", f);
    try {
      await api("/restore", { method: "POST", form });
      toast("Backup restaurado");
      setTimeout(() => location.reload(), 800);
    } catch (err) { toast(err.message, "error"); }
  }
  return (
    <section className="card">
      <div className="card-head"><h2>Backup</h2></div>
      <p className="muted">Todos os dados ficam no arquivo <code>data/financas.db</code> na pasta do projeto, que <b>não</b> vai pro GitHub. Baixe um backup de vez em quando e guarde num lugar seguro (Drive, pendrive).</p>
      <div className="upload-row">
        <a className="btn primary" href="/api/backup">⬇ Baixar backup (.db)</a>
        <a className="btn" href="/api/export.csv">⬇ Exportar lançamentos (.csv)</a>
        <label className="btn ghost">⬆ Restaurar backup<input type="file" accept=".db" hidden onChange={restore} /></label>
      </div>
    </section>
  );
}
