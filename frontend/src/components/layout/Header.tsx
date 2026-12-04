import { Bell, MapPin } from "lucide-react";

type HeaderProps = {
  title: string;
};

function Header({ title }: HeaderProps) {
  return (
    <header className="workspace-header">
      <div className="header-title">
        <span className="header-eyebrow">AUTOMOTIVE OPERATIONS</span>
        <h1>{title}</h1>
      </div>

      <div className="header-actions">
        <div className="workshop-context">
          <MapPin size={17} strokeWidth={1.8} aria-hidden="true" />
          <div>
            <span className="context-label">WORKSPACE</span>
            <span className="context-name">Main Workshop</span>
          </div>
        </div>
        <button className="notification-button" type="button" aria-label="Notifications">
          <Bell size={19} strokeWidth={1.8} aria-hidden="true" />
          <span className="notification-dot" aria-hidden="true" />
        </button>
      </div>
    </header>
  );
}

export default Header;
