export type CueType = "quantity" | "state_change" | "technique";

export interface FrameCandidate {
  timestamp_ms: number;
  image_path: string;
  image_url: string;
  sharpness_score: number;
  brightness: number;
  edge_density: number;
  selected: boolean;
  rejection_reason?: string | null;
}

export interface ColorDeltaMetrics {
  before_timestamp_ms: number;
  target_timestamp_ms: number;
  before_frame_url: string;
  target_frame_url: string;
  before_hex: string;
  target_hex: string;
  before_hsv_summary: string;
  target_hsv_summary: string;
  hue_shift_deg: number;
  saturation_delta: number;
  value_delta: number;
  sheen_increase_pct: number;
  visual_delta_summary: string;
}

export interface ScaleAnchorEstimate {
  anchor_object: string;
  anchor_fill_ratio?: number | null;
  anchor_bbox?: number[] | null;
  estimated_quantity: string;
  unit: string;
  confidence: "High" | "Medium" | "Low";
  confidence_reason: string;
  verification_status:
    | "verified_visual"
    | "low_confidence_occluded"
    | "inferred_ratio";
  selected_frame_url: string;
  annotated_frame_url: string;
  candidates_evaluated: FrameCandidate[];
}

export interface RescueTip {
  symptom: string;
  fix: string;
}

export interface RecipeStep {
  step_number: number;
  title: string;
  original_quote: string;
  original_language: string;
  english_instruction: string;
  cue_type: CueType;
  start_ms: number;
  end_ms: number;
  audio_clip_url?: string | null;
  heat_level: "Low" | "Medium" | "Medium-High" | "High";
  estimated_duration_sec: number;
  quantity_estimate?: ScaleAnchorEstimate | null;
  color_checkpoint?: ColorDeltaMetrics | null;
  is_cooking_frame?: boolean;
  is_visual_only?: boolean;
  visual_checkpoint_url: string;
  checkpoint_caption: string;
  beginner_warning: string;
  rescue_tips: RescueTip[];
}

export interface NaiveBaselineStep {
  step_number: number;
  text: string;
  failure_reason: string;
}

export interface AgentTraceEvent {
  agent_name: string;
  action: string;
  duration_ms: number;
  status: "completed" | "fallback" | "skipped" | "blocked";
  detail: string;
  tools_used?: string[];
}

export interface PipelineMetrics {
  total_cues_detected: number;
  quantity_cues_resolved: number;
  state_cues_resolved: number;
  frames_evaluated: number;
  frames_rejected_blur: number;
  naive_vagueness_count: number;
  andaaz_grounded_count: number;
  processing_mode: "aws_live" | "hybrid_local" | "local_cv";
  total_duration_ms: number;
}

export interface CompiledRecipe {
  recipe_id: string;
  dish_name: string;
  source_video_name: string;
  language_detected: string;
  video_url: string;
  duration_sec: number;
  servings_default: number;
  summary: string;
  naive_baseline: NaiveBaselineStep[];
  steps: RecipeStep[];
  agent_trace: AgentTraceEvent[];
  metrics: PipelineMetrics;
}

export interface ScaledStepAdvice {
  step_number: number;
  scaled_quantity: string;
  physics_note: string;
  adjusted_duration_sec: number;
}

export interface PanCheckResponse {
  recipe_id: string;
  step_number: number;
  user_pan_url: string;
  target_frame_url: string;
  is_valid_pan: boolean;
  detected_subject: string;
  readiness_pct: number;
  verdict:
    | "Ready — Move to Next Step"
    | "Almost There"
    | "Keep Cooking"
    | "No Cooking Pan Detected";
  diagnosis: string;
  next_action: string;
  user_hex: string;
  target_hex: string;
  user_hsv_summary: string;
  target_hsv_summary: string;
  hue_gap_deg: number;
  sheen_gap_pct: number;
  agent_used: string;
  tools_used: string[];
}
