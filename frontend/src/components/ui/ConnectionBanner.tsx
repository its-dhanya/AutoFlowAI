import { useEffect, useState } from "react";

/** Shown while the app is retrying a request because the server or database is briefly unavailable. */
export default function ConnectionBanner() {
  const [retrying, setRetrying] = useState(false);
  useEffect(() => {
    const on = (e: Event) => setRetrying(Boolean((e as CustomEvent<boolean>).detail));
    window.addEventListener("api-retry", on);
    return () => window.removeEventListener("api-retry", on);
  }, []);
  if (!retrying) return null;
  return (
    <div className="conn-banner" role="status" aria-live="polite">
      <span className="conn-dot" aria-hidden="true" />
      Reconnecting to the server… your data is safe, retrying automatically.
    </div>
  );
}
