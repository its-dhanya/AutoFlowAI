import { AlertTriangle, ArrowRight, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import NetworkGraph from "../components/network/NetworkGraph";
import type { PlannedTransfer } from "../components/network/NetworkGraph";
import { useOperationsState } from "../hooks/useOperationsState";
import { LoadingBars } from "../components/ui/Loading";
import { api } from "../services/api";
import type { NetworkResponse, NetworkStatus } from "../types/network";

const STATUS: Record<NetworkStatus, { label: string; tip: string }> = {
  no_supply: { label: "No spare stock", tip: "No dealer or warehouse has spare stock of this exact part." },
  contested: { label: "Dealers compete", tip: "Several dealers need it and there is not enough spare stock for all." },
  partial: { label: "Partly covered", tip: "There is some spare stock, but not enough for the whole shortage." },
  covered: { label: "Can be covered", tip: "Other dealers hold enough spare stock to fill the shortage." },
};

type State = { status: "loading" } | { status: "error"; message: string } | { status: "ok"; data: NetworkResponse };

function Network() {
  const [state, setState] = useState<State>({ status: "loading" });
  const [filter, setFilter] = useState<NetworkStatus | "all">("all");
  const [version, setVersion] = useState(0);
  const [focus, setFocus] = useState<string | null>(null);
  const { state: ops } = useOperationsState(20000);
  const planned = useMemo<PlannedTransfer[] | null>(() => {
    const o = ops.data;
    if (!o?.approved) return null;
    const home = o.source?.dealer ?? o.home;
    const m = new Map<string, PlannedTransfer>();
    for (const r of o.approved.sourcing) {
      if (!r.feasible) continue;
      for (const l of r.lines) {
        const t = m.get(l.dealer) ?? { from: l.dealer, fromName: l.dealer_name, to: home, units: 0, parts: 0, eta: 0 };
        t.units += l.qty;
        t.parts += 1;
        t.eta = Math.max(t.eta, l.eta);
        m.set(l.dealer, t);
      }
    }
    return [...m.values()];
  }, [ops.data]);

  useEffect(() => {
    const c = new AbortController();
    api.getNetwork(c.signal)
      .then((data) => !c.signal.aborted && setState({ status: "ok", data }))
      .catch((e: unknown) => !c.signal.aborted && setState({ status: "error", message: e instanceof Error ? e.message : "Network data could not be loaded." }));
    return () => c.abort();
  }, [version]);

  const data = state.status === "ok" ? state.data : null;
  const list = useMemo(() => (data ? data.parts.filter((p) => (filter === "all" || p.status === filter) && (!focus || p.recipients.some((r) => r.dealer === focus) || p.donors.some((x) => x.dealer === focus))) : []), [data, filter, focus]);

  if (state.status === "loading") return <section className="dashboard-state"><LoadingBars label="Reading every dealer’s stock and orders…" rows={5} /></section>;
  if (state.status === "error") {
    return (
      <section className="dashboard-state dashboard-state-error" role="alert">
        <AlertTriangle size={22} aria-hidden="true" />
        <div><h2>Network view is unavailable</h2><p>{state.message}</p></div>
        <button className="dashboard-button" type="button" onClick={() => { setState({ status: "loading" }); setVersion((v) => v + 1); }}>
          <RefreshCw size={15} aria-hidden="true" /> Retry
        </button>
      </section>
    );
  }
  const d = state.data;
  const worst = Math.max(1, ...d.dealers.map((x) => x.blocked));
  const sourced = d.totals.covered;

  return (
    <div className="nw">
      <div className="parts-page-heading">
        <div>
          <span className="page-eyebrow">DEALER NETWORK · {d.date ?? `day ${d.day}`}</span>
          <p>Every dealer at once: who is short of parts, who has spare stock, and where dealers compete for it.</p>
        </div>
      </div>

      <div className="nw-kpis">
        <div><strong>{d.totals.blocked}</strong><span>jobs blocked across the network</span></div>
        <div><strong>{d.totals.parts}</strong><span>parts short at one or more dealers</span></div>
        <div className="nw-good"><strong>{sourced}</strong><span>can be filled from other dealers’ spare stock</span></div>
        <div className="nw-bad"><strong>{d.totals.no_supply + d.totals.contested + d.totals.partial}</strong><span>cannot be fully filled from stock</span></div>
      </div>

      <section className="dashboard-panel">
        <div className="dashboard-panel-heading"><div><span className="dashboard-panel-eyebrow">NETWORK MAP</span><h2>Who can supply whom</h2></div></div>
        <NetworkGraph data={d} active={focus} onPick={setFocus} planned={planned} />
      </section>

      <section className="dashboard-panel">
        <div className="dashboard-panel-heading"><div><span className="dashboard-panel-eyebrow">BY DEALER</span><h2>Where the jobs are stuck</h2></div></div>
        <div className="nw-dealers">
          {d.dealers.map((x) => (
            <div key={x.id} className="nw-dealer">
              <strong>{x.id}</strong><small>{x.name}</small>
              <div className="nw-bar"><i style={{ width: `${(x.blocked / worst) * 100}%` }} /></div>
              <span><b>{x.blocked}</b> of {x.orders} jobs blocked</span>
              <small>{x.short_parts} short part{x.short_parts === 1 ? "" : "s"}</small>
            </div>
          ))}
        </div>
        <p className="rc-muted">A job is blocked when the dealer’s own stock cannot cover its parts. The Recovery Center plans the sourcing for one dealer at a time; this page shows the whole network so you can see where dealers draw on the same stock.</p>
      </section>

      <section className="dashboard-panel">
        <div className="dashboard-panel-heading">
          <div><span className="dashboard-panel-eyebrow">SUPPLY AND DEMAND</span><h2>Shortages and who can fill them</h2></div>
        </div>
        {focus && <div className="hg-focus">Showing parts that involve {focus}. <button type="button" onClick={() => setFocus(null)}>Clear</button></div>}
        <div className="px-pills" role="tablist" aria-label="Filter">
          {(["all", "no_supply", "contested", "partial", "covered"] as const).map((k) => (
            <button key={k} type="button" role="tab" aria-selected={filter === k} className={`px-pill${filter === k ? " px-pill-on" : ""}`} onClick={() => setFilter(k)} title={k === "all" ? "" : STATUS[k].tip}>
              {k === "all" ? "All parts" : STATUS[k].label} <b>{k === "all" ? d.totals.parts : d.totals[k]}</b>
            </button>
          ))}
        </div>
        <div className="nw-list">
          {list.length === 0 && <div className="px-empty"><strong>Nothing in this group</strong></div>}
          {list.map((p) => (
            <article key={p.part} className={`nw-part nw-${p.status}`}>
              <header>
                <div><strong>{p.name}</strong><small>{p.part}</small></div>
                <span className={`nw-pill nw-pill-${p.status}`} title={STATUS[p.status].tip}>{STATUS[p.status].label}</span>
              </header>
              <div className="nw-flow">
                <div className="nw-side">
                  <small>Needs {p.need}</small>
                  {p.recipients.map((r) => <span key={r.dealer} className="nw-chip nw-chip-need">{r.dealer} <b>−{r.short}</b></span>)}
                </div>
                <ArrowRight size={18} aria-hidden="true" className="nw-arrow" />
                <div className="nw-side">
                  <small>{p.donors.length ? `Spare ${p.spare}` : "No spare stock"}</small>
                  {p.donors.map((x) => <span key={x.dealer} className="nw-chip nw-chip-spare" title={x.name}>{x.dealer} <b>+{x.spare}</b></span>)}
                </div>
              </div>
            </article>
          ))}
        </div>
        <p className="rc-muted">Spare stock is what a dealer holds above its own orders for the day. Approved alternate parts are not counted here; the Recovery Center does consider them. <Link to="/recovery-center">Open the Recovery Center</Link> to plan the sourcing.</p>
      </section>
    </div>
  );
}

export default Network;
