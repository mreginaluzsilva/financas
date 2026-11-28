import { useState } from "react";
import { api, brl, dateFull, monthName } from "../lib.js";
import { AccountSelect, CategorySelect, Empty, useApp, useToast } from "../ui.jsx";

export default function ImportPage() {
  return (
    <div className="page">
      <header className="page-head">
        <div><h1>Importar</h1><p className="sub">Traga a planilha antiga uma vez, e depois os extratos do banco quando quiser.</p></div>
      </header>
      <Planilha />
      <Statement />
    </div>
  );
}

function Planilha() {
  const { meta, refreshMeta, bump } = useApp();
  const toast = useToast();
  const [file, setFile] = useState(null);
  const [report, setReport] = useState(null);
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  async function run(dry) {
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dry ? "1" : "0");
    form.append("replace", replace ? "1" : "0");
    setBusy(true);
    try {
      const r = await api("/import/planilha", { method: "POST", form });
      if (dry) setReport(r);
      else { setDone(r); setReport(null); toast("Planilha importada! 🎉"); refreshMeta(); bump(); }
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  }

  return (
    <section className="card">
      <div className="card-head"><h2>1 · Planilha do Google Sheets</h2>{meta.planilha_imported && <span className="badge pos">já importada</span>}</div>
      <p className="muted">No Google Sheets: <b>Arquivo → Fazer download → Microsoft Excel (.xlsx)</b>. O app lê todas as abas mensais (fixos, parcelas, gastos, entradas), cria as contas fixas e completa as parcelas futuras.</p>
      <div className="upload-row">
        <input type="file" accept=".xlsx" onChange={(e) => { setFile(e.target.files[0]); setReport(null); setDone(null); }} />
        <button className="btn" disabled={!file || busy} onClick={() => run(true)}>Analisar</button>
      </div>
      {report && (
        <div className="report">
          <table className="tx-table">
            <thead><tr><th>Mês</th><th className="num">Fixos</th><th className="num">Parcelas</th><th className="num">Gastos</th><th className="num">Entradas</th><th className="num">Total gastos</th></tr></thead>
            <tbody>{report.months.map((m) => (
              <tr key={m.month}><td className="cap">{monthName(m.month)}</td><td className="num">{m.fixed}</td><td className="num">{m.installments}</td><td className="num">{m.expenses}</td><td className="num">{m.income}</td><td className="num">{brl(m.expense_cents)}</td></tr>
            ))}</tbody>
          </table>
          {report.skipped.length > 0 && (
            <details><summary>{report.skipped.length} linha(s) que não vou importar como lançamento</summary>
              <ul className="skipped">{report.skipped.map((s, i) => <li key={i}>{s}</li>)}</ul></details>
          )}
          {report.already_imported && <label className="check"><input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />Já importei antes: apagar a importação anterior e importar de novo</label>}
          <button className="btn primary" disabled={busy || (report.already_imported && !replace)} onClick={() => run(false)}>{busy ? "Importando…" : "Importar tudo"}</button>
        </div>
      )}
      {done && (
        <div className="callout ok">
          <b>Pronto!</b> {done.installment_groups} compras parceladas ({done.projected} parcelas futuras projetadas), {done.recurring.length} contas fixas ({done.recurring.join(", ")}), {done.paid_invoices || 0} faturas antigas marcadas como pagas.
          {done.opening && <> Saldo inicial da C6 Conta: {brl(done.opening.cents)} (início de {monthName(done.opening.month)}).</>}
          <p>👉 Agora vá em <a href="#/config">Configurações</a> e use <b>“Ajustar saldo”</b> em cada conta para bater com o saldo real de hoje.</p>
          {done.skipped.length > 0 && <details><summary>Avisos ({done.skipped.length})</summary><ul className="skipped">{done.skipped.map((s, i) => <li key={i}>{s}</li>)}</ul></details>}
        </div>
      )}
    </section>
  );
}

const FIELDS = [["date", "Data"], ["description", "Descrição"], ["amount", "Valor"], ["credit", "Entrada (crédito)"], ["debit", "Saída (débito)"], ["installment", "Parcela"]];

function Statement() {
  const { meta, refreshMeta, bump } = useApp();
  const toast = useToast();
  const [account, setAccount] = useState(meta.accounts.find((a) => a.type === "checking" && !a.archived)?.id);
  const [file, setFile] = useState(null);
  const [invoice, setInvoice] = useState("");
  const [prev, setPrev] = useState(null);
  const [mapping, setMapping] = useState(null);
  const [presetName, setPresetName] = useState("");
  const [busy, setBusy] = useState(false);
  const acc = meta.accounts.find((a) => a.id === account);
  const isCard = acc?.type === "credit_card";

  async function preview(extra = {}) {
    const form = new FormData();
    form.append("file", file);
    form.append("account_id", account);
    if (isCard && invoice) form.append("invoice_month", invoice);
    if (extra.mapping) form.append("mapping", JSON.stringify(extra.mapping));
    if (extra.header_row != null) form.append("header_row", extra.header_row);
    if (extra.save_preset) form.append("save_preset", extra.save_preset);
    if (extra.preset) form.append("preset", extra.preset);
    setBusy(true);
    try {
      const r = await api("/import/statement/preview", { method: "POST", form });
      setPrev(r);
      setMapping(r.mapping || null);
      if (extra.save_preset) toast(`Modelo “${extra.save_preset}” salvo`);
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  }

  async function commit() {
    setBusy(true);
    try {
      const r = await api("/import/statement/commit", { method: "POST", body: { items: prev.items, source: prev.format === "ofx" ? "ofx" : "csv" } });
      toast(`${r.created} lançamentos importados${r.skipped ? ` · ${r.skipped} ignorados` : ""}`);
      setPrev(null); setFile(null);
      refreshMeta(); bump();
    } catch (e) { toast(e.message, "error"); } finally { setBusy(false); }
  }

  const upd = (idx, patch) => setPrev((p) => ({ ...p, items: p.items.map((it) => (it.idx === idx ? { ...it, ...patch } : it)) }));
  const included = prev?.items.filter((i) => i.include) || [];

  return (
    <section className="card">
      <div className="card-head"><h2>2 · Extrato ou fatura</h2></div>
      <ul className="how">
        <li><b>C6 conta:</b> web banking → Extrato → exportar em <b>OFX</b>.</li>
        <li><b>C6 cartão:</b> app → Cartões → Baixar fatura → <b>CSV</b> ou Excel.</li>
        <li><b>Outros bancos (Bradesco, 99Pay…):</b> qualquer OFX, CSV ou XLSX. Na primeira vez, confira quais colunas são data/descrição/valor e salve o modelo.</li>
      </ul>
      <div className="import-form">
        <label className="field"><span>De qual conta é o arquivo?</span><AccountSelect value={account} onChange={(v) => { setAccount(v); setPrev(null); }} /></label>
        {isCard && <label className="field"><span>Fatura de (mês do vencimento)</span><input type="month" value={invoice} onChange={(e) => setInvoice(e.target.value)} /><small className="muted">vazio = calcular pela data de fechamento</small></label>}
        <label className="field"><span>Arquivo</span><input type="file" accept=".ofx,.qfx,.csv,.txt,.xlsx" onChange={(e) => { setFile(e.target.files[0]); setPrev(null); }} /></label>
        <button className="btn primary" disabled={!file || !account || busy} onClick={() => preview()}>{busy ? "Lendo…" : "Ler arquivo"}</button>
      </div>

      {prev?.format === "table" && mapping && (
        <details className="mapping" open={prev.items.length === 0}>
          <summary>Colunas do arquivo {prev.items.length === 0 ? "— não entendi o arquivo, confira aqui" : "(clique para ajustar)"}</summary>
          <div className="map-grid">
            <label className="field"><span>Linha do cabeçalho</span><input type="number" min="0" value={prev.header_row} onChange={(e) => preview({ mapping, header_row: +e.target.value })} /></label>
            {FIELDS.map(([k, l]) => (
              <label className="field" key={k}><span>{l}</span>
                <select value={mapping[k] ?? ""} onChange={(e) => setMapping({ ...mapping, [k]: e.target.value === "" ? null : +e.target.value })}>
                  <option value="">—</option>
                  {prev.headers.map((h, i) => <option key={i} value={i}>{h || `coluna ${i + 1}`}</option>)}
                </select></label>
            ))}
            <label className="check"><input type="checkbox" checked={!!mapping.invert} onChange={(e) => setMapping({ ...mapping, invert: e.target.checked })} />Inverter sinal</label>
          </div>
          <div className="upload-row">
            <button className="btn" onClick={() => preview({ mapping, header_row: prev.header_row })}>Reler com essas colunas</button>
            <input placeholder="nome do modelo (ex.: Bradesco)" value={presetName} onChange={(e) => setPresetName(e.target.value)} />
            <button className="btn ghost" disabled={!presetName} onClick={() => preview({ mapping, header_row: prev.header_row, save_preset: presetName })}>Salvar modelo</button>
            {prev.presets?.length > 0 && (
              <select onChange={(e) => e.target.value && preview({ preset: e.target.value })} defaultValue="">
                <option value="">usar modelo salvo…</option>{prev.presets.map((p) => <option key={p}>{p}</option>)}
              </select>
            )}
          </div>
        </details>
      )}

      {prev && (prev.items.length === 0 ? <Empty title="Nenhum lançamento encontrado no arquivo" /> : (
        <>
          <div className="preview-summary">
            <b>{prev.items.length}</b> encontrados · <b>{included.length}</b> serão importados ·{" "}
            <span className="muted">{prev.items.filter((i) => i.duplicate_of).length} parecem já existir · {prev.items.filter((i) => i.kind === "transfer").length} transferências entre suas contas</span>
          </div>
          <div className="scroll-x">
            <table className="tx-table preview">
              <thead><tr><th></th><th>Data</th><th>Descrição</th><th>Tipo</th><th>Categoria</th><th className="num">Valor</th></tr></thead>
              <tbody>
                {prev.items.map((it) => (
                  <tr key={it.idx} className={it.include ? "" : "inactive"}>
                    <td><input type="checkbox" checked={it.include} onChange={(e) => upd(it.idx, { include: e.target.checked })} /></td>
                    <td className="nowrap muted">{dateFull(it.date)}</td>
                    <td className="desc">
                      <span>{it.description}</span>
                      {it.installment && <span className="badge">{it.installment[0]}/{it.installment[1]}</span>}
                      {it.duplicate_of && <small className="warn-text">já existe: “{it.duplicate_of.description}” em {dateFull(it.duplicate_of.date)}</small>}
                    </td>
                    <td>
                      <select value={it.kind} onChange={(e) => upd(it.idx, { kind: e.target.value, category_id: null })}>
                        <option value="expense">Gasto</option><option value="income">Entrada</option><option value="transfer">Transferência</option>
                      </select>
                      {it.kind === "transfer" && (
                        <div className="xfer">
                          <AccountSelect value={it.account_id} onChange={(v) => upd(it.idx, { account_id: v })} /> →
                          <AccountSelect value={it.to_account_id} onChange={(v) => upd(it.idx, { to_account_id: v })} allowEmpty />
                        </div>
                      )}
                    </td>
                    <td>
                      {it.kind !== "transfer" && <CategorySelect kind={it.kind} value={it.category_id} onChange={(v) => upd(it.idx, { category_id: v, confidence: 1, reason: "você escolheu" })} />}
                      {it.reason && <small className={`conf ${it.confidence >= 0.8 ? "hi" : it.confidence >= 0.5 ? "mid" : "lo"}`}>✨ {it.reason}</small>}
                    </td>
                    <td className={`num nowrap ${it.kind === "income" ? "pos" : ""}`}>{it.kind === "expense" ? "−" : ""}{brl(it.amount_cents)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="form-actions">
            <span className="muted">Faltando categoria: {included.filter((i) => i.kind !== "transfer" && !i.category_id).length}</span>
            <span className="spacer" />
            <button className="btn primary" disabled={busy || !included.length} onClick={commit}>Importar {included.length} lançamentos</button>
          </div>
        </>
      ))}
    </section>
  );
}
