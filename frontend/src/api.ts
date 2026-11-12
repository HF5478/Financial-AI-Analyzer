/**
 * API client and types for Financial AI Analyzer.
 * Synchronized with backend/src/fin_analyzer/api/schemas.py.
 */

export interface HealthResponse {
  sec_reachable: boolean;
  lmstudio_reachable: boolean;
  openrouter_configured: boolean;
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

export interface ToneResult {
  positive: number;
  negative: number;
  uncertainty: number;
  words: number;
  net_tone: number | null;
  uncertainty_share: number | null;
}

export interface AnalysisResponse {
  ticker: string;
  fy: number;
  scores: Record<string, ScoreResult>;
  flags: RedFlag[];
  peers: Record<string, PeerStat>;
  tone: ToneResult | null;
}

export interface SectionItemResponse {
  id: string;
  title: string;
  available: boolean;
}

export interface GenerateReportRequest {
  fy: number;
  backend?: "local" | "openrouter";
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

export async function getHealth(): Promise<HealthResponse> {
  const url = `${API_BASE}/health`;
  const res = await fetch(url);
  return handleResponse<HealthResponse>(res);
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  question: string;
  fy: number;
  backend: "local" | "openrouter";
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
