import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { api } from "../../services/api";
import Header from "./Header";
import Sidebar from "./Sidebar";
import ConnectionBanner from "../ui/ConnectionBanner";
import AssistantDock from "../assistant/AssistantDock";

const pageTitles: Record<string, string> = {
  "/": "Control Tower",
  "/repair-orders": "Repair Orders",
  "/parts-intelligence": "Parts Intelligence",
  "/network": "Dealer Network",
  "/recovery-center": "Recovery Center",
  "/analytics": "Analytics",
  "/demo": "Demo scenarios",
};

const flow = [
  { path: "/", label: "See the day", next: "Next: fix shortages" },
  { path: "/recovery-center", label: "Fix shortages", next: "Next: review impact" },
  { path: "/analytics", label: "Review impact", next: "" },
];

let warmed = false;

function AppLayout() {
  // Start the first recovery plan as soon as the app opens: by the time you reach the Recovery Center it is cached.
  useEffect(() => {
    if (warmed) return;
    warmed = true;
    api.planRecovery().catch(() => { warmed = false; });
  }, []);

  const { pathname } = useLocation();
  const step = flow.findIndex((f) => f.path === pathname);

  return (
    <div className="app-shell">
      <Sidebar />
      <div className="workspace">
        <Header title={pageTitles[pathname] ?? "Control Tower"} next={step >= 0 && step < flow.length - 1 ? { label: flow[step].next, to: flow[step + 1].path } : undefined} />
        <ConnectionBanner />
        <main className="workspace-content">
          <Outlet />
        </main>
      </div>
      <AssistantDock />
    </div>
  );
}

export default AppLayout;
