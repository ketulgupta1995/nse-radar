import type { LucideIcon } from "lucide-react";
import {
  FlaskConical,
  LayoutDashboard,
  LayoutGrid,
  Lightbulb,
  Settings as SettingsIcon,
  Wallet,
} from "lucide-react";
import type { JSX } from "react";
import Alerts from "./pages/Alerts";
import Review from "./pages/Review";
import Backtests from "./pages/Backtests";
import BatchList from "./pages/BatchList";
import BatchOverview from "./pages/BatchOverview";
import Home from "./pages/Home";
import Ideas from "./pages/Ideas";
import NewStrategy from "./pages/NewStrategy";
import MyTrades from "./pages/MyTrades";
import NotFound from "./pages/NotFound";
import Settings from "./pages/Settings";
import Markets from "./pages/Markets";
import Stock from "./pages/Stock";
import ModelPortfolio from "./components/strategies/ModelPortfolio";
import { inStrategies } from "./components/strategies/StrategyShell";
import StrategyDetail from "./pages/StrategyDetail";
import Strategies from "./pages/Strategies";

export interface AppRoute {
  path: string;
  label: string;
  nav: boolean;
  /** Menu icon; required for entries with nav: true. */
  icon?: LucideIcon;
  /** Position (1–4) in the phone bottom tab bar; other nav routes go in "More". */
  phoneTab?: number;
  element: JSX.Element;
}

// Add a page by adding one entry here. Nav order = array order (SPEC §19.8: six pages; Alerts is the bell icon).
export const routes: AppRoute[] = [
  { path: "/", label: "Home", nav: true, icon: LayoutDashboard, phoneTab: 1, element: <Home /> },
  { path: "/ideas", label: "Ideas", nav: true, icon: Lightbulb, phoneTab: 2, element: <Ideas /> },
  { path: "/trades", label: "My trades", nav: true, icon: Wallet, phoneTab: 3, element: <MyTrades /> },
  { path: "/markets", label: "Markets", nav: true, icon: LayoutGrid, phoneTab: 4, element: <Markets /> },
  { path: "/strategies", label: "Strategies", nav: true, icon: FlaskConical, element: <Strategies /> },
  { path: "/settings", label: "Settings", nav: true, icon: SettingsIcon, element: <Settings /> },
  { path: "/stock/:symbol", label: "Stock", nav: false, element: <Stock /> },
  { path: "/strategies/new", label: "New strategy", nav: false, element: <NewStrategy /> },
  { path: "/strategies/model", label: "Model portfolio", nav: false, element: inStrategies("model", <ModelPortfolio />) },
  // The old Backtests pages live under /strategies/backtests. Static paths outrank "/strategies/:id" and
  // "/strategies/backtests/:id" in the router, and "batch/:runId" has an extra segment.
  { path: "/strategies/backtests", label: "Backtests", nav: false, element: inStrategies("backtests", <Backtests />) },
  { path: "/strategies/backtests/new", label: "New backtest", nav: false, element: inStrategies("backtests", <Backtests />) },
  { path: "/strategies/backtests/batches", label: "Batches", nav: false, element: inStrategies("batches", <BatchList />) },
  { path: "/strategies/backtests/batch/:runId", label: "Batch", nav: false, element: inStrategies("batches", <BatchOverview />) },
  { path: "/strategies/backtests/:id", label: "Backtest", nav: false, element: inStrategies("backtests", <Backtests />) },
  { path: "/strategies/:id", label: "Strategy", nav: false, element: <StrategyDetail /> },
  { path: "/alerts", label: "Alerts", nav: false, element: <Alerts /> }, // the bell icon opens it
  { path: "/review", label: "Weekly review", nav: false, element: <Review /> }, // the Sunday alert and My trades link here
  { path: "*", label: "Not found", nav: false, element: <NotFound /> }, // keep last
];
