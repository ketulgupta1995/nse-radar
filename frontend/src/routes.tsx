import type { LucideIcon } from "lucide-react";
import {
  Bell,
  Database,
  FlaskConical,
  LayoutDashboard,
  LayoutGrid,
  Lightbulb,
  ListChecks,
  Settings as SettingsIcon,
  Wallet,
} from "lucide-react";
import type { JSX } from "react";
import Alerts from "./pages/Alerts";
import Backtests from "./pages/Backtests";
import BatchList from "./pages/BatchList";
import BatchOverview from "./pages/BatchOverview";
import Home from "./pages/Home";
import Ideas from "./pages/Ideas";
import NewStrategy from "./pages/NewStrategy";
import MyTrades from "./pages/MyTrades";
import NotFound from "./pages/NotFound";
import Jobs from "./pages/Jobs";
import Settings from "./pages/Settings";
import Markets from "./pages/Markets";
import Sources from "./pages/Sources";
import Stock from "./pages/Stock";
import ModelPortfolio from "./components/strategies/ModelPortfolio";
import { inStrategies } from "./components/strategies/StrategyShell";
import StrategyDetail from "./pages/StrategyDetail";
import Strategies from "./pages/Strategies";

export interface AppRoute {
  path: string;
  label: string;
  nav: boolean;
  /** Sidebar section and icon; required for entries with nav: true. */
  group?: NavGroup;
  icon?: LucideIcon;
  /** Position (1–4) in the phone bottom tab bar; other nav routes go in "More". */
  phoneTab?: number;
  element: JSX.Element;
}

export type NavGroup = "Research" | "Money" | "Validate" | "System";
export const NAV_GROUPS: NavGroup[] = ["Research", "Money", "Validate", "System"];

// Add a page by adding one entry here. Nav order = array order.
export const routes: AppRoute[] = [
  { path: "/", label: "Home", nav: true, group: "Research", icon: LayoutDashboard, phoneTab: 1, element: <Home /> },
  { path: "/trades", label: "My trades", nav: true, group: "Money", icon: Wallet, phoneTab: 3, element: <MyTrades /> },
  { path: "/markets", label: "Markets", nav: true, group: "Research", icon: LayoutGrid, element: <Markets /> },
  { path: "/stock/:symbol", label: "Stock", nav: false, element: <Stock /> },
  { path: "/ideas", label: "Ideas", nav: true, group: "Research", icon: Lightbulb, phoneTab: 2, element: <Ideas /> },
  { path: "/strategies", label: "Strategies", nav: true, group: "Validate", icon: FlaskConical, element: <Strategies /> },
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
  { path: "/jobs", label: "Jobs", nav: true, group: "System", icon: ListChecks, element: <Jobs /> },
  { path: "/sources", label: "Sources", nav: true, group: "System", icon: Database, element: <Sources /> },
  { path: "/alerts", label: "Alerts", nav: true, group: "Money", icon: Bell, element: <Alerts /> },
  { path: "/settings", label: "Settings", nav: true, group: "System", icon: SettingsIcon, element: <Settings /> },
  { path: "*", label: "Not found", nav: false, element: <NotFound /> }, // keep last
];
