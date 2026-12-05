import { useState } from "react";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { getToken } from "./api";
import { DashboardPage } from "./pages/DashboardPage";
import { DiscoverPage } from "./pages/DiscoverPage";
import { HistoryComparePage } from "./pages/HistoryComparePage";
import { LoginProfilePage } from "./pages/LoginProfilePage";
import { ValidatePage } from "./pages/ValidatePage";

export function App() {
  const [, setTick] = useState(0);
  const signedIn = Boolean(getToken());

  return (
    <BrowserRouter>
      <nav>
        <strong>Idea Validator</strong>
        <NavLink to="/">Login &amp; Profile</NavLink>
        <NavLink to="/validate">Validate</NavLink>
        <NavLink to="/discover">Discover</NavLink>
        <NavLink to="/history">History &amp; Compare</NavLink>
        <NavLink to="/dashboard">Dashboard</NavLink>
        <span className="spacer" />
        <span>{signedIn ? localStorage.getItem("iv_email") || "Signed in" : "Guest"}</span>
      </nav>
      <div className="container">
        <Routes>
          <Route path="/" element={<LoginProfilePage onAuthChange={() => setTick((t) => t + 1)} />} />
          <Route path="/validate" element={<ValidatePage />} />
          <Route path="/discover" element={<DiscoverPage />} />
          <Route path="/history" element={<HistoryComparePage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
        </Routes>
      </div>
    </BrowserRouter>
  );
}
export default App;
