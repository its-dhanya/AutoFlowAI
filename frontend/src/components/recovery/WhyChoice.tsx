import { Check, Info } from "lucide-react";
import { useState } from "react";
import type {
  FeasibleSourcingResult,
  SourcingAlternative,
  SourcingResult,
} from "../../types/recovery";
import { clock, duration, rupees } from "../../utils/ops";

const key = (lines: { dealer: string }[]) => lines.map((l) => l.dealer).sort().join("+");

/** Plain-language reasons a source was chosen, from the planner's own numbers. */
function reasons(r: FeasibleSourcingResult): string[] {
  const out: string[] = [];
  const m = r.metrics;
  const chosenKey = key(r.lines);
  const alts = r.alternatives.filter((a: SourcingAlternative) => key(a.lines.map(([dealer]) => ({ dealer }))) !== chosenKey);

  const cheaper = alts.filter((a) => a.cost < m.cost).sort((a, b) => a.cost - b.cost)[0];
  const faster = alts.filter((a) => a.max_eta < m.max_eta).sort((a, b) => a.max_eta - b.max_eta)[0];

  if (faster && faster.cost > m.cost) {
    out.push(
      `A source that arrives ${duration(m.max_eta - faster.max_eta)} sooner exists, but it costs ${rupees(faster.cost - m.cost)} more.`,
    );
  } else if (faster) {
    out.push(`Another source arrives ${duration(m.max_eta - faster.max_eta)} sooner, but scores lower overall.`);
  }
  if (cheaper) {
    const wait = cheaper.max_eta - m.max_eta;
    out.push(
      wait > 0
        ? `The cheapest option saves ${rupees(m.cost - cheaper.cost)} but arrives ${duration(wait)} later, which would delay the jobs.`
        : `A cheaper option (${rupees(cheaper.cost)}) scores lower on reliability or timing.`,
    );
  }
  if (!faster && !cheaper) {
    out.push(
      alts.length === 0
        ? "It was the only eligible source for this part."
        : "It is both the cheapest and the fastest eligible source.",
    );
  }
  out.push(`Reliability ${Math.round(m.min_rel * 100)}%.`);
  return out;
}

function Card({ r }: { r: FeasibleSourcingResult }) {
  const [open, setOpen] = useState(false);
  const rejected = r.rejected.filter((x) => !x.reason.startsWith("Compatible and in stock"));
  const why = reasons(r);
  return (
    <article className="why-card">
      <header>
        <strong>{r.part}</strong>
        <span className="why-for">
          {r.alloc.length} job{r.alloc.length === 1 ? "" : "s"} unblocked
        </span>
      </header>
      <ul className="why-sources">
        {r.lines.map((l, i) => (
          <li key={`${l.dealer}-${l.part}-${i}`}>
            <Check size={14} aria-hidden="true" />
            <span>
              <b>{l.dealer} · {l.dealer_name}</b>
              {l.part !== r.part && <i className="why-alt">alt {l.part}</i>}
              <em>{l.qty} × {rupees(l.unit_price)} + {rupees(l.fee)} transfer = {rupees(l.qty * l.unit_price + l.fee)}</em>
            </span>
            <span className="why-when">arrives {clock(l.eta)}{l.delay ? ` (+${l.delay} min delay)` : ""}</span>
          </li>
        ))}
      </ul>
      <div className="why-label"><Info size={13} aria-hidden="true" /> Why this source</div>
      <ul className="why-reasons">
        {why.map((t) => <li key={t}>{t}</li>)}
      </ul>
      {rejected.length > 0 && (
        <>
          <button type="button" className="why-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            {open ? "Hide" : "Show"} {rejected.length} ruled out
          </button>
          {open && (
            <ul className="why-rejected">
              {rejected.map((x) => (
                <li key={`${x.dealer}-${x.part}`}><b>{x.dealer} · {x.part}</b> {x.reason}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </article>
  );
}

export default function WhyChoice({ results }: { results: SourcingResult[] }) {
  const [all, setAll] = useState(false);
  const feasible = results.filter((r): r is FeasibleSourcingResult => r.feasible);
  const blocked = results.filter((r) => !r.feasible);
  if (!feasible.length && !blocked.length) return null;
  const shown = all ? feasible : feasible.slice(0, 4);
  return (
    <div className="why">
      <div className="why-grid">
        {shown.map((r) => <Card key={r.part} r={r} />)}
      </div>
      {feasible.length > 4 && (
        <button type="button" className="why-more" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer parts" : `Show all ${feasible.length} parts`}
        </button>
      )}
      {blocked.length > 0 && (
        <div className="why-blocked">
          <strong>No source found ({blocked.length})</strong>
          <ul>
            {blocked.map((r) => (
              <li key={r.part}><b>{r.part}</b> {!r.feasible && r.reason}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
