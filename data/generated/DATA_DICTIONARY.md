# AutoFlowAI dataset: data dictionary

Regenerate (deterministic, seed 7): `.venv/bin/python -I data/tools/generate_dataset.py`
Load into the app: `from data.tools.load_dataset import load, scheduler_inputs`.
Counts and checks are in `metadata.json`. Time unit: minutes since 08:00 on the day; the workday is 0-600.

## What is real and what is generated
| Part | Source |
|---|---|
| Weekday arrival pattern, job-duration spread, reason-for-repair mix (-> urgency), how often and how long parts delays run | **Real**: Cincinnati fleet work orders, Light Car Shop, 2016-2022, public domain (`data/reference/cincinnati_calibration.json`, 26,534 orders) |
| Job types, skills, bay types, base labour times | Our catalogue; durations are **modelled** (no open labour-time data exists) |
| Dealers, technicians, bays, vehicles, parts, fitment, interchange, inventory, orders, disruptions, history | **Generated**, calibrated as above |

Duration check: generated median 1.25 h vs real shop 1.4 h; 75th percentile 2.0 h vs 2.75 h. The real shop has a long tail
(multi-day jobs, 99th percentile 30 h) that a single-shift scheduler does not model, so ours is capped near 5 h.

## Design (as agreed by the team)
5 dealers (D1 is home) + central warehouse WH. 100 common parts stocked by every dealer; dealer-specific parts 50/50/45/30/25
(D1..D5); 353 distinct parts; 853 inventory rows (5 dealers: 150/150/145/130/125; WH: common + 53 special-order parts).
Technicians per dealer 15/12/12/10/10, bays 10/8/8/6/6. Regional skew: each dealer's customers lean to different car models,
and a dealer-specific part is held by the dealer whose customers use it most.

## Tables (data/generated/*.csv)
| Table | Rows | Key columns |
|---|---|---|
| dealers | 6 | dealer_id, name, type (dealer/warehouse), x_km, y_km |
| transfer_matrix | 30 | from_id, to_id, km, eta_min, fee_inr, reliability (D1 rows = demo's calibrated figures) |
| technicians | 59 | tech_id, dealer_id, skills (pipe-separated), level_1to3, shift_start_min, shift_end_min |
| bays | 38 | bay_id, dealer_id, bay_type (lift/general/alignment) |
| vehicles | 2000 | vehicle_id, make, model, year, mileage_km, home_dealer_id |
| parts | 353 | part_id, name, category, variant (OE/AM), unit_price_inr, scope (common/unique/special_order), unique_to_dealer |
| part_fitment | 363 | part_id, make, model, year_from, year_to |
| interchange | 176 | part_a (OE), part_b (aftermarket), oem_approved (80% approved) |
| dealer_inventory | 853 | location_id, part_id, on_hand, reserved, damaged, reorder_point, scope |
| repair_orders | 1616 | ro_id, dealer_id, vehicle_id, job, skill, duration_min, bay_types, urgency_1to3, reason, day_index, date, arrival_min, promised_min |
| ro_parts | ~1.6K | ro_id, part_id, qty |
| disruptions | ~190 | disruption_id, period (history/upcoming), dealer_id, type (tech_absent/bay_down/part_delayed), target_id (tech, bay or repair order), part_id (part_delayed only), day_index, start_min, duration_min, cause, surprise (1 = unannounced, good for live demo injection; announced absences are applied by `scheduler_inputs`) |
| history_orders | ~9.8K | past 60 working days: planned vs actual duration, promised vs completed, late_min, delay_cause (none/part_unavailable/technician_unavailable/bay_unavailable/rework), delay_min, disruption_id |

Upcoming window: 10 working days from Mon 2026-12-08 (`day_index` 0-9). History: the 60 working days before it (negative `day_index` in disruptions).

## Knobs (top of generate_dataset.py)
`DEALERS` (volume, techs, bays), `UNIQUE_PER_DEALER`, `N_COMMON`, `WORK_DAYS`, `HISTORY_DAYS`, `stock_days` in `main()` (stock depth;
30 gives ~21% of upcoming orders that cannot be served from local stock, which is what exercises the sourcing recovery).
