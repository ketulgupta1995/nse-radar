import type { LucideIcon } from "lucide-react";
import {
  FlaskConical,
  LayoutDashboard,
  LayoutGrid,
  Lightbulb,
  Settings as SettingsIcon,
  Wallet,
} from "lucide-react";
import { Suspense, lazy, type ComponentType, type JSX } from "react";
import { Skeleton } from "./components/ui/skeleton";
import Home from "./pages/Home";
import NotFound from "./pages/NotFound";
import { inStrategies } from "./components/strategies/StrategyShell";

/** A page whose code downloads the first time it is opened (keeps the first load small on a phone). */
function page(load: () => Promise<{ default: ComponentType }>): () => JSX.Element {
  const Lazy = lazy(load);
  return function LazyPage() {
    return (
      <Suspense fallback={<PageLoading />}>
        <Lazy />
      </Suspense>
    );
  };
}

function PageLoading() {
  return (
    <div aria-label="Loading page" className="flex flex-col gap-3">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-40 w-full" />
      <Skeleton className="h-40 w-full" />
    </div>
  );
}

// Home and NotFound load with the app; every other page is its own download.
const Alerts = page(() => import("./pages/Alerts"));
const Review = page(() => import("./pages/Review"));
const Backtests = page(() => import("./pages/Backtests"));
const BatchList = page(() => import("./pages/BatchList"));
const BatchOverview = page(() => import("./pages/BatchOverview"));
const Ideas = page(() => import("./pages/Ideas"));
const NewStrategy = page(() => import("./pages/NewStrategy"));
const MyTrades = page(() => import("./pages/MyTrades"));
const OrderSlip = page(() => import("./pages/OrderSlip"));
const Settings = page(() => import("./pages/Settings"));
const Markets = page(() => import("./pages/Markets"));
const Stock = page(() => import("./pages/Stock"));
const ModelPortfolio = page(() => import("./components/strategies/ModelPortfolio"));
const StrategyDetail = page(() => import("./pages/StrategyDetail"));
const Strategies = page(() => import("./pages/Strategies"));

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
  { path: "/trades/slip/:symbol", label: "Order slip", nav: false, element: <OrderSlip /> },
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
