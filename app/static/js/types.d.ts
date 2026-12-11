// Shapes of the data the frontend works with: the JSON answers of the RackCast
// API (app/services.py) and the figures given to plotly.js. Used only by the
// type check (npm run typecheck); the browser never loads this file.

/** Design tokens of the active theme, read from the CSS by theme.js. */
type Tokens = ReturnType<typeof import("./theme.js").tokens>;

/** A plotly.js figure: traces and layout as plain objects. */
interface Figure {
  data: Record<string, any>[];
  layout: Record<string, any>;
}

/** Observed values of a series: ISO dates and values. */
interface Observed {
  x: string[];
  y: number[];
}

/** A forecast: medians and the bounds of its 80 % and 95 % intervals. */
interface Forecast {
  x: string[];
  value: number[];
  lower_80: number[];
  upper_80: number[];
  lower_95: number[];
  upper_95: number[];
}

/** One SHAP contribution to the market fit of a municipality. */
interface Driver {
  label: string;
  domain: string;
  value: number | null;
  shap: number;
}

/** Backtest error of one forecasting method. */
interface Accuracy {
  method: string;
  mape_pct: number;
  coverage_80_pct: number;
  coverage_95_pct: number;
  forecasts: number;
  selected: boolean;
}

/** A forecast variable of the catalog (GET /api/forecasts). */
interface ForecastVariable {
  variable: string;
  label: string;
  unit: string;
  scopes: { code: string; name: string; frequencies: string[] }[];
  frequencies: string[];
}

/** One forecast with its history and backtest (GET /api/forecasts/series). */
interface ForecastSeries {
  variable: string;
  label: string;
  unit: string;
  digits: number;
  scope: string;
  scope_name: string;
  frequency: string;
  method: string;
  specification: string;
  history: Observed;
  forecast: Forecast;
  accuracy: Accuracy[];
}

/** The simulator's year-by-year outlook at one municipality, by column. */
interface Outlook {
  year: number[];
  extrapolated: boolean[];
  staff_cost_eur: number[];
  other_cost_eur: number[];
  network_cost_eur: number[];
  electricity_cost_low_eur: number[];
  electricity_cost_high_eur: number[];
  operating_cost_eur: number[];
  revenue_eur: number[];
  carbon_footprint_t: number[];
  carbon_footprint_low_t: number[];
  carbon_footprint_high_t: number[];
  indirect_emissions_t: number[];
  [column: string]: (number | boolean | null)[];
}

/** A municipality of the search index and the maps. */
interface Municipality {
  code: string;
  name: string;
  province: string;
  region?: string;
  score: number;
  rank: number;
}

/** The profile of one municipality (GET /api/municipalities/{code}). */
interface MunicipalityDetail {
  code: string;
  name: string;
  province: string;
  region: string;
  population: number;
  data_centers: number;
  rank: number;
  total: number;
  viability: number;
  suitability: number;
  market_fit: number;
  domains: (Domain & { score: number })[];
  drivers: Driver[];
  profile: { key: string; label: string; items: { label: string; value: number | boolean | null }[] }[];
  demand: {
    history: { x: number[]; y: number[] };
    forecast: Record<string, number[]>;
    unit: string;
  };
}

/** Status of a check: good, warning, critical, or info (only reported). */
type Status = "good" | "warning" | "critical" | "info";

/** A municipality of a ranking, with the data centers it already has. */
interface RankedMunicipality extends Municipality {
  data_centers: number;
}

/** One of the eight domains of the viability score. */
interface Domain {
  key: string;
  label: string;
  description: string;
  weight: number;
  score?: number;
}

/** A forecast headline of the overview: the last observed and forecast years. */
interface Headline {
  variable: string;
  label: string;
  unit: string;
  digits: number;
  scope_name: string;
  last_observed: { year: number; value: number };
  last_forecast: { year: number; value: number; lower_95: number; upper_95: number };
  history: Observed;
  forecast: Forecast;
}

/** A value of the simulator form: a number, a choice, a switch, or empty (derived). */
type FieldValue = number | string | boolean | null;

/** One input of the simulator form (GET /api/simulator/schema). */
interface SchemaField {
  name: string;
  label: string;
  unit?: string;
  min?: number;
  max?: number;
  step?: number;
  range_max?: number;
  percent?: boolean;
  optional?: boolean;
  hint?: string;
  control?: "range" | "segmented" | "switch";
  options?: string[];
}

/** The simulator form: groups of inputs, assumptions, weights and defaults. */
interface SimulatorSchema {
  groups: { key: string; label: string; fields: SchemaField[] }[];
  assumptions: SchemaField[];
  domains: { key: string; label: string }[];
  start_years: [number, number];
  defaults: {
    center: Record<string, FieldValue>;
    assumptions: Record<string, FieldValue>;
    weights: Record<string, FieldValue>;
    suitability_weight: number;
    start_year: number;
    exclude_high_regulatory_risk: boolean;
  };
}

/** What the reader has entered in the simulator. */
interface SimulatorState {
  center: Record<string, FieldValue>;
  assumptions: Record<string, FieldValue>;
  weights: Record<string, FieldValue>;
  suitability_weight: number;
  start_year: number;
  exclude_high_regulatory_risk: boolean;
  municipality: string | null;
}

/** A check of the data center design, independent of the location. */
interface DesignCheck {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  status: Status;
  note: string;
}

/** A municipality of the simulator's ranking. */
interface RankingItem {
  code: string;
  name: string;
  province: string;
  viability_score: number;
  viability_rank: number;
  recommended_rank: number;
  feasible: boolean;
  grid_status: string;
  grid_capacity_mw: number;
  water_risk: string;
  regulatory_risk: string;
  latency_ms: number;
  operators_ok: boolean;
  energy_share_of_municipal_pct: number;
  water_share_of_municipal_use_pct: number;
}

/** Every result of the simulation at the selected municipality. */
interface SiteRow extends Omit<RankingItem, "code" | "name" | "province"> {
  dual_feed: boolean;
  water_risk_points: number;
  regulatory_risk_points: number;
  latency_ok: boolean;
  energy_share_of_region_pct: number;
  direct_jobs: number;
  indirect_jobs: number;
  jobs_per_1000_inhabitants: number;
  induced_investment_eur: number;
  local_spending_share_of_income_pct: number;
  land_share_of_vacant_pct: number;
  land_cost_eur: number;
}

/** Life-cycle totals of the data center at the selected municipality. */
interface SiteSummary {
  electricity_system: string;
  operating_cost_total_eur: number;
  roi_pct: number;
  payback_year: number | null;
  npv_eur: number;
  carbon_footprint_total_t: number;
}

/** The answer of POST /api/simulate. */
interface SimulationResult {
  balance: Record<string, number>;
  design: DesignCheck[];
  feasible: number;
  total: number;
  ranking: RankingItem[];
  map: { codes: string[]; score: number[]; feasible: boolean[] };
  selected: {
    code: string;
    name: string;
    province: string;
    region: string;
    row: SiteRow;
    summary: SiteSummary;
    outlook: Outlook;
  };
  assumptions: Record<string, number>;
}
