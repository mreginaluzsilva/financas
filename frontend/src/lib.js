// Chamadas à API e formatação.

export async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, headers: {} };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.body = JSON.stringify(body);
    opts.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`/api${path}`, opts);
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) throw new Error(data?.error || `Erro ${res.status}`);
  return data;
}

const fmt = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const fmtShort = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

export const brl = (cents) => fmt.format((cents || 0) / 100);
export const brlShort = (cents) => {
  const v = (cents || 0) / 100;
  if (Math.abs(v) >= 1000) return `R$ ${(v / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}k`;
  return `R$ ${fmtShort.format(v)}`;
};
export const centsToInput = (cents) => (cents == null ? "" : ((cents || 0) / 100).toFixed(2).replace(".", ","));

const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const MONTHS_SHORT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

export const monthName = (m) => `${MONTHS[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
export const monthShort = (m) => `${MONTHS_SHORT[+m.slice(5, 7) - 1]}${m.slice(2, 4) !== new Date().getFullYear().toString().slice(2) ? "/" + m.slice(2, 4) : ""}`;
export const addMonths = (m, n) => {
  const i = +m.slice(0, 4) * 12 + (+m.slice(5, 7) - 1) + n;
  return `${Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`;
};
export const dateBR = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
export const dateFull = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : "");
export const todayISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const METHODS = [
  ["pix", "Pix"],
  ["debito", "Débito"],
  ["credito", "Crédito"],
  ["boleto", "Boleto"],
  ["dinheiro", "Dinheiro"],
  ["transferencia", "Transferência"],
];

export const ACCOUNT_TYPES = {
  checking: "Conta corrente",
  savings: "Poupança / caixinha",
  credit_card: "Cartão de crédito",
  cash: "Dinheiro",
  investment: "Investimento",
};

export const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);
