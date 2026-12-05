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

function AppLayout() {
  const { pathname } = useLocation();

  return (
    <div className="app-shell">
      <Sidebar />
      <div className="workspace">
        <Header title={pageTitles[pathname] ?? "Control Tower"} />
        <main className="workspace-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default AppLayout;
