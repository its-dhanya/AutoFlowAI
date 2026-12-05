import {
  BarChart3,
  Boxes,
  ClipboardList,
  LayoutDashboard,
  MessageSquareText,
  PlayCircle,
  RotateCcw,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import logo from "../../assets/autoflow-logo.png";

const navigationItems = [
  { label: "Control Tower", path: "/", icon: LayoutDashboard },
  { label: "Repair Orders", path: "/repair-orders", icon: ClipboardList },
  { label: "Parts Intelligence", path: "/parts-intelligence", icon: Boxes },
  { label: "Recovery Center", path: "/recovery-center", icon: RotateCcw },
  { label: "Analytics", path: "/analytics", icon: BarChart3 },
  { label: "AI Assistant", path: "/assistant", icon: MessageSquareText },
  { label: "Demo scenarios", path: "/demo", icon: PlayCircle },
];

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="brand">
        <img className="brand-logo" src={logo} alt="" />
        <span className="brand-name">AutoFlow <strong>AI</strong></span>
      </div>

      <nav className="sidebar-nav" aria-label="Main navigation">
        <span className="nav-heading">WORKSPACE</span>
        {navigationItems.map(({ label, path, icon: Icon }) => (
          <NavLink
            key={path}
            to={path}
            end
            className={({ isActive }) =>
              `nav-link${isActive ? " active" : ""}`
            }
          >
            <Icon size={19} strokeWidth={1.8} aria-hidden="true" />
            <span>{label}</span>
          </NavLink>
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
