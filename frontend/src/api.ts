/**
 * API client and types for Financial AI Analyzer.
 * Synchronized with backend/src/fin_analyzer/api/schemas.py.
 */

export interface HealthResponse {
  sec_reachable: boolean;
  lmstudio_reachable: boolean;
  openrouter_configured: boolean;
  gemini_configured?: boolean;
  judge_enabled: boolean;
}

export interface CompanyResponse {
  ticker: string;
  name: string;
  cik: number;
  sic: number;
  sic_description: string;
}

export interface FactValueResponse {
  item: string;
  fiscal_year: number;
  value: number;
  unit: string;
  concept: string;
  accession: string;
  period_end: string;
}

export interface RatioValueResponse {
  value: number | null;
  unit: string;
  status: string; // e.g. "ok" | "missing_input" | "undefined"
  inputs: Record<string, number>;
}

export interface CompanyFinancialsResponse {
  ticker: string;
  fiscal_years: number[];
  facts: Record<number, Record<string, FactValueResponse>>;
  ratios: Record<number, Record<string, RatioValueResponse>>;
}

export interface ScoreResult {
  name: string;
  value: number | null;
  label: string | null;
  components: Record<string, number | null>;
  status: "ok" | "missing_input" | "undefined";
  notes?: string[];
}

export interface RedFlag {
  id: string;
  severity: "info" | "warning" | "high";
  title: string;
  description: string;
  evidence_ids: string[];
}

export interface PeerStat {
  value: number | null;
  peer_median: number | null;
  percentile: number | null;
  n: number;
}

export interface AnalysisResponse {
  ticker: string;
  fy: number;
  scores: Record<string, ScoreResult>;
  flags: RedFlag[];
  peers: Record<string, PeerStat>;
}

/** Summary metrics for a trained model. Every key is optional; the UI renders only what is present. */
export type ModelMetrics = Record<string, unknown>;

export interface EarningsDriver {
  feature: string;
  label: string;
  contribution: number | null;
}

export interface EarningsPrediction {
  fy: number | null;
  prob_up: number;
  drivers: EarningsDriver[];
}

export interface EarningsModel {
  model_version: string | null;
  trained_at: string | null;
  metrics: ModelMetrics;
  prediction: EarningsPrediction | null;
}

export interface ModelsResponse {
  earnings: EarningsModel | null;
}

export type PriceRange = "1m" | "6m" | "1y" | "5y" | "max";

export interface PricePoint {
  date: string;
  close: number;
  volume: number | null;
}

export interface PriceEvent {
  date: string;
  label: string;
}

/** GET /api/companies/{ticker}/prices?range=... (503 {error:"prices_unavailable"} when Yahoo is down). */
export interface PricesResponse {
  ticker: string;
  currency: string;
  range: PriceRange;
  points: PricePoint[];
  benchmark: Array<{ date: string; close: number }>;
  summary: {
    last: number;
    change_abs: number;
    change_pct: number | null;
    high: number;
    low: number;
    period_return_pct: number | null;
    benchmark_return_pct: number | null;
  };
  events: PriceEvent[];
  as_of: string;
  source: string;
}

export interface SectionItemResponse {
  id: string;
  title: string;
  available: boolean;
}

export interface GenerateReportRequest {
  fy: number;
  backend?: "local" | "openrouter" | "gemini";
  judge?: boolean;
}

export interface MentionResponse {
  text: string;
  start: number;
  end: number;
  value: number;
  unit: string;
  decimals: number;
  status: "verified" | "unverified" | "ignored";
  entry_id: string | null;
}

export interface JudgeVerdictResponse {
  claim: string;
  verdict: "supported" | "contradicted" | "not_verifiable";
  evidence: string[];
}

export interface Excerpt {
  id: string;
  item: string;
  text: string;
}

export interface SectionReportResponse {
  section_id: string;
  text: string;
  mentions: MentionResponse[];
  unsupported_rate: number | null;
  verdicts: JudgeVerdictResponse[] | null;
  model: string;
  latency_s: number;
  judged: boolean;
  excerpts?: Excerpt[] | null;
}

export const API_BASE = (import.meta.env?.VITE_API_BASE as string) || "/api";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let errorDetail = res.statusText;
    try {
      const errJson = await res.json();
      if (errJson && errJson.detail) {
        errorDetail = typeof errJson.detail === "string" ? errJson.detail : JSON.stringify(errJson.detail);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(`API Error (${res.status}): ${errorDetail}`);
  }
  return res.json();
}

export async function searchCompanies(query: string): Promise<CompanyResponse[]> {
  const url = `${API_BASE}/companies?query=${encodeURIComponent(query)}`;
  const res = await fetch(url);
  return handleResponse<CompanyResponse[]>(res);
}

export async function getFinancials(ticker: string): Promise<CompanyFinancialsResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/financials`;
  const res = await fetch(url);
  return handleResponse<CompanyFinancialsResponse>(res);
}

export async function getAnalysis(ticker: string, fy: number): Promise<AnalysisResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/analysis?fy=${encodeURIComponent(fy)}`;
  const res = await fetch(url);
  return handleResponse<AnalysisResponse>(res);
}

export async function getModels(ticker: string): Promise<ModelsResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/models`;
  const res = await fetch(url);
  return handleResponse<ModelsResponse>(res);
}

export async function getPrices(ticker: string, range: PriceRange = "1y"): Promise<PricesResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/prices?range=${encodeURIComponent(range)}`;
  const res = await fetch(url);
  if (!res.ok) {
    let code = "";
    try {
      const j = await res.json();
      code = j?.error ?? "";
    } catch {
      // ignore
    }
    throw new Error(code === "prices_unavailable" ? "prices_unavailable" : `API Error (${res.status}): ${res.statusText}`);
  }
  return res.json();
}

export async function getSections(): Promise<SectionItemResponse[]> {
  const url = `${API_BASE}/report/sections`;
  const res = await fetch(url);
  return handleResponse<SectionItemResponse[]>(res);
}

export async function generateSection(
  ticker: string,
  sectionId: string,
  body: GenerateReportRequest
): Promise<SectionReportResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/report/${encodeURIComponent(sectionId)}`;
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  return handleResponse<SectionReportResponse>(res);
}

export interface FullReportSectionStat {
  id: string;
  title: string;
  numbers_cited: number;
  verified: number;
  unverified: string[];
}

export interface FullReportTotals {
  numbers_cited: number;
  verified: number;
  unverified: number;
  unverified_mentions: string[];
  verified_pct: number | null;
  unsupported_rate: number | null;
  word_count: number;
  sections_expected: number;
  sections_found: number;
  missing_sections: string[];
  judged: boolean;
  verdict_counts: Record<string, number> | null;
}

export interface FullReportRequest {
  fy?: number;
  backend?: "local" | "openrouter" | "gemini";
  judge?: boolean;
  refresh?: boolean;
}

export interface FullReportResponse {
  ticker: string;
  fy: number;
  markdown: string;
  sections: FullReportSectionStat[];
  totals: FullReportTotals;
  model: string;
  latency_ms: number;
  generated_at: string;
  cached: boolean;
  mentions: MentionResponse[];
  excerpts: Excerpt[] | null;
  verdicts: JudgeVerdictResponse[] | null;
}

/**
 * Fetch an already-generated report from the server cache without running a model.
 * Resolves to null when nothing is saved or the request fails, so callers can fall back
 * to the normal "Generate" flow.
 */
export async function getSavedReport(
  ticker: string,
  opts: { fy?: number; backend?: FullReportRequest["backend"]; judge?: boolean } = {}
): Promise<FullReportResponse | null> {
  const params = new URLSearchParams();
  if (opts.fy !== undefined) params.set("fy", String(opts.fy));
  if (opts.backend) params.set("backend", opts.backend);
  if (opts.judge) params.set("judge", "true");
  const qs = params.toString();
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/report${qs ? `?${qs}` : ""}`;
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return (await res.json()) as FullReportResponse;
  } catch {
    return null;
  }
}

export async function generateFullReport(
  ticker: string,
  body: FullReportRequest
): Promise<FullReportResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/report`;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return handleResponse<FullReportResponse>(res);
}

export async function getHealth(): Promise<HealthResponse> {
  const url = `${API_BASE}/health`;
  const res = await fetch(url);
  return handleResponse<HealthResponse>(res);
}

/** One industry tile of the sector heat map (GET /api/sectors). Mirrors SectorGroupResponse. */
export interface SectorGroup {
  sector: string;
  /** Two-digit SIC major group, or "other" for the merged small-group bucket. */
  sic_group: string;
  count: number;
  companies: CompanyResponse[];
}

export async function getSectors(): Promise<SectorGroup[]> {
  const url = `${API_BASE}/sectors`;
  const res = await fetch(url);
  return handleResponse<SectorGroup[]>(res);
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  question: string;
  fy: number;
  backend: "local" | "openrouter" | "gemini";
  history?: ChatTurn[];
}

export interface ChatResponse {
  answer: string;
  mentions: MentionResponse[];
  unsupported_rate: number | null;
  model: string;
  latency_s: number;
  cited_ids: string[];
}

export async function chatWithCompany(ticker: string, body: ChatRequest): Promise<ChatResponse> {
  const url = `${API_BASE}/companies/${encodeURIComponent(ticker)}/chat`;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return handleResponse<ChatResponse>(res);
}

/* ------------------------------------------------------------------------- */
/* AI Analyst (agent chat + workspace views). Contract: docs/superpowers/specs */
/* /2026-12-05-ai-analyst-workspace-design.md                                  */
/* ------------------------------------------------------------------------- */

export interface AgentMessage {
  role: "user" | "assistant";
  content: string;
}

/** Summary of a view currently on the board, sent each turn so the AI can refer to or replace it. */
export interface WorkspaceSummary {
  id: string;
  type: string;
  title: string;
}

export type ViewUnit = "pct" | "x" | "usd" | "num" | "score";

export interface CompareTableRow {
  metric: string;
  label: string;
  unit: ViewUnit;
  values: Record<string, number | null>;
  better: "higher" | "lower" | null;
}

export interface CompareTableData {
  tickers: string[];
  rows: CompareTableRow[];
  fy: Record<string, number>;
}

export interface PriceChartPoint {
  date: string;
  value: number;
}

export interface PriceChartSeries {
  ticker: string;
  points: PriceChartPoint[];
  last: number;
  change_pct: number;
}

export interface PriceChartData {
  range: PriceRange;
  rebased: boolean;
  series: PriceChartSeries[];
}

export interface ScoreEntry {
  value: number | null;
  label: string | null;
}

export interface ChsScoreEntry extends ScoreEntry {
  percentile: number | null;
}

export interface ScoresPanelEntry {
  altman_z2?: ScoreEntry;
  piotroski_f?: ScoreEntry;
  beneish_m?: ScoreEntry;
  dechow_f?: ScoreEntry;
  chs?: ChsScoreEntry;
}

export interface ScoresPanelData {
  tickers: string[];
  scores: Record<string, ScoresPanelEntry>;
}

export interface EarningsOutlookItem {
  ticker: string;
  fy: number | null;
  /** Probability in [0, 1]. */
  prob_up: number;
  drivers: Array<{ label: string; contribution: number | null }>;
}

export interface EarningsOutlookData {
  items: EarningsOutlookItem[];
  metrics: Record<string, unknown>;
}

export interface FilingQuote {
  ticker: string;
  fy: number;
  section: string;
  text: string;
  citation_id: string;
}

export interface FilingQuotesData {
  quotes: FilingQuote[];
}

export interface WebResult {
  title: string;
  url: string;
  snippet: string;
  citation_id: string;
}

export interface WebResultsData {
  query: string;
  results: WebResult[];
}

export interface FinancialsTableRow {
  label: string;
  unit: string;
  values: Record<string, number | null>;
}

export interface FinancialsTableData {
  ticker: string;
  years: number[];
  rows: FinancialsTableRow[];
}

export interface ScreenResultsRow {
  ticker: string;
  name: string;
  values: Record<string, number | null>;
}

export interface ScreenResultsData {
  criteria: string;
  rows: ScreenResultsRow[];
}

export interface KpiItem {
  label: string;
  value: number | null;
  unit: string;
  change_pct: number | null;
}

export interface KpiData {
  ticker: string;
  items: KpiItem[];
}

interface ViewBase<T extends string, D> {
  id: string;
  type: T;
  title: string;
  data: D;
  source: string;
}

export type View =
  | ViewBase<"compare_table", CompareTableData>
  | ViewBase<"price_chart", PriceChartData>
  | ViewBase<"scores_panel", ScoresPanelData>
  | ViewBase<"earnings_outlook", EarningsOutlookData>
  | ViewBase<"filing_quotes", FilingQuotesData>
  | ViewBase<"web_results", WebResultsData>
  | ViewBase<"financials_table", FinancialsTableData>
  | ViewBase<"screen_results", ScreenResultsData>
  | ViewBase<"kpi", KpiData>;

export type ViewType = View["type"];

export interface Citation {
  id: string;
  kind: "10k" | "web";
  title: string;
  url: string | null;
  ticker: string | null;
  fy: number | null;
  section: string | null;
  snippet: string;
}

export interface ToolCall {
  name: string;
  args: Record<string, unknown>;
  ok: boolean;
  ms: number;
}

export interface Guard {
  numbers_cited: number;
  verified: number;
  unverified: string[];
}

export interface AgentChatResponse {
  reply: string;
  views: View[];
  remove_view_ids: string[];
  citations: Citation[];
  tool_calls: ToolCall[];
  guard: Guard;
  model: string;
}

export interface AgentStatus {
  available: boolean;
  model: string | null;
  web_search: boolean;
}

/** Thrown by agentChat when the backend answers 503 (no LLM backend configured or reachable). */
export class LlmUnavailableError extends Error {
  readonly code = "llm_unavailable" as const;
  constructor(message: string) {
    super(message);
    this.name = "LlmUnavailableError";
  }
}

export async function agentChat(
  messages: AgentMessage[],
  workspace: WorkspaceSummary[]
): Promise<AgentChatResponse> {
  const res = await fetch(`${API_BASE}/agent/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages, workspace }),
  });
  if (res.status === 503) {
    let message = res.statusText || "LLM backend unavailable";
    try {
      const j = await res.json();
      if (j && typeof j.message === "string") message = j.message;
    } catch {
      // ignore json parse error
    }
    throw new LlmUnavailableError(message);
  }
  return handleResponse<AgentChatResponse>(res);
}

export async function getAgentStatus(): Promise<AgentStatus> {
  const res = await fetch(`${API_BASE}/agent/status`);
  return handleResponse<AgentStatus>(res);
}
