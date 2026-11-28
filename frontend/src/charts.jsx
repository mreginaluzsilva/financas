// Gráficos em SVG puro (sem bibliotecas).
import { useEffect, useRef, useState } from "react";

/** Mede a largura real do container para o SVG não "esticar" o texto. */
function useWidth(initial = 640) {
  const ref = useRef(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}
import { brl, brlShort, monthShort } from "./lib.js";

function niceMax(v) {
  if (v <= 0) return 100;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

function Tooltip({ tip }) {
  if (!tip) return null;
  return (
    <div className="chart-tip" style={{ left: tip.x, top: tip.y }}>
      {tip.title && <b>{tip.title}</b>}
      {tip.lines.map((l, i) => (
        <div key={i}>
          {l.color && <i style={{ background: l.color }} />}
          {l.label}: <b>{l.value}</b>
        </div>
      ))}
    </div>
  );
}

/** Barras agrupadas por mês: [{month, series: {a: cents, b: cents}}] */
export function BarChart({ data, series, height = 220, onSelect, selected }) {
  const [tip, setTip] = useState(null);
  const [ref, W] = useWidth();
  const H = height, padL = 54, padB = 26, padT = 10;
  const max = niceMax(Math.max(10000, ...data.flatMap((d) => series.map((s) => d[s.key] || 0))));
  const iw = W - padL - 8, ih = H - padB - padT;
  const gw = iw / Math.max(1, data.length);
  const bw = Math.min(22, (gw * 0.7) / series.length);
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  return (
    <div className="chart" ref={ref} onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img">
        {ticks.map((t) => {
          const y = padT + ih - t * ih;
          return (
            <g key={t}>
              <line x1={padL} x2={W - 8} y1={y} y2={y} className="grid" />
              <text x={padL - 6} y={y + 4} textAnchor="end" className="axis">{brlShort(max * t)}</text>
            </g>
          );
        })}
        {data.map((d, i) => {
          const x0 = padL + i * gw + (gw - bw * series.length - (series.length - 1) * 3) / 2;
          return (
            <g key={d.month} className={`bar-group ${selected === d.month ? "sel" : ""}`}
               onClick={() => onSelect?.(d.month)}
               onMouseMove={(e) => {
                 const r = e.currentTarget.ownerSVGElement.getBoundingClientRect();
                 setTip({ x: e.clientX - r.left + 12, y: e.clientY - r.top - 10, title: monthShort(d.month),
                   lines: series.map((s) => ({ label: s.label, value: brl(d[s.key]), color: s.color })) });
               }}>
              <rect x={padL + i * gw} y={padT} width={gw} height={ih} className="hover-zone" />
              {series.map((s, j) => {
                const h = ((d[s.key] || 0) / max) * ih;
                return <rect key={s.key} x={x0 + j * (bw + 3)} y={padT + ih - h} width={bw} height={Math.max(0, h)} rx="3" fill={s.color} />;
              })}
              <text x={padL + i * gw + gw / 2} y={H - 8} textAnchor="middle" className="axis">{monthShort(d.month)}</text>
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
      <div className="legend">{series.map((s) => <span key={s.key}><i style={{ background: s.color }} />{s.label}</span>)}</div>
    </div>
  );
}

/** Rosca: [{name, color, value}] */
export function Donut({ data, size = 190, center }) {
  const [hover, setHover] = useState(null);
  const total = data.reduce((a, d) => a + d.value, 0) || 1;
  const r = 70, R = 92, cx = 100, cy = 100;
  let acc = 0;
  const arcs = data.map((d) => {
    const a0 = (acc / total) * Math.PI * 2 - Math.PI / 2;
    acc += d.value;
    const a1 = (acc / total) * Math.PI * 2 - Math.PI / 2;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const p = (rad, ang) => [cx + rad * Math.cos(ang), cy + rad * Math.sin(ang)];
    const [x0, y0] = p(R, a0), [x1, y1] = p(R, a1), [x2, y2] = p(r, a1), [x3, y3] = p(r, a0);
    const path = data.length === 1
      ? `M ${cx} ${cy - R} A ${R} ${R} 0 1 1 ${cx - 0.01} ${cy - R} L ${cx - 0.01} ${cy - r} A ${r} ${r} 0 1 0 ${cx} ${cy - r} Z`
      : `M ${x0} ${y0} A ${R} ${R} 0 ${large} 1 ${x1} ${y1} L ${x2} ${y2} A ${r} ${r} 0 ${large} 0 ${x3} ${y3} Z`;
    return { ...d, path };
  });
  const h = hover != null ? data[hover] : null;
  return (
    <svg viewBox="0 0 200 200" width={size} height={size} className="donut">
      {arcs.map((a, i) => (
        <path key={a.name} d={a.path} fill={a.color} opacity={hover == null || hover === i ? 1 : 0.35}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
      ))}
      <text x="100" y="94" textAnchor="middle" className="donut-label">{h ? h.name.slice(0, 18) : center?.label}</text>
      <text x="100" y="116" textAnchor="middle" className="donut-value">{h ? brl(h.value) : center?.value}</text>
    </svg>
  );
}

/** Linhas: series = [{label, color, points: [{x, y}] }], x categórico */
export function LineChart({ labels, series, height = 200, formatX = (x) => x, dashedFrom }) {
  const [tip, setTip] = useState(null);
  const [ref, W] = useWidth();
  const H = height, padL = 58, padB = 24, padT = 10;
  const iw = W - padL - 10, ih = H - padB - padT;
  const vals = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v != null);
  const max = niceMax(Math.max(10000, ...vals));
  const min = Math.min(0, ...vals);
  const span = max - min || 1;
  const X = (i) => padL + (labels.length <= 1 ? iw / 2 : (i / (labels.length - 1)) * iw);
  const Y = (v) => padT + ih - ((v - min) / span) * ih;
  const step = Math.ceil(labels.length / Math.max(3, Math.floor(W / 70)));
  return (
    <div className="chart" ref={ref} onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`}
           onMouseMove={(e) => {
             const r = e.currentTarget.getBoundingClientRect();
             const px = ((e.clientX - r.left) / r.width) * W;
             const i = Math.max(0, Math.min(labels.length - 1, Math.round(((px - padL) / iw) * (labels.length - 1))));
             setTip({ i, x: e.clientX - r.left + 12, y: e.clientY - r.top - 10, title: formatX(labels[i]),
               lines: series.filter((s) => s.points[i]?.y != null).map((s) => ({ label: s.label, value: brl(s.points[i].y), color: s.color })) });
           }}>
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - 10} y1={padT + ih - t * ih} y2={padT + ih - t * ih} className="grid" />
            <text x={padL - 6} y={padT + ih - t * ih + 4} textAnchor="end" className="axis">{brlShort(min + span * t)}</text>
          </g>
        ))}
        {labels.map((l, i) => (i % step === 0 || i === labels.length - 1) && (
          <text key={i} x={X(i)} y={H - 6} textAnchor="middle" className="axis">{formatX(l)}</text>
        ))}
        {series.map((s) => {
          const pts = s.points.map((p, i) => (p.y == null ? null : [X(i), Y(p.y)])).filter(Boolean);
          const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
          return (
            <g key={s.label}>
              {s.fill && pts.length > 1 && (
                <path d={`${d} L${pts[pts.length - 1][0]},${Y(Math.max(min, 0))} L${pts[0][0]},${Y(Math.max(min, 0))} Z`} fill={s.color} opacity="0.12" />
              )}
              <path d={d} fill="none" stroke={s.color} strokeWidth="2.5" strokeDasharray={s.dashed ? "6 5" : undefined} strokeLinejoin="round" />
            </g>
          );
        })}
        {dashedFrom != null && <line x1={X(dashedFrom)} x2={X(dashedFrom)} y1={padT} y2={padT + ih} className="today-line" />}
        {tip && <line x1={X(tip.i)} x2={X(tip.i)} y1={padT} y2={padT + ih} className="cursor" />}
        {tip && series.map((s) => s.points[tip.i]?.y != null && (
          <circle key={s.label} cx={X(tip.i)} cy={Y(s.points[tip.i].y)} r="4" fill={s.color} stroke="var(--card)" strokeWidth="2" />
        ))}
      </svg>
      <Tooltip tip={tip} />
      {series.length > 1 && <div className="legend">{series.map((s) => <span key={s.label}><i style={{ background: s.color }} />{s.label}</span>)}</div>}
    </div>
  );
}

/** Barra de progresso com marcação de orçamento */
export function Progress({ value, max, color = "var(--accent)", over = "var(--danger)" }) {
  const p = max ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="progress">
      <div style={{ width: `${p}%`, background: max && value > max ? over : color }} />
    </div>
  );
}
