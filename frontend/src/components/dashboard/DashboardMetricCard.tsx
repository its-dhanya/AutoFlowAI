import type { LucideIcon } from "lucide-react";

type DashboardMetricCardProps = {
  label: string;
  value: string;
  detail: string;
  icon: LucideIcon;
  tone?: "violet" | "green" | "amber" | "blue";
};

function DashboardMetricCard({
  label,
  value,
  detail,
  icon: Icon,
  tone = "violet",
}: DashboardMetricCardProps) {
  return (
    <article className={`dashboard-metric dashboard-metric-${tone}`}>
      <div className="dashboard-metric-top">
        <span className="dashboard-metric-label">{label}</span>
        <span className="dashboard-metric-icon" aria-hidden="true">
          <Icon size={18} strokeWidth={1.9} />
        </span>
      </div>
      <strong className="dashboard-metric-value">{value}</strong>
      <span className="dashboard-metric-detail">{detail}</span>
    </article>
  );
}

export default DashboardMetricCard;
