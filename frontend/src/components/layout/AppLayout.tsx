import { Outlet, useLocation } from "react-router-dom";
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
  { path: "/", label: "See the day", next: "Next: fix shortages" },
  { path: "/recovery-center", label: "Fix shortages", next: "Next: review impact" },
  { path: "/analytics", label: "Review impact", next: "" },
];

function AppLayout() {
  const { pathname } = useLocation();
  const step = flow.findIndex((f) => f.path === pathname);

  return (
    <div className="app-shell">
      <Sidebar />
      <div className="workspace">
        <Header title={pageTitles[pathname] ?? "Control Tower"} next={step >= 0 && step < flow.length - 1 ? { label: flow[step].next, to: flow[step + 1].path } : undefined} />
        <main className="workspace-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default AppLayout;
