export interface CustomIndicatorParam {
  name: string;
  kind: "int" | "float";
  default: number;
  min?: number;
  max?: number;
  label: string;
}

export interface CustomIndicator {
  id: number;
  name: string;
  params_schema: CustomIndicatorParam[];
  explain: string;
  code: string;
  status: "pending" | "approved" | "rejected";
  created_at: string;
  approved_at: string | null;
  /** Static-check problems; empty when the code passes. */
  problems: string[];
  /** The `indicator_approve` job, only present on the approve response (the trial runs there). */
  run_id?: number;
}

/** Where the backend runs (SPEC §17.2). */
export type Runtime = "local" | "vercel" | "actions";

export interface Health {
  ok: boolean;
  time: string;
  version: string;
  runtime?: Runtime;
  schema?: "ok" | "update pending";
}

export type ScheduleKind = "interval" | "daily" | "weekly" | "manual";

export interface Schedule {
  kind: ScheduleKind;
  interval_min: number | null;
  at_time: string | null;
  weekday: number | null;
  weekdays_only: number | boolean;
  enabled: boolean;
  next_run_at: string | null;
}

export type SchedulePatch = Partial<Omit<Schedule, "next_run_at">>;

export type RunStatus = "queued" | "running" | "done" | "failed" | "cancelled" | "interrupted";

export interface RunSummary {
  id: number;
  job: string;
  trigger: string;
  status: RunStatus;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_s: number | null;
  total: number | null;
  done: number;
  ok: number;
  skipped: number;
  failed: number;
  message: string | null;
  retry_of: number | null;
}

export interface RunDetail extends RunSummary {
  items_failed: { key: string; detail: string | null }[];
}

export interface RunItem {
  key: string;
  status: "ok" | "skipped" | "failed";
  detail: string | null;
  at: string;
}

export interface LogLine {
  id: number;
  at: string;
  level: "info" | "warn" | "error";
  msg: string;
}

export interface JobInfo {
  name: string;
  title: string;
  description: string;
  group: string;
  source_enabled: boolean | null;
  schedule: Schedule;
  last_run: RunSummary | null;
  running: RunSummary | null;
}

export interface JobsResponse {
  paused: boolean;
  jobs: JobInfo[];
}

export interface SourceCapability {
  capability: string;
  mode: "by_symbol" | "by_date" | "whole";
  adjusted: boolean | null;
  jobs: string[];
}

export interface SourceInfo {
  name: string;
  label: string;
  description: string;
  homepage: string;
  enabled: boolean;
  paused_reason: string | null;
  last_ok_at: string | null;
  last_error_at: string | null;
  last_error: string | null;
  capabilities: SourceCapability[];
  secrets: Record<string, boolean>;
  stats: { ok_7d: number; failed_7d: number; not_found_7d: number };
  /** Last laptop relay run for this source (N038), or null if it never ran. */
  relay?: SourceRelay | null;
}

export interface SourceRelay {
  at: string | null;
  ok: number;
  failed: number;
  error: string | null;
}

/** source_priority setting (capability -> ordered names) plus every source that has each capability. */
export type Priority = { [capability: string]: string[] } & { capabilities?: never };
export interface PriorityResponse {
  [capability: string]: string[] | Record<string, string[]>;
  capabilities: Record<string, string[]>;
}

export interface Coverage {
  source: string;
  symbols: number;
  first_date: string | null;
  last_date: string | null;
  rows: number;
}

export interface DataHealth {
  last_trading_date: string | null;
  symbols: number;
  universe: number;
  checks_open: number;
  unparsed_actions: number;
  bars: Record<string, { symbols: number; last_date: string | null }>;
  fundamentals: Record<string, number>;
  quarters: Record<string, number>;
  news: { announcements_7d: number; news_7d: number };
}

export interface PriceCheck {
  id: number;
  symbol: string;
  date: string;
  kind: "mismatch" | "unexplained_gap" | "adjustment_jump";
  primary_source: string | null;
  other_source: string | null;
  detail: {
    suggested_factor?: number | null;
    ratio?: number;
    ex_date?: string | null;
    change_pct?: number;
    applied_factor?: number;
    open_move_pct?: number;
    close_move_pct?: number;
    /** Mismatch: the primary's raw open on the ex-date over the close before (1 = no step). */
    raw_step?: number | null;
  };
  status: "open" | "ignored" | "fixed";
}

export interface UnparsedAction {
  source: string;
  symbol: string;
  ex_date: string;
  subject: string;
}

/** Next quarterly-results board meeting (T095). */
export interface NextResults {
  date: string;
  days: number;
}

export interface Classification {
  macro: string | null;
  sector: string | null;
  industry: string | null;
  basic_industry: string | null;
  pe: number | null;
  sector_pe: number | null;
  high52: number | null;
  low52: number | null;
}

export interface SymbolInfo {
  symbol: string;
  name: string | null;
  industry: string | null;
  in_universe: boolean;
  last_date?: string | null;
  last_close?: number | null;
  change_pct?: number | null;
  bars_source?: string | null;
  series?: string | null;
  trade_for_trade?: boolean;
  in_watchlist?: boolean;
  open_position_id?: number | null;
  next_results?: NextResults | null;
  classification?: Classification | null;
}

export interface WatchItem {
  symbol: string;
  name: string | null;
  added_at: string;
  note: string | null;
  last_close: number | null;
  /** Close on the day it was added (last trading day on or before it). */
  added_close: number | null;
  strategy_id: number | null;
  strategy_name: string | null;
  strategy_style: string | null;
  plan: { entry: number; stop: number; target: number } | null;
  starred: boolean;
  stage: "watching" | "ready" | "bought" | "sold";
}

export interface Feed {
  name: string;
  url: string;
}

export interface CostModel {
  brokerage_pct: number;
  brokerage_cap_inr: number;
  stt_pct: number;
  exchange_pct: number;
  sebi_pct: number;
  stamp_buy_pct: number;
  gst_pct: number;
  dp_charge_inr: number;
  slippage_pct: number;
}

export interface Settings {
  capital_inr: number;
  risk_per_trade_pct: number;
  default_time_stop_weeks: number;
  atr_stop_multiple: number;
  signal_target_atr_multiple: number;
  verdict_zone_atr: number;
  verdict_extended_atr: number;
  position_exit_sma: number;
  trail_atr_multiple: number;
  source_priority: Record<string, string[]>;
  fundamentals_field_priority: Record<string, string[]>;
  ai_provider: string;
  ai_model: string;
  ai_timeout_s: number;
  score_weights: Record<string, number>;
  rss_feeds: Feed[];
  jobs_paused: boolean;
  alert_mode: AlertMode;
  last_visit_at: string | null;
  holdout_start: string;
  cost_model: CostModel;
}

export interface AiStatus {
  provider: string;
  available: boolean;
  detail: string;
  model: string;
  providers: { name: string; label: string }[];
}

/** POST /api/ai/requests. With the copy_prompt provider there is no job: run_id is null,
 * status is "awaiting_answer" and `prompt` is what to paste into Claude (SPEC §17.7). */
export interface AiCreated {
  id: number;
  run_id: number | null;
  status?: "awaiting_answer";
  prompt?: string;
}

/** GET /api/me (password gate, SPEC §17.5). */
export interface Me {
  auth_required: boolean;
  logged_in: boolean;
}

export interface PriceBar {
  t: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export interface CorpAction {
  ex_date: string;
  subject: string;
  factor: number | null;
  source: string;
}

export interface PriceSeries {
  symbol: string;
  source: string;
  bars: PriceBar[];
  indicators: Record<string, { t: string; v: number }[]>;
  actions: CorpAction[];
}

/** GET /prices/{sym}/relative (SPEC §23.6): the stock against Nifty 500 or its sector, rebased to 100. */
export interface RelativeLine {
  vs: "nifty500" | "sector";
  label: string;
  points: { t: string; v: number }[];
  /** Set when the line cannot be drawn, e.g. "Not enough stocks in this sector". */
  reason?: string;
}

export interface SmcZone {
  t_start: string;
  top: number;
  bottom: number;
  dir: "bull" | "bear";
}

export interface SmcRead {
  swings: { t: string; price: number; kind: "high" | "low"; label: "HH" | "HL" | "LH" | "LL" | null }[];
  events: { t: string; kind: "BOS" | "CHoCH"; dir: "up" | "down"; level: number }[];
  order_blocks: SmcZone[];
  fvgs: SmcZone[];
  sweeps: { t: string; level: number; side: "high" | "low" }[];
  trend: "up" | "down" | "range";
}

export interface StrategyTrade {
  entry_date: string;
  entry: number;
  exit_date: string;
  exit: number;
  reason: string;
  stop: number | null;
  target: number | null;
  pnl_pct: number;
  days: number;
  /** Still in the trade: exit_date/exit are the last close, pnl_pct is the result so far. */
  open?: boolean;
}

/** The entry rule fired at the last close while not in a trade: the strategy would buy at the next open. */
export interface BuySignal {
  date: string;
  close: number;
}

export interface StrategyTrades {
  preset: string;
  trades: StrategyTrade[];
  signal?: BuySignal | null;
  summary: { trades: number; win_rate: number | null; avg_pct: number | null; total_pct: number | null };
}

export interface IndicatorParam {
  name: string;
  kind: "int" | "float";
  default: number;
  min: number;
  max: number;
  label: string;
}

export interface IndicatorDef {
  name: string;
  label: string;
  explain: string;
  explain_default: string;
  params: IndicatorParam[];
  pane: "price" | "separate" | "none";
  custom: boolean;
}

export interface ChecklistQuestion {
  id: string;
  label: string;
  type: "text" | "number" | "bool" | "choice";
  required: boolean;
  must_be_true?: boolean;
  choices?: string[];
  help?: string;
}

export interface ChecklistQuestions {
  entry: ChecklistQuestion[];
  exit: ChecklistQuestion[];
}

export interface Suggest {
  last_close: number | null;
  atr14: number | null;
  suggested_stop: number | null;
  suggested_target: number | null;
  risk_per_share: number | null;
  qty: number;
  /** qty x price: the cash the trade needs (qty is capped so this stays within 20% of capital). */
  money_needed: number;
  /** qty x (price - stop): what you lose if the stop is hit. */
  money_at_risk: number;
  /** True when the 20% cap made the quantity smaller than the risk rule alone would give. */
  capped: boolean;
  capital: number;
  risk_pct: number;
  rr: number | null;
  /** The trust-ladder stage the sizing used (stage 2 risks at most ₹500). */
  stage?: number;
  next_results?: NextResults | null;
}

export interface Position {
  id: number;
  symbol: string;
  qty: number;
  entry_date: string;
  entry_price: number;
  stop: number | null;
  target: number | null;
  time_stop_date: string | null;
  status: "open" | "closed";
  exit_date: string | null;
  exit_price: number | null;
  exit_reason: string | null;
  /** The latest close: today's real price, as the broker shows it. */
  last_close: number | null;
  /** What was paid a share (buy day's prices). For an open position `entry_price`, `stop` and `target`
   * are in today's prices; after a split, bonus or demerger since the buy they differ from what was typed. */
  bought_price?: number;
  /** Today's prices / the buy day's (0.5 after a 1:2 split); 1 when nothing changed. */
  price_scale?: number;
  /** Plain-language note shown when `price_scale` is not 1. */
  price_note?: string | null;
  /** A day the price jumped with no split or bonus loaded yet: check at the broker before acting. */
  price_check?: string | null;
  pnl_inr: number | null;
  pnl_pct: number | null;
  r_multiple: number | null;
  to_stop_pct: number | null;
  to_target_pct: number | null;
  days_held: number;
  days_to_time_stop: number | null;
  next_results?: NextResults | null;
  /** A practice trade, no money at risk (SPEC §21). */
  paper?: boolean;
}

export interface GroupStats {
  n: number;
  win_rate: number;
  avg_r: number | null;
}

export interface JournalStats {
  closed: number;
  win_rate: number | null;
  avg_r: number | null;
  avg_win_pct: number | null;
  avg_loss_pct: number | null;
  thesis_right_pct: number | null;
  by_exit_reason: Record<string, GroupStats>;
  by_emotion: Record<string, GroupStats>;
}

export interface ChecklistRecord {
  id: number;
  kind: "entry" | "exit";
  symbol: string;
  answers: Record<string, string | number | boolean>;
  ai_review: string | null;
  created_at: string;
}

export interface FundField {
  field: string;
  label: string;
  explain: string;
  unit: string;
  numeric: boolean;
}

export interface QuarterRow {
  source: string;
  symbol: string;
  period_end: string;
  consolidated: number;
  revenue: number | null;
  net_profit: number | null;
  eps: number | null;
  parse_error: string | null;
}

export interface TableData {
  periods: string[];
  rows: Record<string, (number | null)[]>;
}

export interface Fundamentals {
  data: Record<string, number | string | null>;
  sources: Record<string, string>;
  updated_at: string | null;
  quarters: QuarterRow[];
  snapshots: Record<string, { fetched_at: string; detail: { quarters?: TableData; shareholding?: TableData } }>;
}

export type { Rule } from "../lib/rules";

export interface RuleOp {
  name: string;
  words: string;
}

export type StrategyStyle = "quality" | "trend" | "breakout" | "pullback" | "dip" | "pattern" | "custom";

/** SPEC §19.1: buy rule + sell plan + style. `describe` is the rule in words, `count` the stocks matching in the
 * latest run (`last_run_as_of`), `last_signal` the newest logged or replayed signal day, `record` the §19.2 track record. */
export interface Strategy {
  id: number;
  key: string;
  name: string;
  description: string | null;
  style: StrategyStyle;
  origin: "screen" | "swing" | "user" | "ai";
  enabled: boolean;
  pinned: boolean;
  is_preset: boolean;
  entry_rule: import("../lib/rules").Rule;
  exits: ExitSpec[];
  describe: string;
  last_run_as_of: string | null;
  count: number;
  last_signal?: string | null;
  record?: StrategyRecord | null;
  card?: ReportCardData | null;
}


/** What the editor shows: built from the `strategy_preview` run's ok items (key = symbol, detail = values JSON). */
export interface StrategyPreview {
  count: number;
  rows: { symbol: string; values: Record<string, number | null> }[];
}

/** `POST /strategies/preview` answer: the preview runs as a job (SPEC §17.5). */
export interface StrategyPreviewStart {
  run_id: number;
}

export interface Announcement {
  id: number;
  source: string;
  symbol: string;
  ts: string;
  category: string;
  headline: string;
  body: string | null;
  url: string | null;
}

export interface AnnouncementCategory {
  category: string;
  alert: boolean;
  severity?: string;
  hidden?: boolean;
}

export interface NewsItem {
  id: number;
  source: string;
  feed: string;
  ts: string;
  title: string;
  url: string;
  summary: string | null;
  symbols: string[];
  tag: "results" | "policy" | "news";
  /** Only on a one-symbol request: % move from the close before the headline to the latest close. */
  move_pct?: number | null;
}

export interface Alert {
  id: number;
  kind: string;
  symbol: string | null;
  message: string;
  link: string | null;
  severity: "info" | "warn" | "critical";
  dedupe_key: string;
  created_at: string;
  seen_at: string | null;
}

export type AlertMode = "backtest" | "agreement" | "top5" | "walkforward" | "watchlist" | "combined";

export interface AlertModeStats {
  alerts: number;
  stocks: number;
  avg_return_pct: number | null;
  hit_target_pct: number | null;
}

/** GET /api/alerts/modes: the chosen mode and last night's 14-day replay of every mode. */
export interface AlertModes {
  mode: AlertMode;
  compare: { at: string; days: number; modes: Record<AlertMode, AlertModeStats> } | null;
}

export interface AlertKind {
  kind: string;
  label: string;
}

export interface ExitParamDef {
  name: string;
  kind: "int" | "float";
  default: number;
  min: number;
  max: number;
  label: string;
}

export interface ExitDefInfo {
  type: string;
  label: string;
  explain: string;
  when: "intraday" | "close";
  params: ExitParamDef[];
}

export interface ExitSpec {
  type: string;
  params: Record<string, number | import("../lib/rules").Rule>;
}

export interface BatchIn {
  name: string | null;
  configs: BacktestConfig[];
  names?: string[];
}

/** A strategy with `origin: "swing"`: `GET /strategies` filtered (N036). */
export type SwingPreset = Pick<Strategy, "key" | "name" | "description" | "entry_rule" | "exits">;

export interface BatchOut {
  ids: number[];
  run_id: number;
}

export interface BatchSummary {
  run_id: number;
  name: string;
  created_at: string;
  total: number;
  done: number;
  failed: number;
  running: number;
  best: { id: number; name: string; cagr: number | null; excess: number | null } | null;
}

export interface BatchRow {
  id: number;
  name: string;
  status: BacktestListItem["status"];
  cagr: number | null;
  excess: number | null;
  ew_cagr: number | null;
  max_drawdown: number | null;
  volatility: number | null;
  trades: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  avg_hold_days: number | null;
  final_id: number | null;
}

export interface BatchDetail {
  run_id: number;
  name: string;
  created_at: string;
  status_counts: Partial<Record<BacktestListItem["status"], number>>;
  rows: BatchRow[];
}

export interface BacktestConfig {
  entry_rule: import("../lib/rules").Rule;
  exits: ExitSpec[];
  max_positions: number;
  sizing: "equal" | "risk";
  risk_pct: number;
  start: string;
  end?: string | null;
  oos_start?: string | null;
  initial_capital?: number;
  universe?: "current" | "liquid500";
  rank_by?: { ind: string; params: Record<string, number> };
  max_per_industry?: number | null;
  regime_scale?: { breadth_below: number; slots_pct: number } | null;
  mode?: "signals" | "rotate_monthly";
  hold_buffer?: number;
}

export interface MetricSet {
  cagr: number | null;
  bench_cagr: number | null;
  ew_cagr?: number | null;
  excess: number | null;
  max_drawdown: number | null;
  volatility: number | null;
  trades: number;
  win_rate: number | null;
  avg_win: number | null;
  avg_loss: number | null;
  profit_factor: number | null;
  avg_days: number | null;
  exposure: number | null;
  best: { symbol: string; pnl_pct: number } | null;
  worst: { symbol: string; pnl_pct: number } | null;
}

export interface Metrics {
  all: MetricSet | null;
  is: MetricSet;
  oos: MetricSet | null;
  oos_start: string | null;
  attempt?: number | null;
}

export interface EquityPoint {
  t: string;
  v: number;
  bench?: number;
  ew?: number;
}

export interface BacktestTrade {
  symbol: string;
  entry_date: string;
  entry: number;
  exit_date: string;
  exit: number;
  qty: number;
  pnl: number;
  pnl_pct: number;
  reason: string;
  days: number;
}

export interface ProfileBucket {
  n: number;
  win_rate: number;
  avg_pct: number;
  total_pnl: number;
}

/** {group: {bucket: stats}} - groups are trend, volatility, strength, market, price, industry. */
export type BacktestProfile = Record<string, Record<string, ProfileBucket>>;

export interface BacktestListItem {
  id: number;
  name: string | null;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  created_at: string;
  finished_at: string | null;
  kind: "explore" | "final" | "legacy";
  parent_id: number | null;
  metrics: {
    is?: { cagr: number | null; excess: number | null; max_drawdown?: number | null; trades?: number | null } | null;
    oos?: { cagr: number | null; excess: number | null; max_drawdown?: number | null; trades?: number | null } | null;
  } | null;
}

export interface Backtest extends Omit<BacktestListItem, "metrics"> {
  run_id: number | null;
  explore_runs: number;
  /** The job run while queued/running (so a poll is one request); null once finished. */
  run?: RunSummary | null;
  attempt: number | null;
  config: BacktestConfig;
  metrics: Metrics | null;
  equity: EquityPoint[] | null;
  trades: BacktestTrade[] | null;
  profile?: BacktestProfile | null;
  warnings: string[] | null;
}


export interface DashboardSince {
  last_visit_at: string;
  alerts: Alert[];
  new_in_screens: { screen: string; symbols: string[] }[];
  positions: { symbol: string; change_pct_since_visit: number; paper?: boolean }[];
  announcements: { id: number; symbol: string; ts: string; category: string; headline: string; url: string | null }[];
}

export interface Regime {
  nifty_vs_200dma_pct: number | null;
  trendiness: number | null;
  vix: number | null;
  breadth_pct: number | null;
  label: "trending up" | "choppy" | "falling" | null;
  suits: string[];
  high_fear: boolean;
}

export interface PlanCard {
  symbol: string;
  name: string | null;
  starred: boolean;
  on_watchlist: boolean;
  agree_count: number;
  last_close: number | null;
  change_pct: number | null;
  sector: string | null;
  regime_fit: boolean;
  plan: { entry: number; stop: number; target: number; rr: number | null } | null;
  strategy: string | null;
  /** The plan's strategy (its id), so a paper buy is credited to it. */
  strategy_id?: number | null;
  /** The plan's strategy's report card (§22.4). */
  card?: ReportCardData | null;
  /** An open position in this stock ("paper" when it is only practice ones). */
  held?: "real" | "paper" | null;
  /** What changed overnight: "new announcement", "results date reached", "moved +4.0%", ... */
  changed: string[];
}

export interface LeaderRow {
  symbol: string;
  name: string;
  sector: string | null;
  rs_5: number | null;
  rs_21: number | null;
  rs_63: number | null;
  change_pct: number | null;
}

/** The one thing Home asks the owner to do (SPEC §22.5, N056): exit, place_order, hold or wait. */
export interface NextStep {
  kind: "exit" | "place_order" | "hold" | "wait";
  title: string;
  body: string;
  action: { label: string; to: string } | null;
  symbol: string | null;
  /** Only for place_order from an older build (holiday, NSE late): which day's prices the idea is from. */
  note?: string | null;
  /** What the evening build closed for you at the open (paper trades close themselves), or null. */
  paper_closed?: string | null;
  /** Only for place_order: trust-ladder stage 1, so the step is a paper buy, not a real order. */
  practice?: boolean;
  /** Only for place_order: the idea's strategy's report card (§22.4). */
  card?: ReportCardData | null;
  /** Only for place_order: the order slip's numbers (same sizing, 20% cap). */
  order?: {
    qty: number;
    limit: number;
    stop: number;
    target: number;
    money_needed: number;
    money_at_risk: number;
    capped: boolean;
    strategy_id: number | null;
  };
}

/** SPEC §22.8 (N059): where you stand on the trust ladder. */
export interface LadderPaper {
  since: string | null;
  weeks: number;
  weeks_needed: number;
  closed: number;
  closed_needed: number;
  open: number;
  avg_return_pct: number | null;
  model_avg_return_pct: number | null;
  gap_points: number | null;
  gap_allowed: number;
  /** The first day the stage-1 rules all held; stage 2 stays earned from then on. */
  passed_on?: string | null;
  ok: boolean;
}
export interface LadderReal {
  since: string | null;
  months: number;
  months_needed: number;
  time_ok?: boolean;
  closed: number;
  closed_needed: number;
  open: number;
  avg_return_pct: number | null;
  /** Real trades bought before stage 2 was earned: not counted. */
  not_counted?: number;
  paper_avg_return_pct: number | null;
  gap_points: number | null;
  gap_allowed: number;
  ok: boolean;
}
export interface Ladder {
  stage: 1 | 2 | 3;
  name: string;
  /** One plain sentence: "Stage 1 of 3 · Practice: 6 of 15 paper trades closed, 3 of 6 weeks. Next: ..." */
  summary: string;
  progress: {
    paper: LadderPaper;
    real: LadderReal;
    holding: { n: number; avg_return_pct: number | null; model_avg_return_pct: number | null; gap_points: number | null; gap_allowed: number; ok: boolean } | null;
  };
  /** Set when you qualified for stage 3 but your last real trades fell behind the model. */
  drop: { reason: string; from_stage: 3; to_stage: 2 } | null;
  next: { needs: string[] };
  risk_cap_inr: number | null;
}

export interface HomeData {
  /** Missing from an older server. */
  ladder?: Ladder;
  next_step: NextStep;
  /** All ideas in the plan; `plan_cards` holds only the top few. */
  plan_total: number;
  at: string | null;
  as_of: string | null;
  regime: Regime | null;
  plan: string[];
  plan_cards: PlanCard[];
  leaders: LeaderRow[];
  laggards: LeaderRow[];
  sectors: { name: string; rank: number | null; rs_1m: number | null }[];
  changed_overnight: { symbol: string; reason: string }[];
  watchlist_stages: Record<"watching" | "ready" | "bought" | "sold", number>;
  unseen_alerts: number;
  data: {
    last_trading_date: string | null;
    stale: boolean;
    updating: boolean;
    checks_open: number;
    /** When the evening build last finished (SPEC §22.9); null before the first one. */
    plan_built?: PlanBuilt | null;
  };
  since: DashboardSince | null;
}

export interface PlanBuilt {
  day: string;
  at: string;
  minutes: number | null;
}

export interface JobsStatus {
  updating: boolean;
  last_trading_date: string | null;
  background: { running: RunSummary | null; queued: number };
  interactive: { running: RunSummary | null; queued: number };
}

export interface SourceCoverage {
  source: string;
  symbols: number;
  first_date: string | null;
  last_date: string | null;
  rows: number;
}

export interface SignalOutcome {
  status: string;
  entry_date: string | null;
  entry_fill: number | null;
  gap_pct: number | null;
  exit_date: string | null;
  exit_fill: number | null;
  exit_reason: string | null;
  days_held: number | null;
  return_pct: number | null;
  r_multiple: number | null;
  mfe_r: number | null;
  mae_r: number | null;
  excess_pct: number | null;
}

export interface Signal {
  id: number;
  source: string;
  strategy_id: number | null;
  strategy_name: string | null;
  symbol: string;
  name: string | null;
  as_of: string;
  rank: number | null;
  score: number | null;
  reasons: unknown[];
  planned_entry: number | null;
  planned_stop: number | null;
  planned_target: number | null;
  app_version: string | null;
  current_price?: number | null;
  outcome: SignalOutcome | null;
}



/** One logging of a stock inside an idea (SPEC §16.7). */
export interface IdeaSeen {
  signal_id: number;
  as_of: string;
  source: string;
  strategy_id: number | null;
  strategy_name: string | null;
  rank: number | null;
  score: number | null;
}

/** A stock's loggings grouped while the first one is being followed; graded on that first one. */
export interface Idea {
  id: number;
  symbol: string;
  name: string | null;
  first_as_of: string;
  last_as_of: string;
  score: number | null;
  reasons: unknown[];
  planned_entry: number | null;
  planned_stop: number | null;
  planned_target: number | null;
  current_price?: number | null;
  seen: IdeaSeen[];
  outcome: SignalOutcome | null;
}

export interface IdeasPage {
  total: number;
  counts: { open: number; pending: number; closed: number; no_data: number };
  rows: Idea[];
}


/** One broker Buy or Sell call (GET /research/reports). */
export interface ResearchReport {
  source: string;
  report_id: string;
  date: string;
  symbol: string | null;
  stock: string;
  author: string;
  type: "Buy" | "Sell";
  ltp: number | null;
  target: number | null;
  reco_price: number | null;
  change_pct: number | null;
  upside_pct: number | null;
  url: string | null;
  fetched_at: string;
  /** The stock has its own page in this app. */
  tracked: boolean;
  /** NSE sector of the stock (null when not classified). */
  sector?: string | null;
}

/** One tile of the Markets macro strip (GET /markets/macro, N045). `last` is null when no series is stored. */
export interface MacroTile {
  key: string;
  label: string;
  last: number | null;
  change_1m_pct: number | null;
  spark: number[];
  as_of: string | null;
}
export interface MarketsMacro {
  at: string | null;
  as_of: string | null;
  tiles: MacroTile[];
}

/** The parts of `GET /home` the Markets page reads. */
export interface HomeSnapshotBoards {
  leaders: MarketBoardRow[];
  laggards: MarketBoardRow[];
}

/** One row of the leaders / laggards boards in `GET /home` (§19.4); rs_* are points vs the Nifty 500. */
export interface MarketBoardRow {
  symbol: string;
  name: string;
  sector: string | null;
  rs_5: number | null;
  rs_21: number | null;
  rs_63: number | null;
  change_pct: number | null;
}



export interface WalkForward {
  run_id: number;
  look: number;
  top: number;
  configs: number;
  months: { month: string; picked: string[]; ret_pct: number }[];
  cagr_pct: number | null;
  win_months_pct: number | null;
  vs_best_single: { name: string; cagr_pct: number | null } | null;
  vs_average: number | null;
}

export type SectorRange = "d1" | "w1" | "m1" | "m3";

/** One sector in the sector map (GET /sectors, GET /sectors/{name}). */
export interface SectorRow {
  name: string;
  n: number;
  ret: Record<SectorRange, number | null>;
  vs_market: Record<SectorRange, number | null>;
  rank: Record<SectorRange, number | null>;
  breadth: number | null;
  rank_history: { date: string; rank: number }[];
  /** Average daily value traded by the sector's stocks, rupees crore (the heat-map box size). */
  traded?: number | null;
}

export interface SectorTheme {
  name: string;
  sector: string | null;
  n: number;
  beat: number;
  pct: number;
}

export interface SectorMember {
  symbol: string;
  name: string;
  ret1: number | null;
  ret5: number | null;
  ret21: number | null;
  ret63: number | null;
  rs63: number | null;
  above50: boolean;
  pe: number | null;
  /** Average daily value traded, rupees crore. */
  traded?: number | null;
}

export interface SectorMarket {
  n: number;
  ret: Record<SectorRange, number | null>;
}

export interface SectorList {
  at: string | null;
  as_of: string | null;
  range: SectorRange;
  market: SectorMarket | null;
  sectors: SectorRow[];
  themes: SectorTheme[];
}

export interface SectorDetail {
  at: string | null;
  as_of: string | null;
  market: SectorMarket | null;
  sector: SectorRow;
  members: SectorMember[];
}

// ---- research note (N032) ----
export type NoteScoreKey = "growth" | "profitability" | "balance_sheet" | "valuation" | "sector" | "economy" | "technical";

export interface NoteResultRow {
  period: string;
  revenue: number | null;
  profit: number | null;
  revenue_yoy: number | null;
  profit_yoy: number | null;
}

export interface NotePeer {
  symbol: string;
  name: string;
  mcap_cr: number | null;
  pe: number | null;
  roe_pct: number | null;
  debt_to_equity: number | null;
  profit_growth_yoy_pct: number | null;
}

export interface NoteFactor {
  factor: string;
  name: string;
  effect: number;
  why: string | null;
  direction: string;
  series: string | null;
  value: number | null;
  change_pct: number | null;
  push: number | null;
  verdict: string | null;
}

export interface ResearchNote {
  symbol: string;
  business: {
    name: string;
    macro: string | null;
    sector: string | null;
    industry: string | null;
    basic_industry: string | null;
    what: string;
    explainer_found: boolean;
    mcap_cr: number | null;
    size: string | null;
  };
  results: {
    rows: NoteResultRow[];
    ttm_revenue: number | null;
    ttm_profit: number | null;
    margin_pct: number | null;
    revenue_growth_pct: number | null;
    profit_growth_pct: number | null;
    profit_quarters: number;
    quarters: number;
    text: string | null;
  };
  finances: {
    roe_pct: number | null;
    roce_pct: number | null;
    debt_to_equity: number | null;
    promoter_pct: number | null;
    dividend_yield_pct: number | null;
    financial_company: boolean;
    lines: string[];
  };
  valuation: { pe: number | null; sector_pe: number | null; peer_median_pe: number | null; peer_count: number; text: string | null };
  peers: NotePeer[];
  sector: {
    name: string | null;
    rank: number | null;
    of: number;
    vs_market: Partial<Record<SectorRange, number | null>>;
    breadth: number | null;
    text: string | null;
  };
  economy: NoteFactor[];
  technical: {
    close: number | null;
    sma50: number | null;
    sma200: number | null;
    above_50: boolean | null;
    above_200: boolean | null;
    rs63: number | null;
    text: string | null;
  };
  scores: Record<NoteScoreKey, number | null>;
  weights: Record<NoteScoreKey, number>;
  total: number | null;
  grade: string | null;
  swot: { Strengths: string[]; Weaknesses: string[] };
  missing: string[];
}

/** Strategy track record (SPEC §19.2). Percent fields are percent points (12.5 = 12.5%). */
export interface TrackLive {
  n: number;
  wins: number;
  win_rate: number | null;
  avg_r: number | null;
  replayed_n: number;
}
export interface TrackBacktest {
  cagr: number | null;
  excess: number | null;
  win_rate: number | null;
  trades: number;
}

/** SPEC §22.4 report card (N055): what a strategy did in a backtest and what its live ideas have done since. */
export interface ReportCardData {
  /** Always null until N054 (verdicts) lands. */
  verdict: "pass" | "watch" | "fail" | null;
  /** null = not tested yet. `weekly` years were not kept apart from tuning; `final` (N054) were. */
  test: {
    kind: "weekly" | "final";
    from: string;
    to: string;
    start_inr: number;
    end_inr: number;
    market_end_inr: number | null;
    /** Percent, negative. */
    max_drawdown: number | null;
    trades: number;
    win_rate: number | null;
    profit_factor: number | null;
    /** "current" = today's 500 stocks only (past failures missing, so it looks better than it was). */
    universe?: string | null;
    /** What `market_end_inr` is: an equal share of the same stocks (§22.1), or the Nifty 500 index. */
    market?: "same_stocks" | "index" | null;
  } | null;
  live: {
    /** Day of the strategy's first live (not replayed) idea under its current rule; null when it has none. */
    since: string | null;
    closed: number;
    /** Closed ideas that ended above their entry. */
    up: number;
    /** Average percentage points ahead of (or behind) the Nifty 500 index over closed ideas. */
    avg_excess_pct: number | null;
    /** closed >= 30 */
    enough: boolean;
    /** The entry rule changed: only ideas logged under the current rule count, `since` is the first of them. */
    new_rules?: boolean;
  };
}

/** `GET /api/symbols/{sym}/summary` (SPEC §19.4, N039): the nightly row nested under `data`, plus live parts. */
export interface SummaryStrategy {
  id: number;
  name: string;
  style: StrategyStyle;
  /** null when there is too little price history to size the stop (ATR). */
  plan: { entry: number; stop: number; target: number; rr: number | null } | null;
  live: { n: number; win_rate: number | null };
  /** Missing in a summary built before N055. */
  card?: ReportCardData | null;
}
export interface SummaryData {
  last_close: number | null;
  change_pct: number | null;
  strategies: SummaryStrategy[];
  agree_count: number;
  sector: { name: string; rs_1m: number | null; rank: number | null; of: number | null } | null;
  broker: { n: number; avg_target: number | null; upside_pct: number | null; latest_date: string | null } | null;
  next_results: NextResults | null;
  leaders_rank: number | null;
  regime_fit: boolean;
}
export interface SymbolSummary {
  symbol: string;
  as_of: string | null;
  data: SummaryData | null;
  unseen_alerts: number;
  watch: { stage: "watching" | "ready" | "bought" | "sold"; plan: { entry: number; stop: number; target: number } | null; starred: boolean } | null;
  position: { id: number; qty: number; entry_date: string; entry_price: number; stop: number | null; target: number | null } | null;
}

/** One row of `GET /api/ideas` (SPEC §19.8, N043): a stock flagged today, or a forming swing setup. */
export interface IdeaRow {
  symbol: string;
  name: string;
  state: "flagged" | "forming";
  agree_count: number;
  strategies: { id: number; name: string; style: StrategyStyle; card?: ReportCardData | null }[];
  /** The report card of the best-record flagging strategy (the one whose plan is shown). */
  card?: ReportCardData | null;
  /** The plan of the flagging strategy with the best record; a forming row's plan is built on its trigger. */
  plan: { entry: number; stop: number; target: number; rr: number | null } | null;
  best_strategy_id: number | null;
  /** An open position in this stock ("paper" when it is only practice ones). */
  held?: "real" | "paper" | null;
  sector: { name: string; rs_1m: number | null; rank: number | null; of: number | null } | null;
  regime_fit: boolean;
  leaders_rank: number | null;
  /** All flagging strategies together: trades and trade-weighted win rate (percent points). */
  live: { n: number; win_rate: number | null };
  last_close: number | null;
  change_pct: number | null;
  /** Forming rows only: the price to break above and how far away it is (%). */
  trigger: number | null;
  dist_pct: number | null;
}

export interface IdeasList {
  as_of: string | null;
  rows: IdeaRow[];
}

/** `record` on `GET /api/strategies` (SPEC §19.2); null before the first nightly run. */
export interface StrategyRecord {
  live: TrackLive | null;
  bt12: TrackBacktest | null;
  bt4y: TrackBacktest | null;
  wf: { passes: boolean; months: number; as_of: string | null } | null;
}

/** `GET /api/strategies/{id}/signals`: the rows are the `/api/signals` rows. */
export interface StrategySignals {
  rows: Signal[];
  next_cursor: string | null;
}

/** Model portfolio (SPEC §19.7, N046). */
export interface ModelTrade {
  id: number;
  strategy_id: number;
  strategy_name: string | null;
  symbol: string;
  name: string | null;
  entry_date: string;
  entry_price: number;
  qty: number;
  /** Entered before the deploy date: a replay of past prices, not a live paper trade. */
  replayed: boolean;
  exit_date?: string;
  exit_price?: number;
  exit_reason?: string | null;
  pnl_inr?: number;
  return_pct?: number | null;
}
export interface ModelOpen extends ModelTrade {
  current_price: number | null;
  stop: number | null;
  target: number | null;
}
export interface ModelSummary {
  capital: number;
  started: string | null;
  as_of: string | null;
  /** Both lines start at the capital. */
  equity: { day: string; equity: number; nifty: number | null }[];
  open: ModelOpen[];
  stats: {
    value: number;
    return_pct: number;
    nifty_return_pct: number | null;
    vs_nifty_pct: number | null;
    max_drawdown_pct: number | null;
    win_rate: number | null;
    trades: number;
    open_n: number;
  };
}
export interface ModelTrades {
  rows: ModelTrade[];
  next_cursor: string | null;
}

/** SPEC §20.1: what a starred stock did after the star (N049). */
export type SkippedOutcome =
  | "pending" | "waiting" | "not_reached" | "open" | "target" | "stop" | "timed_out" | "bought" | "no_plan" | "no_data";

export interface SkippedIdea {
  id: number;
  symbol: string;
  strategy_name: string | null;
  starred_at: string;
  ref_date: string;
  unstarred_at: string | null;
  plan_entry: number | null;
  plan_stop: number | null;
  plan_target: number | null;
  outcome: SkippedOutcome;
  entry_date: string | null;
  entry_fill: number | null;
  exit_date: string | null;
  exit_price: number | null;
  return_pct: number | null;
  last_bar: string | null;
}

export interface SkippedSummary {
  skipped: number;
  finished: number;
  avg_return_pct: number | null;
  waiting: number;
  not_reached: number;
  open: number;
  target: number;
  stop: number;
  timed_out: number;
  bought: number;
  no_plan: number;
}

/** `GET /api/trades/skipped`. */
export interface Skipped {
  summary: SkippedSummary;
  rows: SkippedIdea[];
}

/** SPEC §20.2: one enabled strategy in the weekly review; `enabled` is read live by `GET /api/review`. */
export interface ReviewStrategy {
  id: number;
  name: string;
  style: StrategyStyle;
  pinned: boolean;
  enabled: boolean;
  live: { n: number; win_rate: number | null; avg_r: number | null };
  bt12_win_rate: number | null;
  week: { signals: number; closed: number; wins: number; avg_return_pct: number | null };
  verdict: "turn_off" | "early" | "keep";
  why: string;
}

/** `GET /api/review` (N050); null before the first Sunday run. */
export interface WeeklyReview {
  at: string;
  from: string;
  to: string;
  strategies: ReviewStrategy[];
  alerts: { days: number; sent: number; closed: number; target: number; stop: number; other: number; open: number; avg_return_pct: number | null; this_week: number };
  skipped: SkippedSummary;
  skipped_week: { finished: number; target: number; stop: number };
  trades: { bought: number; sold: number; wins: number };
  /** Missing in reviews stored before N051. */
  paper_trades?: { bought: number; sold: number; wins: number };
  /** Missing in reviews stored before N059. */
  ladder?: Ladder;
}

/** SPEC §21: your paper record against the model portfolio over the same dates (N051). */
export interface PaperRecord {
  closed: number;
  win_rate: number | null;
  avg_return_pct: number | null;
}
export interface PaperSummary {
  since: string | null;
  you: PaperRecord & { open: number; pnl_inr: number; open_pnl_inr: number | null };
  model: PaperRecord | null;
}

export type DecisionMode = "idea" | "holding" | "none";
export type DecisionVerdictKey =
  | "broken" | "too_old" | "extended" | "wait" | "buy_zone"
  | "stop_hit" | "target_hit" | "exit_signal" | "hold" | "none"
  /** Holding: a one-day price jump no split or bonus explains yet; check at the broker before acting. */
  | "price_check";

export interface StrategyLive {
  closed: number;
  up_pct: number | null;
  avg_excess_pct: number | null;
  since: string | null;
}

export interface DecisionPlan {
  signal_id: number;
  flagged: string;
  entry: number | null;
  stop: number | null;
  target: number | null;
  atr: number | null;
  risk_inr: number | null;
  risk_pct: number | null;
  rr: number | null;
  max_hold_days: number;
}

export interface DecisionPosition {
  id: number;
  qty: number;
  entry_date: string;
  /** In today's prices, like the chart: after a split since the buy it differs from `bought_price`. */
  entry_price: number | null;
  /** What was paid a share, in the buy day's prices. */
  bought_price?: number | null;
  stop: number | null;
  target: number | null;
  pnl_inr: number;
  pnl_pct: number | null;
  to_stop_atr: number | null;
  to_target_atr: number | null;
  days_held: number;
  max_hold_days: number;
}

export interface PastIdea {
  signal_id: number;
  strategy_id: number;
  strategy_name: string | null;
  as_of: string;
  entry_date: string | null;
  exit_date: string | null;
  status: "pending" | "open" | "closed" | "no_data";
  exit_reason: string | null;
  days_held: number | null;
  excess_pct: number | null;
}

export interface Decision {
  symbol: string;
  as_of: string | null;
  close: number | null;
  atr14: number | null;
  mode: DecisionMode;
  verdict: { key: DecisionVerdictKey; title: string; reason: string };
  strategy: { id: number; name: string | null; live: StrategyLive } | null;
  plan: DecisionPlan | null;
  also: { id: number; name: string | null; live: StrategyLive; signal_id: number }[];
  position: DecisionPosition | null;
  past: {
    summary: { n: number; closed: number; beat: number; avg_excess_pct: number | null };
    rows: PastIdea[];
  };
}
