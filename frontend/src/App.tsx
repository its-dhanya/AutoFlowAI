import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./App.css";
import "./recovery.css";
import "./theme.css";
import AppLayout from "./components/layout/AppLayout";
import Analytics from "./pages/Analytics";
import Assistant from "./pages/Assistant";
import Scenarios from "./pages/Scenarios";
import ControlTower from "./pages/ControlTower";
import PartsIntelligence from "./pages/PartsIntelligence";
import Network from "./pages/Network";
import RecoveryCenter from "./pages/RecoveryCenter";
import RepairOrders from "./pages/RepairOrders";

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<ControlTower />} />
          <Route path="/repair-orders" element={<RepairOrders />} />
          <Route path="/network" element={<Network />} />
          <Route path="/parts-intelligence" element={<PartsIntelligence />} />
          <Route path="/recovery-center" element={<RecoveryCenter />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/assistant" element={<Assistant />} />
          <Route path="/demo" element={<Scenarios />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
