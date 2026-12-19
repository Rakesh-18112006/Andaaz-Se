"""Pydantic schemas for Andaaz Se multimodal cooking pipeline."""

from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, Field


class CueType(str, Enum):
    QUANTITY = "quantity"
    STATE_CHANGE = "state_change"
    TECHNIQUE = "technique"


class VerificationStatus(str, Enum):
    VERIFIED_VISUAL = "verified_visual"
    LOW_CONFIDENCE_OCCLUDED = "low_confidence_occluded"
    INFERRED_RATIO = "inferred_ratio"


class WordToken(BaseModel):
    word: str
    start_ms: int
    end_ms: int
    confidence: float = 0.95
    language: Optional[str] = None


class TranscriptSegment(BaseModel):
    segment_id: int
    text: str
    start_ms: int
    end_ms: int
    language: str = "te-IN"
    words: list[WordToken] = Field(default_factory=list)


class DetectedCue(BaseModel):
    cue_id: str
    cue_type: CueType
    original_phrase: str
    matched_keyword: str
    language: str
    timestamp_ms: int
    start_ms: int
    end_ms: int
    context_sentence: str
    search_window_start_ms: int
    search_window_end_ms: int


class FrameCandidate(BaseModel):
    timestamp_ms: int
    image_path: str
    image_url: str
    sharpness_score: float
    brightness: float
    edge_density: float
    selected: bool = False
    rejection_reason: Optional[str] = None


class ColorDeltaMetrics(BaseModel):
    before_timestamp_ms: int
    target_timestamp_ms: int
    before_frame_url: str
    target_frame_url: str
    before_hex: str
    target_hex: str
    before_hsv_summary: str
    target_hsv_summary: str
    hue_shift_deg: float
    saturation_delta: float
    value_delta: float
    sheen_increase_pct: float
    visual_delta_summary: str


class ScaleAnchorEstimate(BaseModel):
    anchor_object: str
    anchor_fill_ratio: Optional[float] = None
    anchor_bbox: Optional[list[float]] = None
    estimated_quantity: str
    unit: str
    confidence: Literal["High", "Medium", "Low"]
    confidence_reason: str
    verification_status: VerificationStatus
    selected_frame_url: str
    annotated_frame_url: str
    candidates_evaluated: list[FrameCandidate] = Field(default_factory=list)


class RescueTip(BaseModel):
    symptom: str
    fix: str


class RecipeStep(BaseModel):
    step_number: int
    title: str
    original_quote: str
    original_language: str
    english_instruction: str
    cue_type: CueType
    start_ms: int
    end_ms: int
    audio_clip_url: Optional[str] = None
    heat_level: Literal["Low", "Medium", "Medium-High", "High"]
    estimated_duration_sec: int
    quantity_estimate: Optional[ScaleAnchorEstimate] = None
    color_checkpoint: Optional[ColorDeltaMetrics] = None
    is_cooking_frame: bool = True
    is_visual_only: bool = False
    visual_checkpoint_url: str
    checkpoint_caption: str
    beginner_warning: str
    rescue_tips: list[RescueTip] = Field(default_factory=list)


class NaiveBaselineStep(BaseModel):
    step_number: int
    text: str
    failure_reason: str


class AgentTraceEvent(BaseModel):
    agent_name: str
    action: str
    duration_ms: int
    status: Literal["completed", "fallback", "skipped", "blocked"]
    detail: str
    tools_used: list[str] = Field(default_factory=list)


class PipelineMetrics(BaseModel):
    total_cues_detected: int
    quantity_cues_resolved: int
    state_cues_resolved: int
    frames_evaluated: int
    frames_rejected_blur: int
    naive_vagueness_count: int
    andaaz_grounded_count: int
    processing_mode: Literal["aws_live", "hybrid_local", "local_cv"]
    total_duration_ms: int


class CompiledRecipe(BaseModel):
    recipe_id: str
    dish_name: str
    source_video_name: str
    language_detected: str
    video_url: str
    duration_sec: float
    servings_default: int = 2
    summary: str
    naive_baseline: list[NaiveBaselineStep]
    steps: list[RecipeStep]
    agent_trace: list[AgentTraceEvent]
    metrics: PipelineMetrics


class ProcessVideoRequest(BaseModel):
    video_filename: str
    language_hint: Literal["auto", "te-IN", "hi-IN", "en-IN"] = "te-IN"
    dish_hint: Optional[str] = None


class SousChefRequest(BaseModel):
    recipe_id: str
    step_number: Optional[int] = None
    question: str


class SousChefResponse(BaseModel):
    answer: str
    referenced_step: Optional[int] = None
    referenced_checkpoint_url: Optional[str] = None
    agent_used: str


class ScaleServingsRequest(BaseModel):
    recipe_id: str
    target_servings: int = Field(ge=1, le=12)


class ScaledStepAdvice(BaseModel):
    step_number: int
    scaled_quantity: str
    physics_note: str
    adjusted_duration_sec: int


class ScaleServingsResponse(BaseModel):
    recipe_id: str
    original_servings: int
    target_servings: int
    steps: list[ScaledStepAdvice]


class JobStatus(BaseModel):
    job_id: str
    status: Literal["queued", "running", "completed", "failed"]
    stage: str
    progress_pct: int = Field(ge=0, le=100)
    recipe_id: Optional[str] = None
    recipe: Optional[CompiledRecipe] = None
    error: Optional[str] = None


class PanCheckResponse(BaseModel):
    recipe_id: str
    step_number: int
    user_pan_url: str
    target_frame_url: str
    is_valid_pan: bool = True
    detected_subject: str = "cooking pan"
    readiness_pct: int = Field(ge=0, le=100)
    verdict: Literal[
        "Ready — Move to Next Step",
        "Almost There",
        "Keep Cooking",
        "No Cooking Pan Detected",
    ]
    diagnosis: str
    next_action: str
    user_hex: str
    target_hex: str
    user_hsv_summary: str
    target_hsv_summary: str
    hue_gap_deg: float
    sheen_gap_pct: float
    agent_used: str
    tools_used: list[str] = Field(default_factory=list)
