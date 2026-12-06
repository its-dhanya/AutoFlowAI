import { LayoutGrid, List, Search, Truck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { InventoryApiItem } from "../../types/inventory";
import { LoadingBars } from "../ui/Loading";

const DEALERS = ["D1", "D2", "D3", "D4", "D5"];
const PAGE = 12;
const rupees = (v: number) => `₹${v.toLocaleString("en-IN")}`;

type Part = {
  id: string;
  name: string;
  price: number;
  by: Record<string, InventoryApiItem>;
  total: number;
  reorder: number;
  state: "out" | "low" | "ok";
};
type Filter = "all" | "low" | "out";

function group(items: InventoryApiItem[]): Part[] {
  const m = new Map<string, Part>();
  for (const it of items) {
    const p = m.get(it.part_id) ?? { id: it.part_id, name: it.part_name, price: it.unit_price_inr, by: {}, total: 0, reorder: 0, state: "ok" as const };
    p.by[it.location_id] = it;
    p.total += it.available;
    p.reorder += it.reorder_point;
    m.set(it.part_id, p);
  }
  return [...m.values()]
    .map((p) => ({ ...p, state: p.total === 0 ? ("out" as const) : p.total <= p.reorder ? ("low" as const) : ("ok" as const) }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

const category = (p: Part) => p.name.split(" - ")[0];
const tone = (it?: InventoryApiItem) => (!it ? "none" : it.available === 0 ? "out" : it.available <= it.reorder_point ? "low" : "ok");

export type Demand = { jobs: number; urgent: number; ros: { id: string; job: string; urgency: number }[] };

type Props = {
  /** Open repair orders that need each part (from today's floor). */
  demand?: Record<string, Demand>;
  /** Approved interchange: part id -> alternates that can replace it. */
  alternates?: Record<string, string[]>;
  initialPart?: string | null;
  state: { status: "loading" } | { status: "error"; message: string } | { status: "success"; items: InventoryApiItem[] };
  onRetry: () => void;
  onFindSources: (partId: string) => void;
};

function PartsExplorer({ state, onRetry, onFindSources, demand = {}, alternates = {}, initialPart = null }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState(initialPart ?? "");
  const [selectedId, setSelectedId] = useState<string | null>(initialPart);
  const [view, setView] = useState<"list" | "map">("list");
  const [focus, setFocus] = useState<string | null>(null); // dealer whose short parts to show
  const [shown, setShown] = useState(PAGE);
  const [cat, setCat] = useState("all");

  const parts = useMemo(() => (state.status === "success" ? group(state.items) : []), [state]);
  const counts = useMemo(
    () => ({ all: parts.length, low: parts.filter((p) => p.state === "low").length, out: parts.filter((p) => p.state === "out").length }),
    [parts],
  );
  const cats = useMemo(() => {
    const m = new Map<string, number>();
    parts.forEach((p) => m.set(category(p), (m.get(category(p)) ?? 0) + 1));
    return [...m.entries()].sort((x, y) => x[0].localeCompare(y[0]));
  }, [parts]);
  const list = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return parts.filter(
      (p) => (filter === "all" || p.state === filter) && (!focus || tone(p.by[focus]) === "out" || tone(p.by[focus]) === "low") && (cat === "all" || category(p) === cat) && (!needle || p.id.toLowerCase().includes(needle) || p.name.toLowerCase().includes(needle)),
    );
  }, [parts, filter, q, cat, focus]);
  const dealerStats = useMemo(() => {
    const out: Record<string, { out: number; low: number; ok: number }> = {};
    for (const d of DEALERS) out[d] = { out: 0, low: 0, ok: 0 };
    for (const p of parts) for (const d of DEALERS) {
      const t = tone(p.by[d]);
      if (t !== "none") out[d][t] += 1;
    }
    return out;
  }, [parts]);
  /** Category x dealer: how many parts are out / low / ok. */
  const grid = useMemo(() => {
    const m = new Map<string, Record<string, { out: number; low: number; ok: number }>>();
    for (const p of parts) {
      const row = m.get(category(p)) ?? Object.fromEntries(DEALERS.map((d) => [d, { out: 0, low: 0, ok: 0 }]));
      for (const d of DEALERS) {
        const t = tone(p.by[d]);
        if (t !== "none") row[d][t] += 1;
      }
      m.set(category(p), row);
    }
    const bad = (r: Record<string, { out: number; low: number; ok: number }>) => DEALERS.reduce((n, d) => n + r[d].out * 2 + r[d].low, 0);
    return [...m.entries()].sort((x, y) => bad(y[1]) - bad(x[1]));
  }, [parts]);
  const drill = (c: string, d: string) => {
    setCat(c);
    setFocus(d);
    setFilter("all");
    setQ("");
    setShown(PAGE);
    setView("list");
  };
  const selected = parts.find((p) => p.id === selectedId) ?? list[0] ?? null;

  if (state.status === "loading") return <LoadingBars label="Loading stock across dealers…" rows={6} />;
  if (state.status === "error")
    return (
      <div className="px-empty" role="alert">
        <strong>Stock couldn’t be loaded</strong>
        <span>{state.message}</span>
        <button className="dashboard-button" type="button" onClick={onRetry}>Retry</button>
      </div>
    );

  const pick = (f: Filter) => { setFilter(f); setShown(PAGE); };

  return (
    <section className={`px${view === "map" ? " px-map-view" : ""}`}>
      <div className="px-head">
        <div>
          <span className="page-eyebrow">STOCK</span>
          <h2>Parts across your dealers</h2>
        </div>
      <div className="px-viewbar" role="group" aria-label="View">
        <button type="button" className={`px-view${view === "list" ? " px-view-on" : ""}`} onClick={() => setView("list")}><List size={14} aria-hidden="true" /> List</button>
        <button type="button" className={`px-view${view === "map" ? " px-view-on" : ""}`} onClick={() => setView("map")}><LayoutGrid size={14} aria-hidden="true" /> Heatmap by dealer</button>
      </div>
        <label className="px-search">
          <Search size={16} aria-hidden="true" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setShown(PAGE); }} placeholder="Search a part name or ID" />
        </label>
      </div>

      <div className="px-pills" role="tablist" aria-label="Stock level">
        {([["all", "All parts"], ["low", "Running low"], ["out", "Out across the network"]] as const).map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={filter === k} className={`px-pill px-pill-${k}${filter === k ? " px-pill-on" : ""}`} onClick={() => pick(k)}>
            {label} <b>{counts[k]}</b>
          </button>
        ))}
      </div>

      <div className="px-cats" role="tablist" aria-label="Part category">
        <button type="button" role="tab" aria-selected={cat === "all"} className={`px-cat${cat === "all" ? " px-cat-on" : ""}`} onClick={() => { setCat("all"); setShown(PAGE); }}>Every category</button>
        {cats.map(([c, n]) => (
          <button key={c} type="button" role="tab" aria-selected={cat === c} className={`px-cat${cat === c ? " px-cat-on" : ""}`} onClick={() => { setCat(c); setShown(PAGE); }}>
            {c} <span>{n}</span>
          </button>
        ))}
      </div>

      {focus && (
        <div className="hg-focus">
          Showing parts {focus} is out of or low on{cat !== "all" ? ` in ${cat}` : ""}.
          <button type="button" onClick={() => { setFocus(null); setCat("all"); }}>Clear</button>
        </div>
      )}

      <p className="rc-muted px-legend">
        Each row shows units available at every dealer: <i className="px-dot px-dot-ok"><span>D1</span>5</i> in stock <i className="px-dot px-dot-low"><span>D2</span>1</i> low <i className="px-dot px-dot-out"><span>D3</span>0</i> out. Click a part for details.
      </p>

      <div className="px-body">
        {view === "map" ? (
          <div className="px-map-wrap">
            <div className="hm-cards">
              {DEALERS.map((d) => {
                const st = dealerStats[d];
                const n = Math.max(1, st.out + st.low + st.ok);
                return (
                  <div key={d} className="hm-card">
                    <strong>{d}</strong>
                    <span className="hm-stack" aria-hidden="true">
                      <i className="hm-s-out" style={{ width: `${(st.out / n) * 100}%` }} />
                      <i className="hm-s-low" style={{ width: `${(st.low / n) * 100}%` }} />
                      <i className="hm-s-ok" style={{ width: `${(st.ok / n) * 100}%` }} />
                    </span>
                    <small><b className="hm-t-out">{st.out}</b> out · <b className="hm-t-low">{st.low}</b> low · {st.ok} ok</small>
                  </div>
                );
              })}
            </div>
            <div className="hg" role="table" aria-label="Where stock is short, by category and dealer">
              <div className="hg-row hg-head" role="row">
                <span role="columnheader">Category</span>
                {DEALERS.map((d) => <span key={d} role="columnheader">{d}</span>)}
              </div>
              {grid.map(([c, row]) => (
                <div key={c} className="hg-row" role="row">
                  <span className="hg-name">{c}</span>
                  {DEALERS.map((d) => {
                    const x = row[d];
                    const n = x.out + x.low + x.ok;
                    const share = n ? (x.out + x.low) / n : 0;
                    const t = !n ? "none" : share >= 0.5 ? "out" : share >= 0.25 ? "low" : "ok";
                    return (
                      <button key={d} type="button" role="cell" disabled={!x.out && !x.low} className={`hg-cell hg-${t}`} title={`${d} · ${c}: ${x.out} out, ${x.low} low, ${x.ok} healthy`} onClick={() => drill(c, d)}>
                        {n ? <><b>{x.out + x.low}</b><small>of {n}</small></> : "–"}
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
            <p className="rc-muted px-legend">
              Each cell is the number of parts a dealer is out of or low on, out of the parts it stocks in that category. <i className="hm-key hm-out" /> half or more short <i className="hm-key hm-low" /> a quarter or more <i className="hm-key hm-ok" /> mostly healthy. Click a cell to list those parts.
            </p>
          </div>
        ) : (
        <div className="px-list" role="listbox" aria-label="Parts">
          {list.length === 0 && <div className="px-empty"><strong>No parts match</strong><span>Try a different search or filter.</span></div>}
          {list.slice(0, shown).map((p) => (
            <button key={p.id} type="button" role="option" aria-selected={selected?.id === p.id} className={`px-row${selected?.id === p.id ? " px-row-on" : ""}`} onClick={() => setSelectedId(p.id)}>
              <span className="px-row-main">
                <strong>{p.name}</strong>
                <small>{p.id}{demand[p.id] && <em className="px-need"> · {demand[p.id].jobs} job{demand[p.id].jobs === 1 ? "" : "s"} need it</em>}</small>
              </span>
              <span className="px-dots" aria-label="Stock by dealer">
                {DEALERS.map((d) => (
                  <i key={d} className={`px-dot px-dot-${tone(p.by[d])}`} title={`${d}: ${p.by[d]?.available ?? "no record"}`}><span>{d}</span>{p.by[d]?.available ?? "–"}</i>
                ))}
              </span>
              <span className={`px-total px-total-${p.state}`}>{p.total}<small>{p.state === "out" ? "out" : p.state === "low" ? "low" : "in stock"}</small></span>
            </button>
          ))}
          {list.length > shown && (
            <button type="button" className="px-more" onClick={() => setShown((n) => n + PAGE)}>Show more ({list.length - shown} left)</button>
          )}
        </div>
        )}

        {selected && (
          <aside className="px-detail" aria-label={`Part details for ${selected.id}`}>
            <span className="page-eyebrow">PART DETAILS</span>
            <h3>{selected.name}</h3>
            <p className="rc-muted">{selected.id} · {rupees(selected.price)} each</p>
            <div className={`px-big px-total-${selected.state}`}>{selected.total}<small> available across the network</small></div>
            <div className="px-bars">
              {DEALERS.map((d) => {
                const it = selected.by[d];
                const max = Math.max(1, ...DEALERS.map((x) => selected.by[x]?.on_hand ?? 0));
                return (
                  <div key={d} className="px-bar-row">
                    <span className="px-bar-name">{d}</span>
                    <span className="px-bar-track"><span className={`px-bar-fill px-bar-${tone(it)}`} style={{ width: `${it ? (it.available / max) * 100 : 0}%` }} /></span>
                    <span className="px-bar-val">{it ? it.available : "—"}</span>
                  </div>
                );
              })}
            </div>
            <p className="rc-muted px-fine">
              Available = on hand − reserved − damaged. Reorder point per dealer: {DEALERS.map((d) => selected.by[d]?.reorder_point ?? "–").join(" · ")}.
            </p>
            {demand[selected.id] && (
              <div className="px-extra">
                <span className="repair-order-detail-label">JOBS THAT NEED IT ({demand[selected.id].jobs})</span>
                <ul>
                  {demand[selected.id].ros.slice(0, 5).map((r) => (
                    <li key={r.id}>
                      <Link to={`/repair-orders?q=${encodeURIComponent(r.id)}`}>{r.id}</Link>
                      <span>{r.job}</span>
                      <b className={`px-u px-u-${r.urgency}`}>U{r.urgency}</b>
                    </li>
                  ))}
                </ul>
                {demand[selected.id].ros.length > 5 && <small className="rc-muted">and {demand[selected.id].ros.length - 5} more</small>}
              </div>
            )}
            {(alternates[selected.id] ?? []).length > 0 && (
              <div className="px-extra">
                <span className="repair-order-detail-label">APPROVED ALTERNATES</span>
                <ul>
                  {(alternates[selected.id] ?? []).map((id) => {
                    const alt = parts.find((x) => x.id === id);
                    return (
                      <li key={id}>
                        <button type="button" className="px-link" onClick={() => { setSelectedId(id); setQ(id); setShown(PAGE); }}>{id}</button>
                        <span>{alt ? alt.name : "not stocked in the network"}</span>
                        <b className={`px-u px-t-${alt?.state ?? "out"}`}>{alt ? `${alt.total} avail.` : "0"}</b>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            <button className="rc-primary" type="button" onClick={() => onFindSources(selected.id)}>
              <Truck size={15} aria-hidden="true" /> Find sources &amp; offers
            </button>
          </aside>
        )}
      </div>
    </section>
  );
}

export default PartsExplorer;
