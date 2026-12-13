// Tipurile din CONTRACT.md, versiunea 0.14.0 (sursa: engine/core/contract.py).
// Le schimbă doar A; B le copiază aici când se schimbă contractul.

export const CONTRACT_VERSION = "0.14.0";

export type InputKind = "file" | "device" | "stream_url";
export type Angle = "wide" | "medium" | "closeup" | "crowd" | "aerial" | "other" | "broadcast" | "unknown";
export type Rights = "own" | "written_consent" | "organizer_preview";
export type SyncState = "searching" | "locked" | "lost";
export type CaptureState = "idle" | "starting" | "running" | "ended" | "failed" | "refused";
export type JournalKind = "sound" | "music" | "scene" | "speech" | "marker" | "system";
export type MomentStatus = "detected" | "pending" | "ready" | "edited" | "expired" | "dropped";
export type MomentOrigin = "editor" | "local" | "marker" | "chat";
export type ClipStatus = "rendering" | "ready" | "review" | "approved" | "rejected" | "sent";
export type CostMode = "local" | "recorded" | "live";
export type ProcessName = "capture" | "analysis" | "brain" | "render" | "server";
export type ProcessState = "idle" | "running" | "stopped" | "failed";
export type UploadOrigin = "desktop" | "phone";
export type UploadStatus = "uploading" | "checking" | "aligning" | "aligned" | "same_picture" | "refused" | "added";
export type JudgeVerdict = "good" | "redo" | "unchecked";

export interface Region { kind: "promo_band" | "logo" | "other"; x: number; y: number; w: number; h: number; label: string }

export interface Source {
  id: string; name: string; input_kind: InputKind; uri: string; angle: Angle; rights: Rights;
  start_position_s: number; offset_s: number;
  /** raport ≥ 0, fără limită de sus (0.3.0); nu se afișează ca procent */
  sync_confidence: number;
  sync_state: SyncState;
  /** 0.4.0: sunetul acestei surse e ceasul serii; e `locked` de la pornire, cu încrederea 0 */
  sync_reference?: boolean;
  avoid_regions: Region[]; capture_state: CaptureState;
  width?: number | null; height?: number | null; fps?: number | null;
  has_audio: boolean; message: string; proxy_url?: string | null;
  /** 0.10.0: cameră separată, un singur cadru continuu, fără regie */
  continuous?: boolean;
  /** 0.19.0 (AFE): imagine de umplutură, fără sunet comun cu seara; nu se aliniază pe sunet */
  fill?: boolean;
}

export interface Segment { source_id: string; index: number; start_t: number; end_t: number; file: string; track: "archive" | "proxy" | "audio" }
export interface Shot { id: string; source_id: string; start_t: number; end_t: number; angle: Angle; confidence: number; thumbnail?: string | null; open?: boolean }
export interface JournalLine { seq: number; t: number; kind: JournalKind; source_id?: string | null; angle?: Angle | null; text: string; values: Record<string, number>; confidence: number; source_t?: number | null }
export interface ScoreParts { hook: number; strength: number; clarity: number; reaction: number; quality: number }

export interface Moment {
  id: string; kind: string; start_t: number; peak_t: number; end_t: number; status: MomentStatus;
  subject: string; score: ScoreParts; score_total: number; confidence: number; reason: string;
  top_text: string; post_text: string; safety_flags: string[]; origin: MomentOrigin; created_at: string;
  /** 0.10.0: maximul fiecărei părți pentru faza asta (fără public, reacția are 0 și punctele ei trec la celelalte) */
  score_max?: ScoreParts | null;
  /** 0.10.0: seara are public măsurabil */
  hall_measured?: boolean | null;
}

export interface ProfileRules {
  weights: ScoreParts; ready_min_score: number; ready_min_confidence: number; edit_min_score: number;
  min_len_s: number; max_len_s: number; target_len_s: number; borrowed_shots: boolean;
}
export interface Profile { id: string; name: string; rules: ProfileRules; style?: unknown | null }

export interface CropKey { t: number; cx: number; cy: number; w: number }
export interface Cut {
  source_id: string; start_t: number; end_t: number; angle: Angle; beats: number;
  borrowed: boolean; crop: CropKey[]; visibility: number; reason: string;
  picture_start_t?: number | null; offset_s?: number | null;
  /** 0.11.0 (A9): camera virtuală (încadrare mai strânsă a aceluiași cadru) */
  virtual?: boolean; zoom?: number;
  /** 0.12.0: numărul cadrului ținut (de la 1); bucățile aceluiași cadru au același `shot` */
  shot?: number;
}
export interface Edit { id: string; moment_id: string; profile_id: string; tempo_bpm?: number | null; clip_start_t: number; clip_end_t: number; audio_source_id: string; cuts: Cut[] }

export interface SubtitleWord {
  start_s: number;
  end_s: number;
  text: string;
}

export interface SubtitleCue {
  id?: string;
  start_s: number;
  end_s: number;
  text: string;
  /** 0.14.0 (A10): cuvinte cu timpi relativi la începutul clipului */
  words?: SubtitleWord[];
}

export interface ReplacedCut {
  index: number;
  source_id?: string | null;
  start_t: number;
  end_t: number;
  reason: string;
}

export interface ClipJudge {
  verdict: JudgeVerdict;
  reason: string;
  reasons?: string[];
  replace_cuts?: number[];
  replaced?: ReplacedCut[];
  attempt?: number;
  first_verdict?: JudgeVerdict | null;
  first_reasons?: string[];
  model?: string | null;
  elapsed_s?: number;
  cost_usd?: number;
  checked_at: string;
}

export interface ClipJudged {
  moment_id: string;
  edit_id: string;
  clip_id?: string | null;
  judge: ClipJudge;
}

export interface Clip {
  id: string; moment_id?: string | null; edit_id?: string | null;
  source_id?: string | null; start_t?: number | null; end_t?: number | null;
  profile_id: string; style_id: string;
  files: { clean?: string | null; final?: string | null; poster?: string | null };
  status: ClipStatus; rights: Rights;
  texts: {
    top_text: string;
    post_text: string;
    name_band: string;
    /** 0.14.0 (A10): originea textului de sus ("claude" | "local" | "person") */
    top_origin?: string;
    top_local?: string;
  };
  /** 0.14.0 (A10): replicile subtitrării clipului (timpi în secunde de la începutul clipului). */
  subtitles?: SubtitleCue[] | null;
  duration_s: number; width: number; height: number;
  /** 0.14.0 (A10): rata cadrelor clipului */
  fps?: number;
  timings_s: Record<string, number>; created_at: string;
  /** 0.13.0 (AW/AJ): ultimul cuvânt al judecătorului asupra clipului automat */
  judge?: ClipJudge | null;
  /** 0.14.0 (A10): revizia și starea stratului de text */
  text_rev?: number;
  text_state?: string;
  text_error?: string | null;
  /** 0.20.0 (A15): clip bun păstrat de la o repetiție, pus în coadă la pornirea demo-ului */
  rehearsal?: boolean;
}

export interface Beats { source_id: string; window: { start_t: number; end_t: number }; tempo_bpm?: number | null; beats: number[]; downbeats: number[]; no_rhythm: { start_t: number; end_t: number }[] }
export interface SignalSeries { name: string; unit: string; t0: number; dt: number; values: number[]; source_id?: string | null }
export interface Signals { series: SignalSeries[] }
export interface ChatRequest { id: string; text: string; clip_id?: string | null; moment_id?: string | null; created_at: string }
export interface ChatReply { request_id: string; text: string; action: "recut" | "restyle" | "retext" | "new_moment" | "none"; clip_id?: string | null; status: "working" | "done" | "failed"; created_at: string }
export interface Chat { requests: ChatRequest[]; replies: ChatReply[] }
export interface Cost {
  mode: CostMode;
  spent_usd: number;
  spent_last_hour_usd: number;
  cap_total_usd: number;
  cap_hour_usd: number;
  calls: number;
  /** 0.20.0 (A15): seara merge acum fără Claude (fără internet sau răspuns prea lent) */
  offline?: boolean;
  offline_reason?: string | null;
  offline_since?: string | null;
  /** 0.13.0 (AW): registrul unic pe tot proiectul + defalcarea serii curente */
  requests_total?: number;
  evening_spent_usd?: number;
  evening_by_use?: Record<string, number>;
}
export interface ProcessStatus { name: ProcessName; state: ProcessState; pid?: number | null; heartbeat_at?: string | null; lag_s?: number | null; message: string }
export interface Figures {
  sources: number; shots: number; journal_lines: number; moments: number;
  clips_ready: number; clips_review: number; clips_approved: number;
  journal_lag_s?: number | null; median_clip_latency_s?: number | null; median_render_s?: number | null;
}
export interface ShowClock {
  mode: "example" | "live";
  now_t: number;
  speed: number;
  started_at: string;
  /** 0.12.0 (A9T): numele serii (din preset); null când nu a pornit nicio seară */
  name?: string | null;
}

/** 0.12.0 (secțiunea 10, planificat pentru A12): unghi adăugat sau filmare de pe telefon */
export interface Upload {
  id: string;
  origin: UploadOrigin;
  file_name: string;
  name: string;
  angle: Angle;
  rights: Rights;
  bytes_total?: number | null;
  bytes_received: number;
  status: UploadStatus;
  duration_s?: number | null;
  start_t?: number | null;
  end_t?: number | null;
  offset_s?: number | null;
  confidence?: number | null;
  same_as_source_id?: string | null;
  similarity?: number | null;
  source_id?: string | null;
  message: string;
  created_at: string;
}

export interface UploadProgress {
  upload_id: string;
  bytes_received: number;
  bytes_total?: number | null;
}

export interface UploadRequest {
  origin: UploadOrigin;
  file_name: string;
  bytes_total: number;
  name?: string | null;
  angle?: Angle;
  rights?: Rights | null;
}

export interface UploadAccepted {
  upload_id: string;
  put_url: string;
  max_bytes: number;
}

export interface State {
  contract_version: string; clock: ShowClock; sources: Source[]; segments: Segment[]; shots: Shot[];
  journal: JournalLine[]; moments: Moment[]; edits: Edit[]; clips: Clip[]; profiles: Profile[];
  beats: Beats[]; signals: Signals; chat: Chat; cost: Cost; processes: ProcessStatus[]; figures: Figures;
  /** 0.12.0 (A12): încărcările de unghiuri noi / filmări de pe telefon; listă goală până la A12 */
  uploads?: Upload[];
}

export interface ErrorBody { code: string; message: string; details?: unknown }
export interface GreffierEvent { type: string; seq: number; t: number; data: unknown }

// Texte în interfață (CONTRACT.md, secțiunea 2)
export const RIGHTS_LABEL: Record<Rights, string> = {
  own: "al nostru",
  written_consent: "cu acord scris",
  organizer_preview: "material organizator: doar previzualizare",
};
export const PROCESS_LABEL: Record<ProcessName, string> = {
  capture: "captura", analysis: "analiza", brain: "creierul", render: "randarea", server: "serverul",
};
export const UPLOAD_STATUS_LABEL: Record<UploadStatus, string> = {
  uploading: "se încarcă",
  checking: "se verifică",
  aligning: "se aliniază",
  aligned: "aliniat",
  same_picture: "aceeași imagine",
  refused: "refuzat",
  added: "adăugat",
};
export const JUDGE_VERDICT_LABEL: Record<JudgeVerdict, string> = {
  good: "bun",
  redo: "de refăcut",
  unchecked: "necontrolat",
};
