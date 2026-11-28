import { useEffect, useState } from "react";
import { api, brl, dateBR, dateFull, monthName, monthShort } from "../lib.js";
import { AccountSelect, CatChip, Empty, Modal, Money, useApp, useToast } from "../ui.jsx";

const STATUS = { paga: "✓ paga", aberta: "aberta", futura: "futura", atrasada: "atrasada", parcial: "parcial" };

export default function Cards() {
  const { meta, params, version, bump, openTx, refreshMeta } = useApp();
  const toast = useToast();
  const cards = meta.accounts.filter((a) => a.type === "credit_card" && !a.archived);
  const [cardId, setCardId] = useState(+params.get("id") || cards[0]?.id);
  const [invs, setInvs] = useState(null);
  const [month, setMonth] = useState(null);
  const [items, setItems] = useState([]);
  const [paying, setPaying] = useState(false);
  const card = meta.accounts.find((a) => a.id === cardId);

  useEffect(() => {
    if (!cardId) return;
    api(`/cards/${cardId}/invoices`).then((l) => {
      setInvs(l);
      if (!month || !l.find((i) => i.month === month)) {
        const open = l.find((i) => i.status === "aberta") || l.find((i) => i.status === "futura") || l[l.length - 1];
        setMonth(open?.month || meta.current_month);
      }
    });
  }, [cardId, version]);

  useEffect(() => {
    if (cardId && month) api(`/transactions?month=${month}&account=${cardId}`).then((l) => setItems(l.filter((t) => t.account_id === cardId && t.kind !== "transfer")));
  }, [cardId, month, version]);

  if (!cards.length) return <div className="page"><Empty icon="💳" title="Nenhum cartão cadastrado">Adicione um em <a href="#/config">Configurações</a>.</Empty></div>;
  const inv = invs?.find((i) => i.month === month);
  const byCat = {};
  for (const t of items) if (t.kind === "expense") {
    const k = t.category_name || "Sem categoria";
    byCat[k] = byCat[k] || { name: k, color: t.category_color || "#9ca3af", cents: 0 };
    byCat[k].cents += t.amount_cents;
  }
  const catList = Object.values(byCat).sort((a, b) => b.cents - a.cents);

  async function unpay() {
    if (!confirm("Desfazer o pagamento desta fatura?")) return;
    await api(`/cards/${cardId}/unpay`, { method: "POST", body: { month } });
    bump(); refreshMeta();
    toast("Pagamento desfeito");
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Cartões</h1>
          <p className="sub">
            {card?.closing_day ? <>Fecha dia <b>{card.closing_day}</b> · vence dia <b>{card.due_day}</b> · </> : null}
            <a href="#/config">ajustar datas</a>
          </p>
        </div>
        <div className="seg">
          {cards.map((c) => <button key={c.id} className={c.id === cardId ? "on" : ""} onClick={() => { setCardId(c.id); setMonth(null); }}>{c.name}</button>)}
        </div>
      </header>

      <div className="invoice-strip">
        {invs?.map((i) => (
          <button key={i.month} className={`inv-chip ${i.status} ${i.month === month ? "on" : ""}`} onClick={() => setMonth(i.month)}>
            <span>{monthShort(i.month)}</span>
            <b>{brl(i.total_cents)}</b>
            <small>{STATUS[i.status]}</small>
          </button>
        ))}
      </div>

      {month && (
        <section className="grid-2 wide-left">
          <div className="card table-card">
            <div className="card-head">
              <h2>Fatura de {monthName(month)}</h2>
              <button className="btn ghost sm" onClick={() => openTx({ account_id: cardId, method: "credito", kind: "expense" })}>＋ compra</button>
            </div>
            {items.length === 0 ? <Empty title="Fatura vazia" /> : (
              <table className="tx-table">
                <tbody>
                  {items.map((t) => (
                    <tr key={t.id} onClick={() => openTx(t)} className={t.paid ? "" : "pending"}>
                      <td className="muted nowrap">{dateBR(t.date)}</td>
                      <td className="desc">
                        <span>{t.description}</span>
                        {t.installment_no && <span className="badge">{t.installment_no}/{t.installment_total}</span>}
                        {t.is_fixed ? <span className="badge fixed">fixo</span> : null}
                      </td>
                      <td><CatChip t={t} /></td>
                      <td className="num"><Money cents={t.kind === "expense" ? t.amount_cents : -t.amount_cents} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className="stack">
            <div className="card invoice-total">
              <span className="muted">Total da fatura</span>
              <Money cents={inv?.total_cents || 0} className="big" />
              {inv && <p className="muted">Vence {dateFull(inv.due_date)} · {inv.items} itens</p>}
              {inv?.paid_cents > 0 && <p className="pos">Pago: {brl(inv.paid_cents)}</p>}
              {inv && inv.status !== "paga" && <button className="btn primary full" onClick={() => setPaying(true)}>Pagar fatura</button>}
              {inv?.paid_cents > 0 && <button className="btn ghost full sm" onClick={unpay}>Desfazer pagamento</button>}
              <p className="hint">Pagar a fatura cria uma <b>transferência</b> da conta pro cartão, então o gasto não é contado duas vezes.</p>
            </div>
            <div className="card">
              <h3>Por categoria</h3>
              {catList.map((c) => (
                <div key={c.name} className="hbar"><span><i className="dot" style={{ background: c.color }} />{c.name}</span><b>{brl(c.cents)}</b></div>
              ))}
            </div>
          </div>
        </section>
      )}
      {paying && inv && <PayModal card={card} inv={inv} onClose={() => setPaying(false)} onDone={() => { setPaying(false); bump(); refreshMeta(); toast("Fatura paga 🎉"); }} />}
    </div>
  );
}

function PayModal({ card, inv, onClose, onDone }) {
  const { meta } = useApp();
  const [from, setFrom] = useState(meta.accounts.find((a) => a.type === "checking" && !a.archived)?.id);
  const [amount, setAmount] = useState(((inv.total_cents - inv.paid_cents) / 100).toFixed(2).replace(".", ","));
  const [date, setDate] = useState(meta.today);
  const toast = useToast();
  async function pay(e) {
    e.preventDefault();
    try {
      await api(`/cards/${card.id}/pay`, { method: "POST", body: { month: inv.month, from_account_id: from, amount, date } });
      onDone();
    } catch (err) { toast(err.message, "error"); }
  }
  return (
    <Modal title={`Pagar fatura ${card.name} · ${monthName(inv.month)}`} onClose={onClose}>
      <form className="form" onSubmit={pay}>
        <label className="field"><span>Pagar com</span><AccountSelect value={from} onChange={setFrom} filter={(a) => a.type !== "credit_card"} /></label>
        <div className="row2">
          <label className="field"><span>Valor</span><input value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
          <label className="field"><span>Data</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        </div>
        <div className="form-actions"><span className="spacer" /><button type="button" className="btn ghost" onClick={onClose}>Cancelar</button><button className="btn primary">Confirmar pagamento</button></div>
      </form>
    </Modal>
  );
}
