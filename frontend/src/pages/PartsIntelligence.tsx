import {
  AlertTriangle,
  Boxes,
  LoaderCircle,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../services/api";
import type {
  InventoryApiItem,
  PartSearchResponse,
} from "../types/inventory";
import PartsExplorer from "../components/parts/PartsExplorer";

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

      <PartsExplorer state={inventoryState} onRetry={retryInventory} onFindSources={findSources} />

      <section className="parts-section" aria-labelledby="part-search-title">
        <div className="parts-section-heading">
          <div>
            <span className="parts-section-eyebrow">SOURCING VISIBILITY</span>
            <h2 id="part-search-title">Part / OEM search</h2>
          </div>
          {searchState.status === "success" && (
            <span className="parts-result-count">
              {formatCount(searchState.data.offers.length)} offers ·{" "}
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

            {searchState.data.offers.length === 0 &&
              searchState.data.rejected.length === 0 && (
                <div className="parts-state parts-state-empty" role="status">
                  <Boxes size={21} aria-hidden="true" />
                  <span>No sourcing offers found for this part.</span>
                </div>
              )}

            {searchState.data.offers.length > 0 && (
              <div className="parts-table-card parts-offers-card">
                <div className="parts-table-scroll">
                  <table className="parts-table parts-offers-table">
                    <thead>
                      <tr>
                        <th scope="col">Source</th>
                        <th scope="col">Part</th>
                        <th scope="col">Type</th>
                        <th scope="col">Available</th>
                        <th scope="col">Unit price</th>
                        <th scope="col">Transfer fee</th>
                        <th scope="col">ETA</th>
                        <th scope="col">Delay</th>
                        <th scope="col">Reliability</th>
                        <th scope="col">Distance</th>
                      </tr>
                    </thead>
                    <tbody>
                      {searchState.data.offers.map((offer) => (
                        <tr key={`${offer.dealer}:${offer.part}`}>
                          <td>
                            <span className="parts-cell-primary">
                              {offer.dealer_name}
                            </span>
                            <span className="parts-cell-secondary">
                              {offer.dealer}
                            </span>
                          </td>
                          <td>{offer.part}</td>
                          <td>
                            <span
                              className={
                                offer.alt
                                  ? "parts-offer-type parts-offer-alternate"
                                  : "parts-offer-type"
                              }
                            >
                              {offer.alt ? "Approved alternate" : "Requested OEM"}
                            </span>
                          </td>
                          <td>{formatCount(offer.avail)}</td>
                          <td>{formatCurrency(offer.unit_price)}</td>
                          <td>{formatCurrency(offer.fee)}</td>
                          <td>{formatCount(offer.eta)} min</td>
                          <td>{formatCount(offer.delay)} min</td>
                          <td>{formatReliability(offer.rel)}</td>
                          <td>{formatCount(offer.km)} km</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="parts-table-note">
                  Price, transfer fee, arrival time, delay, reliability and
                  distance for each source dealer.
                </p>
              </div>
            )}

            {searchState.data.rejected.length > 0 && (
              <div className="parts-rejected-list">
                <div className="parts-section-heading">
                  <div>
                    <span className="parts-section-eyebrow">
                      API REJECTIONS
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
