import { ArrowRight } from "lucide-react";
import { Link, Outlet, useLocation } from "react-router-dom";
import Header from "./Header";
import Sidebar from "./Sidebar";

const pageTitles: Record<string, string> = {
  "/": "Control Tower",
  "/repair-orders": "Repair Orders",
  "/parts-intelligence": "Parts Intelligence",
  "/recovery-center": "Recovery Center",
  "/analytics": "Analytics",
  "/assistant": "AI Assistant",
  "/demo": "Demo scenarios",
};

const flow = [
  { path: "/", label: "See the day", next: "Fix the shortages in Recovery Center" },
  { path: "/recovery-center", label: "Fix shortages", next: "Review the impact in Analytics" },
  { path: "/analytics", label: "Review impact", next: "" },
];

function AppLayout() {
  const { pathname } = useLocation();
  const step = flow.findIndex((f) => f.path === pathname);

  return (
    <div className="app-shell">
      <Sidebar />
      <div className="workspace">
        <Header title={pageTitles[pathname] ?? "Control Tower"} />
        <main className="workspace-content">
          {step >= 0 && (
            <nav className="flow-bar" aria-label="Daily workflow">
              {flow.map((f, i) => (
                <Link key={f.path} to={f.path} className={`flow-step${i === step ? " flow-on" : i < step ? " flow-done" : ""}`}>
                  <span>{i + 1}</span>{f.label}
                </Link>
              ))}
              {flow[step].next && (
                <Link className="flow-next" to={flow[step + 1].path}>
                  Next: {flow[step].next} <ArrowRight size={14} />
                </Link>
              )}
            </nav>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default AppLayout;
