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

const DEALER_IDS = ["D1", "D2", "D3", "D4", "D5"] as const;
const INVENTORY_PAGE_SIZE = 20;
type DealerFilter = "all" | (typeof DEALER_IDS)[number];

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
  const [dealerFilter, setDealerFilter] = useState<DealerFilter>("all");
  const [partIdInput, setPartIdInput] = useState("");
  const [partId, setPartId] = useState("");
  const [inventoryPage, setInventoryPage] = useState(1);
  const [selectedInventoryKey, setSelectedInventoryKey] = useState<
    string | null
  >(null);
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
    const targetDealers =
      dealerFilter === "all" ? DEALER_IDS : [dealerFilter];

    Promise.all(
      targetDealers.map((dealerId) =>
        api.getInventory(dealerId, partId || undefined, controller.signal),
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
  }, [dealerFilter, partId, inventoryVersion]);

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

  const inventoryItems =
    inventoryState.status === "success" ? inventoryState.items : [];
  const selectedInventory =
    inventoryItems.find(
      (item) =>
        `${item.location_id}:${item.part_id}` === selectedInventoryKey,
    ) ??
    inventoryItems[0] ??
    null;
  const inventoryPageCount = Math.ceil(
    inventoryItems.length / INVENTORY_PAGE_SIZE,
  );
  const visibleInventoryItems = inventoryItems.slice(
    (inventoryPage - 1) * INVENTORY_PAGE_SIZE,
    inventoryPage * INVENTORY_PAGE_SIZE,
  );
  const firstInventoryRow =
    inventoryItems.length === 0
      ? 0
      : (inventoryPage - 1) * INVENTORY_PAGE_SIZE + 1;
  const lastInventoryRow = Math.min(
    inventoryPage * INVENTORY_PAGE_SIZE,
    inventoryItems.length,
  );

  const retryInventory = () => {
    setInventoryState({ status: "loading" });
    setInventoryPage(1);
    setSelectedInventoryKey(null);
    setInventoryVersion((version) => version + 1);
  };

  const applyPartFilter = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setInventoryState({ status: "loading" });
    setSelectedInventoryKey(null);
    setInventoryPage(1);
    setPartId(partIdInput.trim());
    setInventoryVersion((version) => version + 1);
  };

  const handleDealerChange = (value: DealerFilter) => {
    setDealerFilter(value);
    setSelectedInventoryKey(null);
    setInventoryPage(1);
    setInventoryState({ status: "loading" });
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
          <p>Live dealer inventory and transfer offers from the API.</p>
        </div>
      </div>

      <section className="parts-section" aria-labelledby="inventory-title">
        <div className="parts-section-heading">
          <div>
            <span className="parts-section-eyebrow">INVENTORY</span>
            <h2 id="inventory-title">Dealer stock</h2>
          </div>
          {inventoryState.status === "success" && (
            <span className="parts-result-count">
              {formatCount(inventoryItems.length)} inventory rows
            </span>
          )}
        </div>

        <div className="parts-inventory-filters">
          <label className="parts-field">
            Dealer
            <select
              onChange={(event) =>
                handleDealerChange(event.target.value as DealerFilter)
              }
              value={dealerFilter}
            >
              <option value="all">All five dealers</option>
              {DEALER_IDS.map((dealerId) => (
                <option key={dealerId} value={dealerId}>
                  {dealerId}
                </option>
              ))}
            </select>
          </label>

          <form className="parts-part-filter" onSubmit={applyPartFilter}>
            <label className="parts-field">
              Part ID
              <input
                autoComplete="off"
                maxLength={64}
                onChange={(event) => setPartIdInput(event.target.value)}
                placeholder="Exact part ID"
                value={partIdInput}
              />
            </label>
            <button className="dashboard-button" type="submit">
              Apply part filter
            </button>
          </form>
        </div>

        {inventoryState.status === "loading" && (
          <div className="parts-state" role="status" aria-live="polite">
            <LoaderCircle
              className="dashboard-spinner"
              size={22}
              aria-hidden="true"
            />
            <span>Loading dealer inventory…</span>
          </div>
        )}

        {inventoryState.status === "error" && (
          <div className="parts-state parts-state-error" role="alert">
            <AlertTriangle size={21} aria-hidden="true" />
            <div>
              <h3>Inventory is unavailable</h3>
              <p>{inventoryState.message}</p>
            </div>
            <button
              className="dashboard-button"
              onClick={retryInventory}
              type="button"
            >
              <RefreshCw size={15} aria-hidden="true" />
              Retry
            </button>
          </div>
        )}

        {inventoryState.status === "success" &&
          inventoryState.items.length === 0 && (
            <div className="parts-state parts-state-empty" role="status">
              <Boxes size={22} aria-hidden="true" />
              <div>
                <h3>No inventory records found</h3>
                <p>
                  No records were returned for this dealer selection and part
                  filter.
                </p>
              </div>
              <button
                className="dashboard-button"
                onClick={retryInventory}
                type="button"
              >
                <RefreshCw size={15} aria-hidden="true" />
                Refresh
              </button>
            </div>
          )}

        {inventoryState.status === "success" &&
          inventoryState.items.length > 0 && (
            <div className="parts-inventory-layout">
              <div className="parts-table-card">
                <div className="parts-table-scroll">
                  <table className="parts-table parts-inventory-table">
                    <thead>
                      <tr>
                        <th scope="col">Dealer</th>
                        <th scope="col">Part</th>
                        <th scope="col">Available</th>
                        <th scope="col">On hand</th>
                        <th scope="col">Reserved</th>
                        <th scope="col">Damaged</th>
                        <th scope="col">Reorder point</th>
                        <th scope="col">Unit price</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleInventoryItems.map((item) => {
                        const key = `${item.location_id}:${item.part_id}`;
                        return (
                          <tr
                            className={
                              selectedInventory?.location_id ===
                                item.location_id &&
                              selectedInventory.part_id === item.part_id
                                ? "parts-row-selected"
                                : undefined
                            }
                            key={key}
                          >
                            <td>
                              <span className="parts-cell-primary">
                                {item.dealer_name}
                              </span>
                              <span className="parts-cell-secondary">
                                {item.location_id}
                              </span>
                            </td>
                            <td>
                              <button
                                aria-pressed={
                                  selectedInventory?.location_id ===
                                    item.location_id &&
                                  selectedInventory.part_id === item.part_id
                                }
                                className="parts-part-id-button"
                                onClick={() => setSelectedInventoryKey(key)}
                                type="button"
                              >
                                {item.part_id}
                              </button>
                              <span className="parts-cell-secondary">
                                {item.part_name}
                              </span>
                            </td>
                            <td className="parts-stock-available">
                              {formatCount(item.available)}
                            </td>
                            <td>{formatCount(item.on_hand)}</td>
                            <td>{formatCount(item.reserved)}</td>
                            <td>{formatCount(item.damaged)}</td>
                            <td>{formatCount(item.reorder_point)}</td>
                            <td>{formatCurrency(item.unit_price_inr)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="parts-inventory-pagination">
                  <span>
                    Showing {formatCount(firstInventoryRow)}–
                    {formatCount(lastInventoryRow)} of{" "}
                    {formatCount(inventoryItems.length)} inventory rows
                  </span>
                  {inventoryPageCount > 1 && (
                    <div>
                      <button
                        aria-label="Previous inventory page"
                        className="dashboard-button"
                        disabled={inventoryPage <= 1}
                        onClick={() =>
                          setInventoryPage((current) => current - 1)
                        }
                        type="button"
                      >
                        Previous
                      </button>
                      <span>
                        Page {inventoryPage} of {inventoryPageCount}
                      </span>
                      <button
                        aria-label="Next inventory page"
                        className="dashboard-button"
                        disabled={inventoryPage >= inventoryPageCount}
                        onClick={() =>
                          setInventoryPage((current) => current + 1)
                        }
                        type="button"
                      >
                        Next
                      </button>
                    </div>
                  )}
                </div>
                <p className="parts-table-note">
                  Choose All five dealers and filter by Part ID to compare the
                  same item across dealer records. Missing records are not
                  treated as zero stock.
                </p>
              </div>

              {selectedInventory && (
                <aside
                  className="parts-detail-card"
                  aria-label={`Part details for ${selectedInventory.part_id}`}
                >
                  <div className="parts-detail-heading">
                    <div>
                      <span className="parts-section-eyebrow">PART DETAILS</span>
                      <h3>{selectedInventory.part_name}</h3>
                      <p>{selectedInventory.part_id}</p>
                    </div>
                    <Boxes size={19} aria-hidden="true" />
                  </div>

                  <div className="parts-detail-dealer">
                    <span>Selected inventory record</span>
                    <strong>
                      {selectedInventory.dealer_name} (
                      {selectedInventory.location_id})
                    </strong>
                  </div>

                  <dl className="parts-stock-grid">
                    <div>
                      <dt>Available</dt>
                      <dd>{formatCount(selectedInventory.available)}</dd>
                    </div>
                    <div>
                      <dt>On hand</dt>
                      <dd>{formatCount(selectedInventory.on_hand)}</dd>
                    </div>
                    <div>
                      <dt>Reserved</dt>
                      <dd>{formatCount(selectedInventory.reserved)}</dd>
                    </div>
                    <div>
                      <dt>Damaged</dt>
                      <dd>{formatCount(selectedInventory.damaged)}</dd>
                    </div>
                    <div>
                      <dt>Reorder point</dt>
                      <dd>{formatCount(selectedInventory.reorder_point)}</dd>
                    </div>
                    <div>
                      <dt>Unit price</dt>
                      <dd>{formatCurrency(selectedInventory.unit_price_inr)}</dd>
                    </div>
                  </dl>

                  {dealerFilter === "all" ? (
                    <div className="parts-comparison">
                      <span className="parts-section-eyebrow">
                        AVAILABLE BY DEALER
                      </span>
                      <ul>
                        {DEALER_IDS.map((dealerId) => {
                          const record = inventoryItems.find(
                            (item) =>
                              item.location_id === dealerId &&
                              item.part_id === selectedInventory.part_id,
                          );
                          return (
                            <li key={dealerId}>
                              <span>
                                {record
                                  ? `${record.dealer_name} (${dealerId})`
                                  : dealerId}
                              </span>
                              <strong>
                                {record
                                  ? formatCount(record.available)
                                  : "No inventory record"}
                              </strong>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ) : (
                    <p className="parts-comparison-hint">
                      Select All five dealers to compare this part across the
                      dealer network.
                    </p>
                  )}
                </aside>
              )}
            </div>
          )}
      </section>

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
                  <span>No offers or rejected candidates were returned.</span>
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
                  Price, transfer fee, ETA, delay, reliability and distance are
                  shown only from fields returned by the parts-search API.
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
