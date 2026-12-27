export type RadarNiche = "agents" | "local" | "labs" | "security";

export type RadarProfile =
  | "Policy & Trust"
  | "Engine / OSS"
  | "Research"
  | "Security Advisory";

export type SignalStatus = "NEW" | "RISING" | "SEEN";

export type Tone = "pos" | "neg" | "warn" | "info";

export interface SourceHealthItem {
  id: string;
  label: string;
  status: "ok" | "degraded" | "failed" | string;
  count: number;
  warning: string | null;
}

export interface KpiBarItem {
  name: string;
  val: number;
  max: number;
  label: string;
}

export interface RadarKpi {
  id: string;
  label: string;
  sub: string;
  value: string;
  delta: string;
  tone: Tone;
  chartLabel: string;
  foot: string;
  series?: number[] | null;
  bars?: KpiBarItem[];
  color?: string;
}

export interface LabMonths {
  prev: string;
  curr: string;
  prev_label: string;
  curr_label: string;
  curr_full: string;
  updated: string;
}

export interface LabSentimentRow {
  name: string;
  prev: number;
  curr: number;
  delta: number;
  vol: string;
  deltaVol: string;
  series: number[] | null;
}

export interface ModelDecayRow {
  model: string;
  launch: number;
  latest: number;
  delta: number;
  ratings: number;
  note: string;
}

export interface Launch45dRow {
  model: string;
  release_date: string;
  net: number;
  delta: number | null;
  ratings: number;
  neg_pct: number | null;
  pos_pct: number | null;
}

export interface VolumeWindowMeta {
  label: string;
  start: string;
  end: string;
  elapsed_days: number;
}

export interface EntityVolumeRow {
  entity: string;
  group: "labs" | "agents" | "local";
  group_label: string;
  w: [number, number, number, number] | number[];
  total: number;
  pct: string;
  pct_val: number;
  tone: Tone;
}

export interface CommentQuote {
  id: string;
  entity: string;
  author: string;
  date: string;
  text: string;
  url: string;
  tone: Tone;
  tag: string;
}

export interface RadarSignal {
  id: number;
  rank: number;
  title: string;
  url: string;
  hn_url: string;
  source: string;
  origin: string;
  niche: RadarNiche;
  niche_label: string;
  profile: RadarProfile;
  score: number;
  novelty: number;
  technical_depth: number;
  community_velocity: number;
  niche_fit: number;
  status: SignalStatus;
  date: string;
  date_label: string;
  metric: string;
  metric_value: number;
  fact: string;
  takeaway: string;
}

export interface EvalCriterionScore {
  key: "novelty" | "technical_depth" | "community_velocity" | "niche_fit" | string;
  label: string;
  weight: number;
  score: number;
}

export interface EvalBucket {
  id: string;
  label: string;
  count: number;
  score: number;
  criteria: EvalCriterionScore[];
}

export interface EvalScoresPayload {
  overall: EvalBucket;
  by_niche: Record<RadarNiche, EvalBucket>;
}

export interface RadarPayload {
  run_id: number;
  issue_number: number;
  run_date: string;
  run_date_vi: string;
  generated_at: string;
  window_start: string;
  window_end: string;
  window_label: string;
  w4_elapsed_days: number;
  windows: VolumeWindowMeta[];
  warnings: string[];
  source_health: SourceHealthItem[];
  kpis: RadarKpi[];
  lab_months: LabMonths;
  lab_sentiment: LabSentimentRow[];
  model_decay: ModelDecayRow[];
  launch_45d: Launch45dRow[];
  insight_note: string;
  entity_volumes: EntityVolumeRow[];
  comments: CommentQuote[];
  signals: RadarSignal[];
  niche_counts: Record<RadarNiche, number>;
  eval_scores: EvalScoresPayload;
}

export interface IssueManifestItem {
  date: string;
  run_id: number;
  signal_count: number;
  new_count: number;
  path: string;
}
