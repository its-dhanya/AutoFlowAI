import {
  AlertTriangle,
  Boxes,
  LoaderCircle,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../services/api";
import type {
  InventoryApiItem,
  PartSearchResponse,
} from "../types/inventory";
import { useSearchParams } from "react-router-dom";
import PartsExplorer from "../components/parts/PartsExplorer";
import type { Demand } from "../components/parts/PartsExplorer";
import { useOperationsState } from "../hooks/useOperationsState";

const DEALER_IDS = ["D1", "D2", "D3", "D4", "D5"] as const;

type InventoryState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; items: InventoryApiItem[] };

type PartSearchState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: PartSearchResponse };

type PartSearchQuery = {
  oem: string;
  ro?: string;
};

const formatCount = (value: number) => value.toLocaleString();
const formatCurrency = (value: number) => `₹${value.toLocaleString("en-IN")}`;
const formatReliability = (value: number) => `${(value * 100).toFixed(0)}%`;

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function PartsIntelligence() {
  const [params] = useSearchParams();
  const initialPart = params.get("part");
  const { state: opsState } = useOperationsState(30000);
  const ops = opsState.data;
  const demand = useMemo(() => {
    const out: Record<string, Demand> = {};
    for (const ro of ops?.ros ?? []) {
      for (const p of ro.parts) {
        const d = (out[p.part] ??= { jobs: 0, urgent: 0, ros: [] });
        d.jobs += 1;
        if (ro.urgency === 3) d.urgent += 1;
        d.ros.push({ id: ro.id, job: ro.job, urgency: ro.urgency });
      }
    }
    return out;
  }, [ops]);
  const alternates = useMemo(() => {
    const out: Record<string, string[]> = {};
    for (const [need, cand, ok] of ops?.interchange ?? []) {
      if (ok && need !== cand) (out[need] ??= []).push(cand);
    }
    return out;
  }, [ops]);
  const [inventoryVersion, setInventoryVersion] = useState(0);
  const [inventoryState, setInventoryState] = useState<InventoryState>({
    status: "loading",
  });

  const [oemInput, setOemInput] = useState("");
  const [roInput, setRoInput] = useState("");
  const [searchQuery, setSearchQuery] = useState<PartSearchQuery | null>(null);
  const [searchVersion, setSearchVersion] = useState(0);
  const [searchState, setSearchState] = useState<PartSearchState>({
    status: "idle",
  });

  useEffect(() => {
    const controller = new AbortController();
    const targetDealers = DEALER_IDS;

    Promise.all(
      targetDealers.map((dealerId) =>
        api.getInventory(dealerId, undefined, controller.signal),
      ),
    )
      .then((responses) => {
        if (!controller.signal.aborted) {
          setInventoryState({
            status: "success",
            items: responses.flatMap((response) => response.items),
          });
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setInventoryState({
            status: "error",
            message: getErrorMessage(
              error,
              "Inventory data could not be loaded.",
            ),
          });
        }
      });

    return () => controller.abort();
  }, [inventoryVersion]);

  useEffect(() => {
    if (!searchQuery) return;
    const controller = new AbortController();

    api
      .searchParts(searchQuery.oem, searchQuery.ro, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setSearchState({ status: "success", data });
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setSearchState({
            status: "error",
            message: getErrorMessage(
              error,
              "Part offers could not be loaded.",
            ),
          });
        }
      });

    return () => controller.abort();
  }, [searchQuery, searchVersion]);

  const retryInventory = () => {
    setInventoryState({ status: "loading" });
    setInventoryVersion((version) => version + 1);
  };

  const findSources = (id: string) => {
    setOemInput(id);
    setSearchState({ status: "loading" });
    setSearchQuery({ oem: id, ro: roInput.trim() || undefined });
    setSearchVersion((version) => version + 1);
    document.getElementById("part-search-title")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const submitPartSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const query = {
      oem: oemInput.trim(),
      ro: roInput.trim() || undefined,
    };
    if (!query.oem) return;
    setSearchState({ status: "loading" });
    setSearchQuery(query);
    setSearchVersion((version) => version + 1);
  };

  const retryPartSearch = () => {
    if (!searchQuery) return;
    setSearchState({ status: "loading" });
    setSearchVersion((version) => version + 1);
  };

  return (
    <div className="parts-intelligence-page">
      <div className="parts-page-heading">
        <div>
          <span className="page-eyebrow">PARTS NETWORK</span>
          <p>Stock across your five dealers, and where a missing part can be sourced from.</p>
        </div>
      </div>

      <PartsExplorer demand={demand} alternates={alternates} initialPart={initialPart} state={inventoryState} onRetry={retryInventory} onFindSources={findSources} />

      <section className="parts-section" aria-labelledby="part-search-title">
        <div className="parts-section-heading">
          <div>
            <span className="parts-section-eyebrow">SOURCING VISIBILITY</span>
            <h2 id="part-search-title">Part / OEM search</h2>
          </div>
          {searchState.status === "success" && (
            <span className="parts-result-count">
              {formatCount(searchState.data.offers.length)}{" "}
              {searchState.data.offers.length === 1 ? "offer" : "offers"} ·{" "}
              {formatCount(searchState.data.rejected.length)} rejected
            </span>
          )}
        </div>

        <form className="parts-search-form" onSubmit={submitPartSearch}>
          <label className="parts-field">
            OEM part ID
            <span className="parts-search-input">
              <Search size={16} aria-hidden="true" />
              <input
                autoComplete="off"
                maxLength={64}
                onChange={(event) => setOemInput(event.target.value)}
                placeholder="e.g. OIL-SWI-OE"
                required
                value={oemInput}
              />
            </span>
          </label>
          <label className="parts-field">
            Repair order ID (optional)
            <input
              autoComplete="off"
              maxLength={64}
              onChange={(event) => setRoInput(event.target.value)}
              placeholder="Used for vehicle fitment checks"
              value={roInput}
            />
          </label>
          <button className="dashboard-button" type="submit">
            <Search size={15} aria-hidden="true" />
            Search offers
          </button>
        </form>

        {searchState.status === "idle" && (
          <div className="parts-state parts-state-empty" role="status">
            <Search size={21} aria-hidden="true" />
            <span>Search an OEM part ID to view live offers and rejections.</span>
          </div>
        )}

        {searchState.status === "loading" && (
          <div className="parts-state" role="status" aria-live="polite">
            <LoaderCircle
              className="dashboard-spinner"
              size={22}
              aria-hidden="true"
            />
            <span>Searching part offers…</span>
          </div>
        )}

        {searchState.status === "error" && (
          <div className="parts-state parts-state-error" role="alert">
            <AlertTriangle size={21} aria-hidden="true" />
            <div>
              <h3>Part search is unavailable</h3>
              <p>{searchState.message}</p>
            </div>
            <button
              className="dashboard-button"
              onClick={retryPartSearch}
              type="button"
            >
              <RefreshCw size={15} aria-hidden="true" />
              Retry
            </button>
          </div>
        )}

        {searchState.status === "success" && (
          <>
            <p className="parts-compatibility-note" role="status">
              {searchQuery?.ro
                ? `Repair order ${searchQuery.ro} was supplied. Offers and rejection reasons reflect the backend's vehicle fitment checks.`
                : "No repair order context was supplied. The backend may reject alternate parts when vehicle fitment cannot be verified."}
            </p>

            {searchState.data.offers.length === 0 && (
              <div className="parts-state parts-state-empty" role="status">
                <Boxes size={21} aria-hidden="true" />
                <span>
                  {searchState.data.rejected.length === 0
                    ? "No sourcing offers found for this part."
                    : "No other dealer can supply this part right now. The reasons are listed below."}
                </span>
              </div>
            )}

            {searchState.data.offers.length > 0 && (() => {
              const offers = [...searchState.data.offers].sort(
                (x, y) => x.unit_price + x.fee - (y.unit_price + y.fee) || x.eta - y.eta,
              );
              const best = offers.find((o) => o.avail > 0) ?? offers[0];
              return (
                <div className="of-grid">
                  {offers.map((o) => {
                    const isBest = o === best;
                    return (
                      <article key={`${o.dealer}:${o.part}`} className={`of-card${isBest ? " of-best" : ""}`}>
                        {isBest && <span className="of-badge">Best value</span>}
                        <header>
                          <strong>{o.dealer_name}</strong>
                          <span className="of-id">{o.dealer} · {o.part}</span>
                        </header>
                        <div className="of-price">{formatCurrency(o.unit_price + o.fee)}<small> landed</small></div>
                        <p className="of-split">{formatCurrency(o.unit_price)} part + {formatCurrency(o.fee)} transfer</p>
                        <div className="of-chips">
                          <span className={o.alt ? "of-chip of-alt" : "of-chip"}>{o.alt ? "Approved alternate" : "Requested OEM"}</span>
                          <span className={o.avail > 0 ? "of-chip of-ok" : "of-chip of-out"}>{o.avail > 0 ? `${formatCount(o.avail)} in stock` : "Out of stock"}</span>
                        </div>
                        <dl className="of-facts">
                          <div><dt>Arrives in</dt><dd>{formatCount(o.eta)} min{o.delay > 0 && <em> +{formatCount(o.delay)} delay</em>}</dd></div>
                          <div><dt>Reliability</dt><dd>{formatReliability(o.rel)}</dd></div>
                          <div><dt>Distance</dt><dd>{formatCount(o.km)} km</dd></div>
                        </dl>
                      </article>
                    );
                  })}
                </div>
              );
            })()}

            {searchState.data.rejected.length > 0 && (
              <div className="parts-rejected-list">
                <div className="parts-section-heading">
                  <div>
                    <span className="parts-section-eyebrow">
                      NOT ELIGIBLE
                    </span>
                    <h3>Rejected candidates</h3>
                  </div>
                </div>
                <ul>
                  {searchState.data.rejected.map((candidate) => (
                    <li key={`${candidate.dealer}:${candidate.part}`}>
                      <div>
                        <strong>{candidate.part}</strong>
                        <span>{candidate.dealer}</span>
                      </div>
                      <p>{candidate.reason}</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

export default PartsIntelligence;
