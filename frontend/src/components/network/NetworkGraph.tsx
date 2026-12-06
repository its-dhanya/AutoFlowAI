import { useMemo } from "react";
import type { NetworkResponse } from "../../types/network";

type Node = { id: string; name: string; x: number; y: number; blocked: number; orders: number; short: number; hub: boolean };
type Edge = { from: string; to: string; units: number; parts: number };

const W = 680, H = 440, CX = W / 2, CY = H / 2 + 6, R = 158;

/** Who could fill whose shortage, drawn as a graph: dealers on a ring, the warehouse in the middle. */
function build(d: NetworkResponse) {
  const nodes: Node[] = d.dealers.map((x, i) => {
    const a = (-90 + (360 / d.dealers.length) * i) * (Math.PI / 180);
    return { id: x.id, name: x.name, x: CX + R * Math.cos(a), y: CY + R * Math.sin(a), blocked: x.blocked, orders: x.orders, short: x.short_parts, hub: false };
  });
  const names = new Map<string, string>();
  const edges = new Map<string, Edge>();
  for (const p of d.parts) {
    const spare = new Map(p.donors.map((x) => [x.dealer, x.spare]));
    p.donors.forEach((x) => names.set(x.dealer, x.name));
    for (const r of [...p.recipients].sort((a, b) => b.short - a.short)) {
      let need = r.short;
      for (const [donor, left] of [...spare.entries()].sort((a, b) => b[1] - a[1])) {
        if (need <= 0) break;
        const give = Math.min(need, left);
        if (give <= 0) continue;
        spare.set(donor, left - give);
        need -= give;
        const key = `${donor}>${r.dealer}`;
        const e = edges.get(key) ?? { from: donor, to: r.dealer, units: 0, parts: 0 };
        e.units += give;
        e.parts += 1;
        edges.set(key, e);
      }
    }
  }
  // Any donor that is not a dealer on the ring (the warehouse) sits in the middle.
  for (const e of edges.values()) {
    for (const id of [e.from, e.to]) {
      if (!nodes.some((n) => n.id === id)) {
        nodes.push({ id, name: names.get(id) ?? id, x: CX, y: CY, blocked: 0, orders: 0, short: 0, hub: true });
      }
    }
  }
  return { nodes, edges: [...edges.values()] };
}

type Props = { data: NetworkResponse; active: string | null; onPick: (id: string | null) => void };

export default function NetworkGraph({ data, active, onPick }: Props) {
  const { nodes, edges } = useMemo(() => build(data), [data]);
  const by = new Map(nodes.map((n) => [n.id, n]));
  const maxU = Math.max(1, ...edges.map((e) => e.units));
  const share = (n: Node) => (n.orders ? n.blocked / n.orders : 0);
  const color = (n: Node) => (n.hub ? "#5b4ce6" : `hsl(${Math.round(120 - 120 * Math.min(1, share(n) / 0.3))} 70% 48%)`);
  const touches = (e: Edge) => !active || e.from === active || e.to === active;

  const info = active ? by.get(active) : null;
  const gives = edges.filter((e) => e.from === active);
  const gets = edges.filter((e) => e.to === active);

  return (
    <div className="ng">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Which dealers can supply which" onClick={() => onPick(null)}>
        <defs>
          <marker id="ng-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#7c6cf5" />
          </marker>
        </defs>
        {edges.map((e) => {
          const a = by.get(e.from)!, b = by.get(e.to)!;
          const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
          const off = e.from < e.to ? 18 : -18;                       // keep A>B and B>A apart
          const mx = (a.x + b.x) / 2 - (dy / len) * off, my = (a.y + b.y) / 2 + (dx / len) * off;
          const sx = a.x + (dx / len) * 30, sy = a.y + (dy / len) * 30, ex = b.x - (dx / len) * 34, ey = b.y - (dy / len) * 34;
          return (
            <path
              key={`${e.from}>${e.to}`}
              d={`M${sx} ${sy} Q${mx} ${my} ${ex} ${ey}`}
              className={`ng-edge${touches(e) ? "" : " ng-dim"}`}
              strokeWidth={1.5 + (e.units / maxU) * 6}
              markerEnd="url(#ng-arrow)"
            >
              <title>{`${e.from} can fill ${e.units} unit${e.units === 1 ? "" : "s"} of ${e.parts} part${e.parts === 1 ? "" : "s"} for ${e.to}`}</title>
            </path>
          );
        })}
        {nodes.map((n) => {
          const r = n.hub ? 30 : 24 + Math.min(10, n.blocked / 3);
          return (
            <g key={n.id} className={`ng-node${active && active !== n.id ? " ng-dim" : ""}`} onClick={(ev) => { ev.stopPropagation(); onPick(active === n.id ? null : n.id); }} tabIndex={0} role="button" aria-label={`${n.id} ${n.name}`} onKeyDown={(ev) => ev.key === "Enter" && onPick(active === n.id ? null : n.id)}>
              <circle cx={n.x} cy={n.y} r={r + 6} className={`ng-halo${active === n.id ? " ng-halo-on" : ""}`} />
              <circle cx={n.x} cy={n.y} r={r} fill={color(n)} className="ng-dot" />
              <text x={n.x} y={n.y + 5} textAnchor="middle" className="ng-id">{n.id}</text>
              <text x={n.x} y={n.y + r + 18} textAnchor="middle" className="ng-sub">{n.hub ? n.name : `${n.blocked} blocked`}</text>
            </g>
          );
        })}
      </svg>

      <aside className="ng-side" aria-live="polite">
        {!info && (
          <>
            <strong>Click a dealer</strong>
            <p className="rc-muted">Arrows point from the dealer holding spare stock to the dealer that is short. Thicker arrows move more units. Node colour shows how many of a dealer’s jobs are blocked (green is few, red is many).</p>
          </>
        )}
        {info && (
          <>
            <strong>{info.id} · {info.name}</strong>
            {!info.hub && <span className="rc-muted">{info.blocked} of {info.orders} jobs blocked · {info.short} short parts</span>}
            <div className="ng-list">
              <small>Can fill for others</small>
              {gives.length === 0 ? <span className="rc-muted">Nothing: no spare stock another dealer needs.</span> : gives.map((e) => <span key={e.to} className="nw-chip nw-chip-spare">→ {e.to} <b>{e.units}</b> unit{e.units === 1 ? "" : "s"} · {e.parts} part{e.parts === 1 ? "" : "s"}</span>)}
            </div>
            {!info.hub && (
              <div className="ng-list">
                <small>Could receive from</small>
                {gets.length === 0 ? <span className="rc-muted">No other dealer has spare stock for its shortages.</span> : gets.map((e) => <span key={e.from} className="nw-chip nw-chip-need">{e.from} → <b>{e.units}</b> unit{e.units === 1 ? "" : "s"} · {e.parts} part{e.parts === 1 ? "" : "s"}</span>)}
              </div>
            )}
          </>
        )}
      </aside>
    </div>
  );
}
