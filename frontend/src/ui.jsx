// Componentes compartilhados: modal, seletores, formulário de lançamento, toasts.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api, addMonths, brl, centsToInput, METHODS, monthName, todayISO } from "./lib.js";

export const AppCtx = createContext(null);
export const useApp = () => useContext(AppCtx);

export function Modal({ title, onClose, children, wide }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? "wide" : ""}`}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="Fechar">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function MonthNav({ month, setMonth }) {
  return (
    <div className="month-nav">
      <button className="icon-btn" onClick={() => setMonth(addMonths(month, -1))} aria-label="Mês anterior">‹</button>
      <label className="month-label">
        <span>{monthName(month)}</span>
        <input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
      </label>
      <button className="icon-btn" onClick={() => setMonth(addMonths(month, 1))} aria-label="Próximo mês">›</button>
    </div>
  );
}

export function CategorySelect({ value, onChange, kind = "expense", allowEmpty = true, className = "", ...rest }) {
  const { meta } = useApp();
  const cats = meta.categories.filter((c) => c.kind === kind && (!c.archived || c.id === value));
  return (
    <select {...rest} className={className} value={value ?? ""} onChange={(e) => onChange(e.target.value ? +e.target.value : null)}>
      {allowEmpty && <option value="">— sem categoria —</option>}
      {cats.map((c) => <option key={c.id} value={c.id}>{c.icon} {c.name}</option>)}
    </select>
  );
}

export function AccountSelect({ value, onChange, filter = () => true, allowEmpty = false, placeholder = "— escolha —" }) {
  const { meta } = useApp();
  const accs = meta.accounts.filter((a) => (!a.archived || a.id === value) && filter(a));
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? +e.target.value : null)}>
      {allowEmpty && <option value="">{placeholder}</option>}
      {accs.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
    </select>
  );
}

export function CatChip({ t }) {
  if (!t.category_name) return <span className="chip muted">sem categoria</span>;
  return <span className="chip" style={{ "--c": t.category_color }}>{t.category_icon} {t.category_name}</span>;
}

const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastHost({ children }) {
  const [items, setItems] = useState([]);
  const push = (text, kind = "ok") => {
    const id = Math.random();
    setItems((s) => [...s, { id, text, kind }]);
    setTimeout(() => setItems((s) => s.filter((i) => i.id !== id)), 3500);
  };
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">{items.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>)}</div>
    </ToastCtx.Provider>
  );
}

/** Formulário de lançamento com sugestão automática de categoria. */
export function TxForm({ initial, onClose, onSaved }) {
  const { meta, refreshMeta } = useApp();
  const toast = useToast();
  const editing = !!initial?.id;
  const firstAccount = meta.accounts.find((a) => !a.archived && a.type === "checking")?.id;
  const [f, setF] = useState(() => ({
    kind: "expense", date: todayISO(), description: "", account_id: firstAccount, to_account_id: null,
    category_id: null, method: "pix", paid: 1, installments: 1, total_mode: true, notes: "",
    ...initial,
    amount: initial?.amount_cents != null ? centsToInput(initial.amount_cents) : initial?.amount ?? "",
  }));
  const [sug, setSug] = useState(null);
  const [catTouched, setCatTouched] = useState(editing);
  const [scope, setScope] = useState("one");
  const [busy, setBusy] = useState(false);
  const descRef = useRef();
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const account = meta.accounts.find((a) => a.id === f.account_id);
  const isCard = account?.type === "credit_card";

  useEffect(() => { if (!editing) descRef.current?.focus(); }, []);
  useEffect(() => { if (isCard && f.method !== "credito") set("method", "credito"); }, [isCard]);

  useEffect(() => {
    if (f.kind === "transfer" || f.description.length < 2) { setSug(null); return; }
    const id = setTimeout(async () => {
      const s = await api(`/suggest?description=${encodeURIComponent(f.description)}&kind=${f.kind}&account=${f.account_id || ""}`);
      setSug(s);
      if (!catTouched && s.category_id) set("category_id", s.category_id);
    }, 220);
    return () => clearTimeout(id);
  }, [f.description, f.kind]);

  const applySimilar = (s) => {
    setF((st) => ({ ...st, description: s.description, category_id: s.category_id ?? st.category_id,
      account_id: s.account_id ?? st.account_id, method: s.method ?? st.method,
      amount: st.amount || centsToInput(s.amount_cents) }));
    setCatTouched(true);
  };

  async function save(e) {
    e?.preventDefault();
    setBusy(true);
    try {
      const payload = {
        kind: f.kind, date: f.date, description: f.description.trim(), amount: f.amount,
        account_id: f.account_id, to_account_id: f.kind === "transfer" ? f.to_account_id : null,
        category_id: f.kind === "transfer" ? null : f.category_id, method: f.method, paid: f.paid ? 1 : 0, notes: f.notes,
      };
      if (editing) {
        await api(`/transactions/${initial.id}`, { method: "PUT", body: { ...payload, scope } });
      } else {
        if (isCard && f.kind === "expense" && +f.installments > 1) {
          payload.installments = +f.installments;
          payload.installment_value_is_total = f.total_mode;
        }
        await api("/transactions", { method: "POST", body: payload });
      }
      toast(editing ? "Lançamento atualizado" : "Lançamento salvo");
      refreshMeta();
      onSaved?.();
      onClose();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    const msg = initial.group_id && scope !== "one" ? "Apagar esta e as próximas parcelas?" : "Apagar este lançamento?";
    if (!confirm(msg)) return;
    await api(`/transactions/${initial.id}?scope=${scope}`, { method: "DELETE" });
    toast("Apagado");
    refreshMeta();
    onSaved?.();
    onClose();
  }

  const parcel = isCard && f.kind === "expense" && !editing && +f.installments > 1;
  const amountCents = Math.round(parseFloat(String(f.amount).replace(/\./g, "").replace(",", ".")) * 100) || 0;

  return (
    <Modal title={editing ? "Editar lançamento" : "Novo lançamento"} onClose={onClose}>
      <form onSubmit={save} className="form">
        <div className="seg">
          {[["expense", "Gasto"], ["income", "Entrada"], ["transfer", "Transferência"]].map(([k, l]) => (
            <button type="button" key={k} className={f.kind === k ? `on ${k}` : ""} onClick={() => { set("kind", k); setCatTouched(false); }}>{l}</button>
          ))}
        </div>

        <label className="field">
          <span>Descrição</span>
          <input ref={descRef} value={f.description} onChange={(e) => set("description", e.target.value)} placeholder="ex.: iFood, mercado, Uber…" required />
        </label>
        {!editing && sug?.similar?.length > 0 && f.description.length >= 2 && (
          <div className="similar">
            {sug.similar.filter((s) => s.description.toLowerCase() !== f.description.toLowerCase()).slice(0, 4).map((s) => (
              <button type="button" key={s.description} onClick={() => applySimilar(s)}>{s.description} <small>{brl(s.amount_cents)}</small></button>
            ))}
          </div>
        )}

        <div className="row2">
          <label className="field">
            <span>Valor (R$)</span>
            <input inputMode="decimal" value={f.amount} onChange={(e) => set("amount", e.target.value)} placeholder="0,00" required />
          </label>
          <label className="field">
            <span>Data</span>
            <input type="date" value={f.date} onChange={(e) => set("date", e.target.value)} required />
          </label>
        </div>

        <div className="row2">
          <label className="field">
            <span>{f.kind === "transfer" ? "De" : "Conta / cartão"}</span>
            <AccountSelect value={f.account_id} onChange={(v) => set("account_id", v)} />
          </label>
          {f.kind === "transfer" ? (
            <label className="field">
              <span>Para</span>
              <AccountSelect value={f.to_account_id} onChange={(v) => set("to_account_id", v)} allowEmpty />
            </label>
          ) : (
            <label className="field">
              <span>Forma</span>
              <select value={f.method || ""} onChange={(e) => set("method", e.target.value)} disabled={isCard}>
                {METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          )}
        </div>

        {f.kind !== "transfer" && (
          <label className="field">
            <span>
              Categoria
              {sug?.category_id && !catTouched && <em className="ai"> ✨ sugerida · {sug.reason}</em>}
              {sug?.kind === "transfer" && <em className="ai"> ✨ {sug.reason} — quer marcar como transferência?</em>}
            </span>
            <CategorySelect kind={f.kind} value={f.category_id} onChange={(v) => { set("category_id", v); setCatTouched(true); }} />
          </label>
        )}

        {isCard && f.kind === "expense" && !editing && (
          <div className="row2">
            <label className="field">
              <span>Parcelas</span>
              <select value={f.installments} onChange={(e) => set("installments", +e.target.value)}>
                {Array.from({ length: 24 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n === 1 ? "À vista" : `${n}x`}</option>)}
              </select>
            </label>
            {parcel && (
              <label className="field">
                <span>O valor digitado é</span>
                <select value={f.total_mode ? "total" : "parcela"} onChange={(e) => set("total_mode", e.target.value === "total")}>
                  <option value="total">o total da compra</option>
                  <option value="parcela">o valor de cada parcela</option>
                </select>
              </label>
            )}
          </div>
        )}
        {parcel && amountCents > 0 && (
          <p className="hint">
            {f.installments}x de <b>{brl(f.total_mode ? amountCents / f.installments : amountCents)}</b> · total {brl(f.total_mode ? amountCents : amountCents * f.installments)} · a partir da fatura certa, calculada pelo fechamento do cartão.
          </p>
        )}

        {editing && initial.group_id && (
          <label className="field">
            <span>Aplicar alteração em</span>
            <select value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="one">só nesta parcela ({initial.installment_no}/{initial.installment_total})</option>
              <option value="future">nesta e nas próximas</option>
              <option value="group">em todas as parcelas</option>
            </select>
          </label>
        )}

        <label className="field">
          <span>Observação</span>
          <input value={f.notes || ""} onChange={(e) => set("notes", e.target.value)} placeholder="opcional" />
        </label>

        <label className="check">
          <input type="checkbox" checked={!!f.paid} onChange={(e) => set("paid", e.target.checked ? 1 : 0)} />
          {f.kind === "income" ? "Já recebi" : "Já foi pago / aconteceu"}
          <small>(desmarque para deixar como previsto)</small>
        </label>

        <div className="form-actions">
          {editing && <button type="button" className="btn danger ghost" onClick={remove}>Apagar</button>}
          <span className="spacer" />
          <button type="button" className="btn ghost" onClick={onClose}>Cancelar</button>
          <button className="btn primary" disabled={busy}>{busy ? "Salvando…" : "Salvar"}</button>
        </div>
      </form>
    </Modal>
  );
}

export function Empty({ icon = "🌱", title, children }) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon}</div>
      <b>{title}</b>
      {children && <p>{children}</p>}
    </div>
  );
}

export function Money({ cents, sign, className = "" }) {
  const cls = sign === "auto" ? (cents < 0 ? "neg" : cents > 0 ? "pos" : "") : sign || "";
  return <span className={`money ${cls} ${className}`}>{brl(cents)}</span>;
}

export const monthLabel = monthName;
