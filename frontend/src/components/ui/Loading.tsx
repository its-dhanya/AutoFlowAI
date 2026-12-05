/** Shimmering placeholder bars shown while data loads. */
export function Bar({ w = "100%", h = 14 }: { w?: string | number; h?: number }) {
  return <span className="sk" style={{ width: w, height: h }} aria-hidden="true" />;
}

export function LoadingBars({ label, rows = 4 }: { label: string; rows?: number }) {
  return (
    <div className="sk-block" role="status" aria-live="polite" aria-label={label}>
      <Bar w="32%" h={18} />
      {Array.from({ length: rows }, (_, i) => (
        <Bar key={i} w={`${96 - ((i * 13) % 40)}%`} />
      ))}
      <span className="sk-label">{label}</span>
    </div>
  );
}
