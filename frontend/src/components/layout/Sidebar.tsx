import {
  BarChart3,
  Boxes,
  Share2,
  ClipboardList,
  LayoutDashboard,
  MessageSquareText,
  PlayCircle,
  RotateCcw,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import logo from "../../assets/autoflow-logo.png";

const groups = [
  {
    heading: "DAILY WORKFLOW",
    items: [
      { label: "Control Tower", hint: "1 · See the day", path: "/", icon: LayoutDashboard },
      { label: "Recovery Center", hint: "2 · Fix shortages", path: "/recovery-center", icon: RotateCcw },
      { label: "Analytics", hint: "3 · Review impact", path: "/analytics", icon: BarChart3 },
    ],
  },
  {
    heading: "EXPLORE DATA",
    items: [
      { label: "Repair Orders", hint: "", path: "/repair-orders", icon: ClipboardList },
      { label: "Parts Intelligence", hint: "", path: "/parts-intelligence", icon: Boxes },
      { label: "Dealer Network", hint: "", path: "/network", icon: Share2 },
    ],
  },
  {
    heading: "ASK & DEMO",
    items: [
      { label: "AI Assistant", hint: "", path: "/assistant", icon: MessageSquareText },
      { label: "Demo scenarios", hint: "", path: "/demo", icon: PlayCircle },
    ],
  },
];

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <img className="brand-logo" src={logo} alt="" />
        <span className="brand-name">AutoFlow <strong>AI</strong></span>
      </div>

      <nav className="sidebar-nav" aria-label="Main navigation">
        {groups.map((g) => (
          <div className="nav-group" key={g.heading}>
            <span className="nav-heading">{g.heading}</span>
            {g.items.map(({ label, hint, path, icon: Icon }) => (
              <NavLink
                key={path}
                to={path}
                end
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                <Icon size={19} strokeWidth={1.8} aria-hidden="true" />
                <span className="nav-text">
                  {label}
                  {hint && <small>{hint}</small>}
                </span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <span className="status-indicator" aria-hidden="true" />
        <span>Operations workspace</span>
      </div>
    </aside>
  );
}

export default Sidebar;
