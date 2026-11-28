import { useEffect, useMemo, useState } from "react";
import { api, brl, dateBR } from "../lib.js";
import { AccountSelect, CatChip, CategorySelect, Empty, Money, MonthNav, useApp, useToast } from "../ui.jsx";

const TABS = [
  ["all", "Tudo"],
  ["variable", "Gastos do mês"],
  ["fixed", "Fixos"],
  ["installments", "Parcelas"],
  ["income", "Entradas"],
  ["transfer", "Transferências"],
];

function matchTab(t, tab) {
  switch (tab) {
    case "variable": return t.kind === "expense" && !t.is_fixed && !t.group_id;
    case "fixed": return t.kind === "expense" && t.is_fixed;
    case "installments": return !!t.group_id;
    case "income": return t.kind === "income";
    case "transfer": return t.kind === "transfer" || t.kind === "adjust";
    default: return true;
  }
}

export default function Transactions() {
  const { month, setMonth, version, bump, openTx, params, refreshMeta } = useApp();
  const toast = useToast();
  const [list, setList] = useState(null);
  const [tab, setTab] = useState("all");
  const [q, setQ] = useState("");
  const [account, setAccount] = useState(null);
  const [category, setCategory] = useState(params.get("category") || "");
  const [sel, setSel] = useState(new Set());
  const [bulkCat, setBulkCat] = useState(null);
  const [allMonths, setAllMonths] = useState(false);

  useEffect(() => {
    const p = new URLSearchParams();
    if (!allMonths) p.set("month", month);
    if (account) p.set("account", account);
    if (category) p.set("category", category);
    if (q && allMonths) p.set("q", q);
    api(`/transactions?${p}`).then(setList);
    setSel(new Set());
  }, [month, version, account, category, allMonths, allMonths && q]);

  const shown = useMemo(() => {
    if (!list) return [];
    const needle = q.trim().toLowerCase();
    return list.filter((t) => matchTab(t, tab) && (!needle || t.description.toLowerCase().includes(needle) || (t.notes || "").toLowerCase().includes(needle)));
  }, [list, tab, q]);

  const totals = useMemo(() => {
    let inc = 0, exp = 0;
    for (const t of shown) {
      if (t.kind === "income") inc += t.amount_cents;
      if (t.kind === "expense") exp += t.amount_cents;
    }
    return { inc, exp };
  }, [shown]);

  async function patch(t, body) {
    await api(`/transactions/${t.id}`, { method: "PUT", body });
    setList((l) => l.map((x) => (x.id === t.id ? { ...x, ...body } : x)));
    refreshMeta();
  }

  async function changeCategory(t, category_id) {
    await patch(t, { category_id });
    bump();
    toast("Categoria atualizada — o app aprende com isso ✨");
  }

  async function bulkApply() {
    if (!sel.size || !bulkCat) return;
    await api("/transactions/bulk", { method: "POST", body: { ids: [...sel], patch: { category_id: bulkCat } } });
    toast(`${sel.size} lançamentos categorizados`);
    bump();
  }

  async function bulkDelete() {
    if (!sel.size || !confirm(`Apagar ${sel.size} lançamento(s)?`)) return;
    await api("/transactions/bulk", { method: "POST", body: { ids: [...sel], delete: true } });
    toast("Apagados");
    bump();
    refreshMeta();
  }

  const toggle = (id) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const counts = useMemo(() => Object.fromEntries(TABS.map(([k]) => [k, (list || []).filter((t) => matchTab(t, k)).length])), [list]);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Lançamentos</h1>
          <p className="sub">Clique na categoria para trocar; clique na linha para editar.</p>
        </div>
        {!allMonths && <MonthNav month={month} setMonth={setMonth} />}
      </header>

      <div className="toolbar">
        <div className="tabs">
          {TABS.map(([k, l]) => (
            <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}<small>{counts[k]}</small></button>
          ))}
        </div>
        <div className="filters">
          <input className="search" placeholder="Buscar…" value={q} onChange={(e) => setQ(e.target.value)} />
          <AccountSelect value={account} onChange={setAccount} allowEmpty placeholder="Todas as contas" />
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Todas as categorias</option>
            <option value="none">⚠ Sem categoria</option>
            <CategoryOptions />
          </select>
          <label className="check small"><input type="checkbox" checked={allMonths} onChange={(e) => setAllMonths(e.target.checked)} />todos os meses</label>
        </div>
      </div>

      {sel.size > 0 && (
        <div className="bulkbar">
          <b>{sel.size} selecionado(s)</b>
          <CategorySelect value={bulkCat} onChange={setBulkCat} />
          <button className="btn primary sm" onClick={bulkApply} disabled={!bulkCat}>Aplicar categoria</button>
          <button className="btn danger ghost sm" onClick={bulkDelete}>Apagar</button>
          <button className="btn ghost sm" onClick={() => setSel(new Set())}>Limpar seleção</button>
        </div>
      )}

      <div className="card table-card">
        {!list ? <div className="spinner" /> : shown.length === 0 ? (
          <Empty title="Nenhum lançamento aqui">Aperte <kbd>N</kbd> para lançar, ou importe um extrato.</Empty>
        ) : (
          <table className="tx-table">
            <thead>
              <tr>
                <th className="w-check"><input type="checkbox" checked={sel.size === shown.length} onChange={(e) => setSel(e.target.checked ? new Set(shown.map((t) => t.id)) : new Set())} /></th>
                <th>Data</th><th>Descrição</th><th>Categoria</th><th>Conta</th><th className="num">Valor</th><th className="w-paid">Pago</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((t) => (
                <tr key={t.id} className={`${t.paid ? "" : "pending"} ${sel.has(t.id) ? "selected" : ""}`}>
                  <td className="w-check"><input type="checkbox" checked={sel.has(t.id)} onChange={() => toggle(t.id)} /></td>
                  <td className="muted nowrap" onClick={() => openTx(t)}>{dateBR(t.date)}{allMonths && <small> /{t.date.slice(2, 4)}</small>}</td>
                  <td className="desc" onClick={() => openTx(t)}>
                    <span>{t.description}</span>
                    {t.installment_no && <span className="badge">{t.installment_no}/{t.installment_total}</span>}
                    {t.is_fixed ? <span className="badge fixed">fixo</span> : null}
                    {!t.paid && <span className="badge warn">previsto</span>}
                    {t.notes && <small className="muted note">{t.notes}</small>}
                  </td>
                  <td>
                    {t.kind === "transfer" ? <span className="chip muted">⇄ {t.account_name} → {t.to_account_name}</span>
                      : t.kind === "adjust" ? <span className="chip muted">ajuste</span>
                      : <InlineCategory t={t} onChange={(v) => changeCategory(t, v)} />}
                  </td>
                  <td className="muted nowrap">{t.account_name}</td>
                  <td className="num nowrap" onClick={() => openTx(t)}>
                    <Money cents={t.kind === "expense" ? -t.amount_cents : t.kind === "income" ? t.amount_cents : t.amount_cents}
                           sign={t.kind === "transfer" ? "" : "auto"} />
                  </td>
                  <td className="w-paid">
                    {t.kind !== "transfer" && <input type="checkbox" title="Pago?" checked={!!t.paid} onChange={(e) => patch(t, { paid: e.target.checked ? 1 : 0 })} />}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan="5">{shown.length} lançamento(s)</td>
                <td className="num" colSpan="2">
                  {totals.inc > 0 && <div className="pos">+ {brl(totals.inc)}</div>}
                  {totals.exp > 0 && <div className="neg">− {brl(totals.exp)}</div>}
                </td>
              </tr>
            </tfoot>
          </table>
        )}
      </div>
    </div>
  );
}

function CategoryOptions() {
  const { meta } = useApp();
  return meta.categories.filter((c) => !c.archived).map((c) => (
    <option key={c.id} value={c.id}>{c.kind === "income" ? "↓ " : ""}{c.icon} {c.name}</option>
  ));
}

function InlineCategory({ t, onChange }) {
  const [edit, setEdit] = useState(false);
  if (!edit) return <button className="chip-btn" onClick={() => setEdit(true)}><CatChip t={t} /></button>;
  return (
    <CategorySelect className="inline" kind={t.kind} value={t.category_id} autoFocus onBlur={() => setEdit(false)}
                    onChange={(v) => { setEdit(false); if (v !== t.category_id) onChange(v); }} />
  );
}
