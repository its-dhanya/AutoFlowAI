import type { RepairOrder } from "../../types/repairOrders";
import type { Schedule } from "../../types/scheduling";
import type { Bay, Technician } from "../../types/technicians";
import { clock } from "../../utils/ops";

type Props = {
  schedule: Schedule;
  ros: RepairOrder[];
  techs: Record<string, Technician>;
  bays: Record<string, Bay>;
  dayEnd: number;
  /** Repair orders to outline (e.g. changed by a replan). */
  highlight?: Set<string>;
};

function offWindows(t: Technician, dayEnd: number): [number, number][] {
  const end = Math.min(t.end, t.available_until ?? t.end);
  const shifts = (t.shifts ?? [[t.start, end]]).map(
    ([a, b]) => [a, Math.min(b, end)] as [number, number],
  );
  const off: [number, number][] = [];
  let cursor = 0;
  for (const [a, b] of [...shifts].sort((x, y) => x[0] - y[0])) {
    if (a > cursor) off.push([cursor, a]);
    cursor = Math.max(cursor, b);
  }
  if (cursor < dayEnd) off.push([cursor, dayEnd]);
  return off;
}

function ScheduleGantt({ schedule, ros, techs, bays, dayEnd, highlight }: Props) {
  const byId = new Map(ros.map((r) => [r.id, r]));
  const hours = Array.from({ length: Math.floor(dayEnd / 60) + 1 }, (_, i) => i * 60);
  const pct = (m: number) => `${(Math.max(0, Math.min(m, dayEnd)) / dayEnd) * 100}%`;
  const width = (a: number, b: number) =>
    `${((Math.min(b, dayEnd) - Math.max(a, 0)) / dayEnd) * 100}%`;
  return (
    <div className="gantt-scroll">
    <div className="gantt" role="table" aria-label="Technician schedule">
      <div className="gantt-row gantt-axis" role="row">
        <div className="gantt-label" role="columnheader">Technician</div>
        <div className="gantt-track" role="columnheader">
          {hours.map((h) => (
            <span key={h} className="gantt-hour" style={{ left: pct(h) }}>
              {clock(h)}
            </span>
          ))}
        </div>
      </div>
      {Object.entries(techs).map(([tid, t]) => {
        const jobs = Object.entries(schedule).filter(
          ([, s]) => !s.deferred && s.tech === tid && s.start !== null && s.end !== null,
        );
        return (
          <div className="gantt-row" role="row" key={tid}>
            <div className="gantt-label" role="cell">
              <strong>{t.name}</strong>
              <span>{t.skills.join(" · ")}</span>
            </div>
            <div className="gantt-track" role="cell">
              {hours.map((h) => (
                <span key={h} className="gantt-grid" style={{ left: pct(h) }} />
              ))}
              {offWindows(t, dayEnd).map(([a, b]) => (
                <span
                  key={`off-${a}`}
                  className="gantt-off"
                  style={{ left: pct(a), width: width(a, b) }}
                  title={`Off shift ${clock(a)}–${clock(b)}`}
                />
              ))}
              {jobs.map(([id, s]) => {
                const ro = byId.get(id);
                const start = s.start as number;
                const end = s.end as number;
                return (
                  <span
                    key={id}
                    className={[
                      "gantt-bar",
                      `gantt-u${ro?.urgency ?? 1}`,
                      s.late ? "gantt-late" : "",
                      highlight?.has(id) ? "gantt-changed" : "",
                    ].join(" ")}
                    style={{ left: pct(start), width: width(start, end) }}
                    title={`${id} · ${ro?.job ?? ""}\n${clock(start)}–${clock(end)} · ${
                      s.bay ? bays[s.bay]?.name ?? s.bay : ""
                    }\nPromised ${clock(ro?.promised)}${s.late ? ` · ${s.late} min late` : ""}`}
                  >
                    <b>{id.replace(/^RO-U0*/, "")}</b>
                    <span>{ro?.job}</span>
                  </span>
                );
              })}
            </div>
          </div>
        );
      })}
      <div className="gantt-legend">
        <span><i className="gantt-u3" /> Urgency 3</span>
        <span><i className="gantt-u2" /> Urgency 2</span>
        <span><i className="gantt-u1" /> Urgency 1</span>
        <span><i className="gantt-late-key" /> Finishes late</span>
        <span><i className="gantt-off-key" /> Off shift</span>
      </div>
    </div>
    </div>
  );
}

export default ScheduleGantt;
