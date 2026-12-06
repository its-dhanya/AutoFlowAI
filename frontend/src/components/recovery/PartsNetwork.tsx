import type { SourcingResult } from "../../types/recovery";
import { rupees } from "../../utils/ops";

type Edge = { id: string; name: string; units: number; parts: Set<string>; cost: number };

/** Which dealer lends how many parts to the home dealer under this plan. */
export default function PartsNetwork({ results, home }: { results: SourcingResult[]; home: string }) {
  const edges = new Map<string, Edge>();
  for (const r of results) {
    if (!r.feasible) continue;
    for (const l of r.lines) {
      const e = edges.get(l.dealer) ?? { id: l.dealer, name: l.dealer_name, units: 0, parts: new Set(), cost: 0 };
      e.units += l.qty;
      e.parts.add(r.part);
      e.cost += l.qty * l.unit_price + l.fee;
      edges.set(l.dealer, e);
    }
  }
  const list = [...edges.values()].sort((a, b) => b.units - a.units);
  if (!list.length) return null;

  const W = 560, H = 60 + list.length * 56, cx = 470, cy = H / 2;
  const maxU = Math.max(...list.map((e) => e.units));
  return (
    <figure className="pn">
      <figcaption>Parts network: who lends to {home}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Transfers into ${home} from ${list.length} sources`}>
        {list.map((e, i) => {
          const y = 40 + i * 56;
          const t = 2 + (e.units / maxU) * 8;
          return (
            <g key={e.id}>
              <path d={`M150 ${y} C 300 ${y}, 330 ${cy}, ${cx - 34} ${cy}`} className="pn-edge" strokeWidth={t} />
              <rect x="6" y={y - 20} width="144" height="40" rx="10" className="pn-node" />
              <text x="18" y={y - 3} className="pn-id">{e.id}</text>
              <text x="18" y={y + 13} className="pn-sub">{e.name.length > 18 ? `${e.name.slice(0, 17)}…` : e.name}</text>
              <text x="270" y={y - 8} className="pn-lbl">
                {e.parts.size} part{e.parts.size === 1 ? "" : "s"} · {rupees(e.cost)}
              </text>
            </g>
          );
        })}
        <circle cx={cx} cy={cy} r="34" className="pn-home" />
        <text x={cx} y={cy + 5} textAnchor="middle" className="pn-home-t">{home}</text>
      </svg>
    </figure>
  );
}
