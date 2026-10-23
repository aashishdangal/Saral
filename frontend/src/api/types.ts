/* Generated from api/models.py. Do not edit: run npm run gen:api (see README). */

export type K = number;
export type Mode = string;
export type Question = string;
export type SourceIds = number[];
export type Text = string;
export type Claims = Claim[];
export type FromCache = boolean;
export type ChunkIndex = number;
export type CrawlDate = string;
export type OfficeName = string;
export type SourceId = number;
export type SourceUrl = string;
export type Title = string | null;
export type HelpLinks = Source[];
export type Lang = string;
export type Question1 = string;
export type Reason = string;
export type Sources = Source[];
export type Status = string;
export type Detail = string;
export type HelpLinks1 = Source[];
export type RetryAfterSeconds = number;
export type Detail1 = string;
export type Chunks = number;
export type Database = string;
export type Documents = number;
export type Status1 = string;
export type Detail2 = string;
export type RetryAfterSeconds1 = number;
export type Details = string;
export type Email = string | null;
export type Lang1 = "ne" | "en";
export type Page = string;
export type Reason1 = "wrong_fee" | "wrong_documents" | "outdated" | "wrong_office" | "other";
export type Status2 = "received";
export type ChunkId = number;
export type ChunkIndex1 = number;
export type CitationUrls = string[] | null;
export type CrawlDate1 = string;
export type DocumentType = string | null;
export type IsOcr = boolean;
export type Language = string | null;
export type OfficeName1 = string;
export type OfficeNameEn = string | null;
export type Score = number;
export type SourceUrl1 = string;
export type Text1 = string;
export type Title1 = string | null;
export type Hits = SearchHit[];
export type K1 = number;
export type Mode1 = string;
export type Query = string;

/**
 * Generated from api/models.py by frontend/scripts/export_api_schema.py. Do not edit.
 */
export interface SaralApi {
  AskRequest: AskRequest;
  AskResponse: AskResponse;
  AskUnavailable: AskUnavailable;
  Claim: Claim;
  ErrorResponse: ErrorResponse;
  HealthResponse: HealthResponse;
  ReportRateLimited: ReportRateLimited;
  ReportRequest: ReportRequest;
  ReportResponse: ReportResponse;
  SearchHit: SearchHit;
  SearchResponse: SearchResponse;
  Source: Source;
}
export interface AskRequest {
  k?: K;
  mode?: Mode;
  question: Question;
}
/**
 * Built field by field from AskResult. Deliberately absent: raw_text (a rejected model reply
 * must never reach a citizen), problems (diagnostic, can quote model output), model and
 * latency_ms (describe our setup, not the citizen's answer).
 */
export interface AskResponse {
  claims: Claims;
  from_cache: FromCache;
  help_links: HelpLinks;
  lang: Lang;
  question: Question1;
  reason: Reason;
  sources: Sources;
  status: Status;
}
export interface Claim {
  source_ids: SourceIds;
  text: Text;
}
/**
 * A page the answer cites, or (for a non-answer) a page that may help. Chunk text is left
 * out: it is bulky and already public at source_url.
 */
export interface Source {
  chunk_index: ChunkIndex;
  crawl_date: CrawlDate;
  office_name: OfficeName;
  source_id: SourceId;
  source_url: SourceUrl;
  title: Title;
}
/**
 * 429 body. Same `detail` key as ErrorResponse so clients handle every error one way.
 */
export interface AskUnavailable {
  detail: Detail;
  help_links: HelpLinks1;
  retry_after_seconds: RetryAfterSeconds;
}
/**
 * Every non-2xx body we produce ourselves: a short, safe, human message and nothing else.
 */
export interface ErrorResponse {
  detail: Detail1;
}
export interface HealthResponse {
  chunks: Chunks;
  database: Database;
  documents: Documents;
  status: Status1;
}
/**
 * 429 body for /report. Same `detail` key as ErrorResponse; the frontend reads the seconds.
 */
export interface ReportRateLimited {
  detail: Detail2;
  retry_after_seconds: RetryAfterSeconds1;
}
/**
 * Body of POST /report. Mirrors what frontend ReportForm sends.
 */
export interface ReportRequest {
  details: Details;
  email?: Email;
  lang: Lang1;
  page?: Page;
  reason: Reason1;
}
export interface ReportResponse {
  status: Status2;
}
/**
 * One ranked chunk. Deliberately omits Hit.token_count: an internal number a reader or the
 * frontend has no use for. Adding or dropping a field here is a wire change, so a test pins it.
 */
export interface SearchHit {
  chunk_id: ChunkId;
  chunk_index: ChunkIndex1;
  citation_urls: CitationUrls;
  crawl_date: CrawlDate1;
  document_type: DocumentType;
  is_ocr: IsOcr;
  language: Language;
  office_name: OfficeName1;
  office_name_en: OfficeNameEn;
  score: Score;
  source_url: SourceUrl1;
  text: Text1;
  title: Title1;
}
export interface SearchResponse {
  hits: Hits;
  k: K1;
  mode: Mode1;
  query: Query;
}
