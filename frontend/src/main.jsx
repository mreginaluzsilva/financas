import { createRoot } from "react-dom/client";
import { useCallback, useEffect, useState } from "react";
import { api } from "./lib.js";
import { AppCtx, ToastHost, TxForm } from "./ui.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Transactions from "./pages/Transactions.jsx";
import Cards from "./pages/Cards.jsx";
import Fixed from "./pages/Fixed.jsx";
import Goals from "./pages/Goals.jsx";
import Investments from "./pages/Investments.jsx";
import Year from "./pages/Year.jsx";
import ImportPage from "./pages/Import.jsx";
import Settings from "./pages/Settings.jsx";

const PAGES = [
  ["painel", "Painel", "◐", Dashboard],
  ["lancamentos", "Lançamentos", "≡", Transactions],
  ["cartoes", "Cartões", "▭", Cards],
  ["fixos", "Fixos e parcelas", "↻", Fixed],
  ["metas", "Metas", "◎", Goals],
  ["investimentos", "Investimentos", "↗", Investments],
  ["anual", "Panorama anual", "▦", Year],
  ["importar", "Importar", "⇪", ImportPage],
  ["config", "Configurações", "⚙", Settings],
];

function useHashRoute() {
  const read = () => {
    const [page, query] = location.hash.replace(/^#\/?/, "").split("?");
    return { page: page || "painel", params: new URLSearchParams(query || "") };
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const f = () => setRoute(read());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return route;
}

function App() {
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState(null);
  const [month, setMonthState] = useState(() => sessionStorage.getItem("month") || null);
  const [txForm, setTxForm] = useState(null);
  const [version, setVersion] = useState(0);
  const [navOpen, setNavOpen] = useState(false);
  const route = useHashRoute();

  const refreshMeta = useCallback(async () => {
    try {
      const m = await api("/meta");
      setMeta(m);
      setMonthState((cur) => cur || m.current_month);
    } catch (e) {
      setError(e.message);
    }
  }, []);
  useEffect(() => { refreshMeta(); }, [refreshMeta]);

  const setMonth = (m) => {
    sessionStorage.setItem("month", m);
    setMonthState(m);
  };
  const bump = () => setVersion((v) => v + 1);
  const openTx = (initial = {}) => setTxForm(initial);

  useEffect(() => {
    const k = (e) => {
      if (e.target.matches("input,textarea,select") || e.metaKey || e.ctrlKey) return;
      if (e.key === "n" || e.key === "N") { e.preventDefault(); openTx(); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  if (error) return <div className="boot">Não consegui falar com o servidor: {error}</div>;
  if (!meta || !month) return <div className="boot"><div className="spinner" /></div>;

  const current = PAGES.find((p) => p[0] === route.page) || PAGES[0];
  const Page = current[3];
  const toggleTheme = () => {
    const dark = document.documentElement.dataset.theme !== "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "";
    try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) {}
  };

  return (
    <AppCtx.Provider value={{ meta, refreshMeta, month, setMonth, openTx, version, bump, params: route.params }}>
      <div className={`layout ${navOpen ? "nav-open" : ""}`}>
        <aside className="sidebar">
          <div className="brand"><span>💸</span> Finanças</div>
          <nav>
            {PAGES.map(([id, label, icon]) => (
              <a key={id} href={`#/${id}`} className={current[0] === id ? "active" : ""} onClick={() => setNavOpen(false)}>
                <span className="nav-icon">{icon}</span>{label}
              </a>
            ))}
          </nav>
          <button className="btn primary new-btn" onClick={() => openTx()}>＋ Novo lançamento <kbd>N</kbd></button>
          <button className="theme-btn" onClick={toggleTheme}>◑ Tema claro/escuro</button>
        </aside>
        <main>
          <button className="icon-btn menu-btn" onClick={() => setNavOpen(!navOpen)} aria-label="Menu">☰</button>
          <Page key={current[0]} />
        </main>
        <button className="fab" onClick={() => openTx()} aria-label="Novo lançamento">＋</button>
      </div>
      {txForm && <TxForm initial={txForm} onClose={() => setTxForm(null)} onSaved={bump} />}
    </AppCtx.Provider>
  );
}

createRoot(document.getElementById("root")).render(<ToastHost><App /></ToastHost>);
