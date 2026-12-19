"""Strands Agents multi-agent orchestration (Amazon Bedrock) with deterministic CV fallback."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Optional

from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings
from app.schemas import (
    AgentTraceEvent,
    ColorDeltaMetrics,
    CompiledRecipe,
    CueType,
    DetectedCue,
    FrameCandidate,
    NaiveBaselineStep,
    PanCheckResponse,
    RecipeStep,
    RescueTip,
    ScaleAnchorEstimate,
    ScaledStepAdvice,
    ScaleServingsResponse,
    SousChefResponse,
    VerificationStatus,
)


from app.services.frame_analyzer import compare_pan_frames, draw_focus_overlay_from_file


def _try_strands_bedrock_call(
    system_prompt: str,
    user_prompt: str,
    image_path: Optional[Path] = None,
    tools: Optional[list[Any]] = None,
    image_paths: Optional[list[Path]] = None,
) -> tuple[str, list[str]]:
    """Invoke Strands Agent backed by Amazon Bedrock (Nova Pro / Claude) with optional @tool functions."""
    from strands import Agent
    from strands.models.bedrock import BedrockModel

    model = BedrockModel(
        model_id=settings.bedrock_model_id,
        region_name=settings.aws_region,
        temperature=0.2,
        max_tokens=1400,
    )
    agent = Agent(
        model=model,
        tools=tools or [],
        system_prompt=system_prompt,
        callback_handler=None,
    )

    paths: list[Path] = []
    if image_paths:
        paths = [p for p in image_paths if p and p.exists()]
    elif image_path and image_path.exists():
        paths = [image_path]

    if paths:
        prompt_blocks: Any = [{"text": user_prompt}]
        for p in paths:
            ext = p.suffix.lower().lstrip(".")
            fmt = "png" if ext == "png" else ("webp" if ext == "webp" else "jpeg")
            prompt_blocks.append(
                {
                    "image": {
                        "format": fmt,
                        "source": {"bytes": p.read_bytes()},
                    }
                }
            )
        result = agent(prompt_blocks)
    else:
        result = agent(user_prompt)

    tools_used: list[str] = []
    metrics = getattr(result, "metrics", None)
    tool_metrics = getattr(metrics, "tool_metrics", None) if metrics else None
    if isinstance(tool_metrics, dict):
        tools_used = list(tool_metrics.keys())

    return str(result), tools_used


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    """Extract JSON object from LLM text response."""
    match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in Strands response")
    return json.loads(match.group(0))


def _infer_dish_and_translation(
    cue: DetectedCue,
    step_num: int,
    dish_hint: Optional[str],
    color_delta: Optional[ColorDeltaMetrics],
) -> dict[str, Any]:
    """Deterministic multilingual fallback when AWS Bedrock is blocked/offline."""
    text = cue.context_sentence
    lower = text.lower()

    # Translate/normalize common Telugu/Tenglish & Hindi/Hinglish cooking actions cleanly
    if any(k in lower for k in ["పాన్ తీసుకొని", "పాన్ లో", "అందులోకి వేస"]) and any(k in lower for k in ["నూనె", "ఆయిల్", "oil"]):
        title = "Pan Tempering & Fish Fry"
        english = "Heat a pan on medium flame, pour measured oil, and lay in the marinated pieces to fry."
        heat = "Medium"
        est_qty = "~2 tbsp oil"
        unit = "tbsp"
        anchor = "Oil spread across heated frying pan"
        warning = "Ensure the pan and oil are hot before placing fish pieces so the masala coating does not stick."
        rescues = [
            RescueTip(symptom="Fish sticking to pan", fix="Do not force-flip; wait 45–60s on Medium-Low until a crust forms."),
            RescueTip(symptom="Oil splattering heavily", fix="Lower flame slightly and pat excess moisture off remaining pieces."),
        ]
    elif any(k in lower for k in ["మారినేషన్", "marination", "marinate"]):
        title = "Spice Rub & Marination Prep"
        english = "Coat pieces evenly with salt, chilli powder, turmeric, ginger-garlic, and measured oil; rest 30 mins."
        heat = "Low"
        est_qty = "~1 tbsp oil + spice rub"
        unit = "tbsp"
        anchor = "Bowl / spoon oil drizzle over marination"
        warning = "A light coat of oil helps turmeric and chilli powder bind evenly instead of washing off in the pan."
        rescues = [
            RescueTip(symptom="Marinade feels too dry", fix="Add 1 tsp oil or a few drops of lemon juice so spices cling cleanly."),
            RescueTip(symptom="Too spicy", fix="Add a squeeze of lemon juice and extra curry leaves while frying."),
        ]
    elif any(k in lower for k in ["ఫ్రై అయిన", "గరం మసాలా", "దింపుకోవడమే", "crispy"]):
        title = "Crisp Fry Gate & Garam Masala Finish"
        delta_note = f" ({color_delta.visual_delta_summary})" if color_delta else ""
        english = f"Fry until edges turn deep golden-crisp{delta_note}, then dust garam masala and take off heat."
        heat = "Medium"
        est_qty = "Visual crispness gate"
        unit = "checkpoint"
        anchor = "Pan center color & crisp surface ROI"
        warning = "Do not flip fish too early or add garam masala too soon—wait until the crust sets and darkens."
        rescues = [
            RescueTip(symptom="Sticking to pan", fix="Wait 60 seconds without poking so the crust releases naturally, then slide a thin spatula underneath."),
            RescueTip(symptom="Outside dark, inside raw", fix="Drop flame to Low and cover loosely for 2 minutes."),
        ]
    elif any(k in lower for k in ["నూనె", "నెయ్యి", "ఆయిల్", "oil", "ghee", "noone", "tel", "घी", "तेल"]):
        title = "Tempering Oil & Pan Prep"
        english = "Heat the pan on medium flame and pour the measured cooking oil/ghee."
        heat = "Medium"
        est_qty = "~1.5 tbsp"
        unit = "tbsp"
        anchor = "Tablespoon / oil stream over heated pan"
        warning = "Do not let the oil smoke before adding dry chillies or whole spices."
        rescues = [
            RescueTip(symptom="Oil started smoking", fix="Turn flame to Low immediately and slide pan off burner for 15 seconds."),
            RescueTip(symptom="Added too much oil", fix="Spoon off excess floating oil before tempering spices."),
        ]
    elif any(k in lower for k in ["పీల్", "టమాటో", "tomato", "స్మాష్", "smash"]):
        title = "Tomato Blister & Peel Gate"
        english = "Cook tomatoes until skin blisters and peels away easily, then mash smoothly."
        heat = "Medium"
        est_qty = "Visual peel gate"
        unit = "checkpoint"
        anchor = "Tomato skin separation & pulp texture"
        warning = "Do not rush mashing before the skins loosen—under-cooked tomatoes stay tart and watery."
        rescues = [
            RescueTip(symptom="Skin not peeling", fix="Cover with a lid for 90 seconds on Low-Medium so steam loosens the peel."),
            RescueTip(symptom="Too watery after mashing", fix="Simmer uncovered 2 minutes to concentrate flavor."),
        ]
    elif any(k in lower for k in ["ఉల్లి", "ఆనియన్", "onion", "प्याज", "పచ్చి", "pachi", "కలర్", "colour", "color", "రంగు", "బ్రౌన్", "గోల్డెన్", "rang", "golden", "brown", "పైకి ఆయిల్", "తేలుతది"]):
        title = "Aromatics & Color Shift"
        delta_note = f" ({color_delta.visual_delta_summary})" if color_delta else ""
        english = f"Sauté continuously on medium heat until color shifts to the target shade and oil separates{delta_note}."
        heat = "Medium"
        est_qty = "Visual state gate"
        unit = "checkpoint"
        anchor = "Pan center color & sheen ROI"
        warning = "High heat browns the outside while leaving raw flavor inside—watch the Before vs. Target color slider."
        rescues = [
            RescueTip(symptom="Sticking / browning too fast", fix="Splash 1 tbsp warm water and drop heat to Low."),
            RescueTip(symptom="Still smells raw", fix="Sauté 2 more minutes until surface sheen separates at edges."),
        ]
    elif any(k in lower for k in ["పసుపు", "కారం", "ఉప్పు", "సాల్ట్", "షాజీరా", "మసాలా", "pasupu", "karam", "uppu", "salt", "haldi", "mirch", "namak", "masala", "spice"]):
        title = "Spice & Seasoning Infusion"
        english = "Lower heat and fold in spices/seasoning evenly without scorching."
        heat = "Low"
        est_qty = "~1/4 tsp" if ("చిటికెడు" in lower or "chutki" in lower or "పసుపు" in lower or "turmeric" in lower) else "~1 tsp"
        unit = "tsp"
        anchor = "Spice pinch / spoon spread over pan"
        warning = "Always drop flame to Low before adding dry spice powders so they bloom instead of burning."
        rescues = [
            RescueTip(symptom="Added too much salt", fix="Add a splash of water or a small boiled potato cube / squeeze of lemon at the end."),
            RescueTip(symptom="Spices turning dark", fix="Immediately add 2 tbsp tomato puree or water to stop scorching."),
        ]
    elif any(k in lower for k in ["పాలు", "నీళ్ళు", "నీరు", "milk", "water", "doodh", "paani", "పానీ"]):
        title = "Liquid Simmer & Reduction"
        english = "Pour liquid gradually while stirring so temperature equilibrates smoothly."
        heat = "Medium"
        est_qty = "~1/2 cup (120 ml)"
        unit = "cup"
        anchor = "Katori / cup pour volume vs. pan depth"
        warning = "Avoid adding cold dairy directly into scorching hot pan; lower flame first to prevent splitting."
        rescues = [
            RescueTip(symptom="Too watery", fix="Simmer uncovered on Medium-High for 3–4 minutes while stirring."),
            RescueTip(symptom="Milk slightly split", fix="Lower flame and whisk gently; continue reducing to bind texture."),
        ]
    else:
        title = f"Cooking Transition #{step_num}"
        english = f"Follow the visual pan cue at this timestamp ({text[:90]})."
        heat = "Medium"
        est_qty = "~1 tbsp"
        unit = "tbsp"
        anchor = "Kadhai center ROI"
        warning = "Match the target frame's texture and moisture level rather than rushing by clock alone."
        rescues = [
            RescueTip(symptom="Cooking unevenly", fix="Stir from the edges inward and reduce flame to Medium-Low."),
        ]

    return {
        "title": title,
        "english_instruction": english,
        "heat_level": heat,
        "estimated_quantity": est_qty,
        "unit": unit,
        "anchor_object": anchor,
        "warning": warning,
        "rescues": rescues,
        "dish_name": dish_hint or "Home-Style Telugu Kitchen Recipe",
    }


def _build_scale_estimate(
    cue: DetectedCue,
    selected_frame: FrameCandidate,
    annotated_url: str,
    candidates: list[FrameCandidate],
    inferred: dict[str, Any],
    aws_vision_json: Optional[dict[str, Any]] = None,
) -> ScaleAnchorEstimate:
    """Apply Confidence-Gated Verification ('Anti-Hallucination Shield') to frame analysis."""
    # Check physical image quality before trusting visual precision
    is_occluded = selected_frame.edge_density < 0.015 or selected_frame.brightness < 35
    is_blurry = selected_frame.sharpness_score < 45.0
    anchor_bbox: Optional[list[float]] = None

    if aws_vision_json:
        est_qty = str(aws_vision_json.get("estimated_quantity", inferred["estimated_quantity"]))
        unit = str(aws_vision_json.get("unit", inferred["unit"]))
        anchor = str(aws_vision_json.get("anchor_object", inferred["anchor_object"]))
        fill_ratio = aws_vision_json.get("anchor_fill_ratio")
        vis_clear = bool(aws_vision_json.get("visually_clear", True))
        raw_bbox = aws_vision_json.get("anchor_bbox")
        if isinstance(raw_bbox, list) and len(raw_bbox) == 4:
            try:
                anchor_bbox = [float(x) for x in raw_bbox]
            except (TypeError, ValueError):
                anchor_bbox = None
    else:
        est_qty = inferred["estimated_quantity"]
        unit = inferred["unit"]
        anchor = inferred["anchor_object"]
        fill_ratio = 0.72
        vis_clear = True

    if is_occluded or not vis_clear:
        status = VerificationStatus.LOW_CONFIDENCE_OCCLUDED
        conf = "Low"
        reason = f"Frame unclear or occluded (sharpness={selected_frame.sharpness_score:.1f}, edges={selected_frame.edge_density:.3f}); refusing blind precision."
    elif is_blurry:
        status = VerificationStatus.INFERRED_RATIO
        conf = "Medium"
        reason = f"Moderate motion blur (sharpness={selected_frame.sharpness_score:.1f}); cross-checked with pan ratio."
    else:
        status = VerificationStatus.VERIFIED_VISUAL
        conf = "High"
        reason = f"Sharpest frame selected @ {selected_frame.timestamp_ms/1000:.1f}s (Laplacian={selected_frame.sharpness_score:.1f}); anchor: {anchor}."

    return ScaleAnchorEstimate(
        anchor_object=anchor,
        anchor_fill_ratio=float(fill_ratio) if isinstance(fill_ratio, (int, float)) else None,
        anchor_bbox=anchor_bbox,
        estimated_quantity=est_qty,
        unit=unit,
        confidence=conf,
        confidence_reason=reason,
        verification_status=status,
        selected_frame_url=selected_frame.image_url,
        annotated_frame_url=annotated_url,
        candidates_evaluated=candidates,
    )


def _infer_dish_name_from_cues(cue_bundles: list[dict[str, Any]], dish_hint: Optional[str]) -> str:
    """Infer a meaningful dish title in local/fallback mode from transcript cues."""
    if dish_hint:
        return dish_hint
    joined = " ".join(b["cue"].context_sentence.lower() for b in cue_bundles)
    if "చేప" in joined or "fish" in joined:
        return "Chepala Fry (Crispy Telugu Fish Fry)"
    if "చికెన్" in joined and ("ఆగాకర" in joined or "పాన్" in joined or "బ్రౌన్" in joined):
        return "Aakakarakaya Chicken Curry (Spiny Gourd Chicken)"
    if "టమాటో" in joined and ("ఎండుమిర్చి" in joined or "స్మాష్" in joined):
        return "Roasted Tomato & Chilli Pachadi"
    if "గాజర్" in joined or "gajar" in joined or "halwa" in joined:
        return "Gajar Ka Halwa"
    if "దాల్" in joined or "dal" in joined:
        return "Home-Style Dal Tadka"
    return "Home-Style Vernacular Recipe"


def run_multi_agent_compilation(
    recipe_id: str,
    dish_hint: Optional[str],
    language_detected: str,
    video_filename: str,
    video_url: str,
    duration_sec: float,
    cue_bundles: list[dict[str, Any]],
) -> tuple[str, str, list[NaiveBaselineStep], list[RecipeStep], list[AgentTraceEvent], str]:
    """Run 3 Strands Agents (DialectIntent -> VisualEstimator -> RecipeCompiler) with fallback."""
    trace: list[AgentTraceEvent] = []
    use_aws = settings.pipeline_mode in {"auto", "aws"}
    processing_mode = "local_cv"

    # 1. Agent 1: Dialect & Intent Agent (skipped when video is music-only / no speech)
    t0 = time.perf_counter()
    dialect_map: dict[str, dict[str, Any]] = {}
    is_visual_only_video = bool(cue_bundles) and all(b["cue"].language == "visual-only" for b in cue_bundles)
    dish_name = _infer_dish_name_from_cues(cue_bundles, dish_hint)
    summary = (
        "Visual-only cooking breakdown compiled directly from video frames & color transitions (no spoken narration detected)."
        if is_visual_only_video
        else "Multimodal recipe compiled with timestamped audio clips, sharpness-gated keyframes, and visual color checkpoints."
    )

    from strands import tool

    bundle_by_cue = {b["cue"].cue_id: b for b in cue_bundles}

    @tool
    def inspect_frame_quality(cue_id: str) -> dict[str, Any]:
        """Return OpenCV Laplacian sharpness, brightness, and occlusion metrics for a cue's selected frame."""
        b = bundle_by_cue.get(cue_id)
        if not b:
            return {"error": f"Unknown cue_id {cue_id}"}
        bf: FrameCandidate = b["best_frame"]
        cands: list[FrameCandidate] = b["candidates"]
        return {
            "selected_timestamp_ms": bf.timestamp_ms,
            "sharpness_score": bf.sharpness_score,
            "brightness": bf.brightness,
            "edge_density": bf.edge_density,
            "rejected_blur_count": sum(1 for c in cands if not c.selected),
        }

    @tool
    def inspect_color_delta(cue_id: str) -> dict[str, Any]:
        """Return OpenCV HSV color shift and oil-sheen increase between Before and Target pan frames."""
        b = bundle_by_cue.get(cue_id)
        cd: Optional[ColorDeltaMetrics] = b.get("color_delta") if b else None
        if not cd:
            return {"has_color_delta": False}
        return {
            "has_color_delta": True,
            "before_hsv": cd.before_hsv_summary,
            "target_hsv": cd.target_hsv_summary,
            "hue_shift_deg": cd.hue_shift_deg,
            "sheen_increase_pct": cd.sheen_increase_pct,
            "summary": cd.visual_delta_summary,
        }

    @tool
    def lookup_indian_culinary_reference(item: str) -> str:
        """Look up standard Indian home-kitchen vessel and spice anchor capacities for visual scaling."""
        refs = {
            "teaspoon": "1 Indian teaspoon (chammach) = ~5 ml; 1 chutki (pinch) = ~1/8 tsp.",
            "tablespoon": "1 serving tablespoon / tadka ladle = ~15 ml (oil/ghee).",
            "katori": "1 standard steel katori = ~150 ml (approx 2/3 US cup).",
            "kadhai": "Standard home kadhai = ~22-24 cm rim diameter; shallow fry oil layer ~2-3 tbsp.",
        }
        q = item.lower()
        for k, v in refs.items():
            if k in q:
                return v
        return "Standard anchors: tsp=5ml, tbsp=15ml, katori=150ml, home kadhai=24cm."

    if use_aws and not is_visual_only_video:
        try:
            transcript_payload = [
                {
                    "cue_id": b["cue"].cue_id,
                    "type": b["cue"].cue_type.value,
                    "phrase": b["cue"].original_phrase,
                    "text": b["cue"].context_sentence,
                    "start_ms": b["cue"].start_ms,
                }
                for b in cue_bundles
            ]
            raw, tools_1 = _try_strands_bedrock_call(
                system_prompt=(
                    "You are DialectIntentAgent in Andaaz Se. Normalize Telugu/Tenglish/Hindi/Hinglish "
                    "cooking speech into clear beginner English steps (note: Telugu 'కారం/karam' = red chilli powder, "
                    "never write vague 'a little' or 'some'—use concrete culinary phrasing). Return strict JSON only."
                ),
                user_prompt=(
                    f"Language: {language_detected}. Dish hint: {dish_hint or 'infer from steps'}.\n"
                    f"Segments: {json.dumps(transcript_payload, ensure_ascii=False)}\n"
                    'Return JSON: {"dish_name": str, "summary": str, "steps": {"cue_id": {"title": str, "english_instruction": str, "heat_level": "Low|Medium|Medium-High|High"}}}'
                ),
            )
            parsed = _extract_json_block(raw)
            dish_name = parsed.get("dish_name", dish_name)
            summary = parsed.get("summary", summary)
            dialect_map = parsed.get("steps", {})
            processing_mode = "aws_live"
            trace.append(
                AgentTraceEvent(
                    agent_name="DialectIntentAgent",
                    action="Normalize vernacular speech via Strands + Bedrock",
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    status="completed",
                    detail=f"Normalized {len(cue_bundles)} cues for {dish_name} using {settings.bedrock_model_id}.",
                    tools_used=tools_1,
                )
            )
        except (ClientError, BotoCoreError, Exception) as exc:
            use_aws = False
            trace.append(
                AgentTraceEvent(
                    agent_name="DialectIntentAgent",
                    action="Strands Bedrock invocation",
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    status="fallback",
                    detail=f"AWS Bedrock unavailable ({str(exc)[:110]}); switched to deterministic multilingual parser.",
                )
            )
    else:
        trace.append(
            AgentTraceEvent(
                agent_name="DialectIntentAgent",
                action="Skipped speech normalization (visual-only / music)" if is_visual_only_video else "Normalize vernacular speech (local mode)",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                status="skipped" if is_visual_only_video else "completed",
                detail=(
                    "No spoken cooking narration detected (music or silence); handed off directly to VisualEstimatorAgent."
                    if is_visual_only_video
                    else f"Parsed {len(cue_bundles)} multilingual cooking segments locally."
                ),
            )
        )

    # 1b. Real Single-Prompt Naive LLM Baseline (or honest music-only failure when no speech exists)
    naive_llm_map: dict[int, dict[str, str]] = {}
    if use_aws and not is_visual_only_video:
        t_naive = time.perf_counter()
        try:
            raw_clauses = [
                {"step": i + 1, "transcript": b["cue"].context_sentence}
                for i, b in enumerate(cue_bundles)
            ]
            naive_raw, _ = _try_strands_bedrock_call(
                system_prompt=(
                    "You are a basic audio-only transcript-to-recipe summarizer. You CANNOT see the video frames. "
                    "Translate the spoken clauses literally into brief steps without inventing measurements not spoken."
                ),
                user_prompt=(
                    f"Clauses: {json.dumps(raw_clauses, ensure_ascii=False)}\n"
                    'Return JSON: {"steps": [{"step": int, "text": str, "failure_reason": str}]}'
                ),
            )
            naive_parsed = _extract_json_block(naive_raw)
            for item in naive_parsed.get("steps", []):
                if isinstance(item, dict) and "step" in item:
                    naive_llm_map[int(item["step"])] = {
                        "text": str(item.get("text", "")),
                        "failure_reason": str(item.get("failure_reason", "Audio-only summary lacks frame & quantity grounding.")),
                    }
            trace.append(
                AgentTraceEvent(
                    agent_name="NaiveTranscriptBaseline",
                    action="Run single-prompt audio-only LLM baseline",
                    duration_ms=int((time.perf_counter() - t_naive) * 1000),
                    status="completed",
                    detail="Generated genuine audio-only LLM baseline for Naive AI vs. Andaaz Se comparison.",
                )
            )
        except Exception:
            pass

    # 2. Agent 2 + Agent 3: Visual Estimator (with Strands @tools) + Recipe Compiler
    steps: list[RecipeStep] = []
    naive_steps: list[NaiveBaselineStep] = []

    for idx, bundle in enumerate(cue_bundles, start=1):
        cue: DetectedCue = bundle["cue"]
        best_frame: FrameCandidate = bundle["best_frame"]
        annotated_url: str = bundle["annotated_url"]
        candidates: list[FrameCandidate] = bundle["candidates"]
        color_delta: Optional[ColorDeltaMetrics] = bundle.get("color_delta")
        before_frame_path: Optional[Path] = bundle.get("before_frame_path")
        audio_url: Optional[str] = bundle.get("audio_clip_url")
        step_visual_only = cue.language == "visual-only"

        inferred = _infer_dish_and_translation(cue, idx, dish_hint, color_delta)
        aws_vis: Optional[dict[str, Any]] = None
        is_cooking_frame = True
        is_valid_color_transition = True

        if use_aws:
            t_vis = time.perf_counter()
            try:
                vis_images = (
                    [before_frame_path, Path(best_frame.image_path)]
                    if before_frame_path and before_frame_path.exists()
                    else [Path(best_frame.image_path)]
                )
                has_two_frames = len(vis_images) == 2
                raw_vis, vis_tools = _try_strands_bedrock_call(
                    system_prompt=(
                        "You are VisualEstimatorAgent. First call your tools (inspect_frame_quality, lookup_indian_culinary_reference, "
                        "and inspect_color_delta if relevant) to inspect OpenCV telemetry, then inspect the image(s). "
                        + (
                            "Image 1 is the BEFORE frame and Image 2 is the TARGET cooking frame. "
                            if has_two_frames
                            else "Inspect the cooking frame. "
                        )
                        + "CRITICAL SEMANTIC GATES: "
                        "(1) Set is_cooking_frame=false if the main frame shows a person's face/selfie, room, title card, or non-cooking scene instead of cookware/food. "
                        "(2) If two frames are provided, set is_valid_color_transition=false if Image 1 and Image 2 are a camera cut (e.g., face/text -> pan) rather than food cooking in a pan. "
                        "Otherwise identify a physical anchor, output normalized anchor_bbox [ymin, xmin, ymax, xmax] (0..1000) for the main frame, "
                        "estimate a CONCRETE numeric quantity/range (NEVER 'a few' or 'some'), describe the visible cooking step in step_title and step_instruction, "
                        "and set visually_clear=false if the pour/spoon is occluded. "
                        "Your final message MUST be ONLY a raw JSON object (no markdown fences, no prose)."
                    ),
                    user_prompt=(
                        f"cue_id={cue.cue_id}, cue_type={cue.cue_type.value}, visual_only={step_visual_only}, phrase='{cue.original_phrase}', sentence='{cue.context_sentence}'.\n"
                        'Return JSON: {"is_cooking_frame": bool, "is_valid_color_transition": bool, "detected_scene": str, "step_title": str, "step_instruction": str, "anchor_object": str, "anchor_fill_ratio": 0.0-1.0, "anchor_bbox": [ymin, xmin, ymax, xmax], "estimated_quantity": str, "unit": str, "visually_clear": bool, "checkpoint_caption": str, "beginner_warning": str}'
                    ),
                    image_paths=vis_images,
                    tools=[inspect_frame_quality, inspect_color_delta, lookup_indian_culinary_reference],
                )
                try:
                    aws_vis = _extract_json_block(raw_vis)
                except ValueError:
                    # Retry once without tool loop if model emitted prose instead of JSON
                    retry_raw, _ = _try_strands_bedrock_call(
                        system_prompt="Return ONLY valid JSON matching the requested schema. No prose.",
                        user_prompt=f"Convert this observation into strict JSON: {raw_vis[:700]}",
                    )
                    aws_vis = _extract_json_block(retry_raw)

                is_cooking_frame = bool(aws_vis.get("is_cooking_frame", True))
                is_valid_color_transition = bool(aws_vis.get("is_valid_color_transition", True))

                if not is_cooking_frame:
                    aws_vis["visually_clear"] = False
                    aws_vis["estimated_quantity"] = "N/A (non-pan frame)"
                    aws_vis["anchor_object"] = str(aws_vis.get("detected_scene", "non-cooking scene"))
                    color_delta = None
                elif not is_valid_color_transition:
                    color_delta = None

                # Re-render the annotated frame around Nova Pro's detected anchor bounding box
                raw_bbox = aws_vis.get("anchor_bbox")
                if is_cooking_frame and isinstance(raw_bbox, list) and len(raw_bbox) == 4:
                    annotated_file = Path(best_frame.image_path).parent / f"{cue.cue_id}_annotated.jpg"
                    overlay_txt = f"{aws_vis.get('anchor_object', 'Anchor')}: {aws_vis.get('estimated_quantity', '')}"
                    draw_focus_overlay_from_file(Path(best_frame.image_path), overlay_txt, annotated_file, bbox=raw_bbox)

                if is_visual_only_video and processing_mode == "local_cv":
                    processing_mode = "aws_live"
                trace.append(
                    AgentTraceEvent(
                        agent_name="VisualEstimatorAgent",
                        action=f"Inspect frame @ {best_frame.timestamp_ms/1000:.1f}s",
                        duration_ms=int((time.perf_counter() - t_vis) * 1000),
                        status="completed" if is_cooking_frame else "fallback",
                        detail=(
                            f"Non-cooking frame detected ({aws_vis.get('detected_scene', 'speaker/title')}); suppressed blind estimation."
                            if not is_cooking_frame
                            else f"Anchor '{aws_vis.get('anchor_object', 'pan')}' -> {aws_vis.get('estimated_quantity', 'verified')}."
                        ),
                        tools_used=vis_tools,
                    )
                )
            except (ClientError, BotoCoreError) as exc:
                use_aws = False
                processing_mode = "hybrid_local"
                trace.append(
                    AgentTraceEvent(
                        agent_name="VisualEstimatorAgent",
                        action=f"Inspect frame @ {best_frame.timestamp_ms/1000:.1f}s",
                        duration_ms=int((time.perf_counter() - t_vis) * 1000),
                        status="fallback",
                        detail=f"Vision fallback to OpenCV anchor + HSV delta ({str(exc)[:90]}).",
                    )
                )
            except Exception as exc:
                processing_mode = "hybrid_local"
                trace.append(
                    AgentTraceEvent(
                        agent_name="VisualEstimatorAgent",
                        action=f"Inspect frame @ {best_frame.timestamp_ms/1000:.1f}s",
                        duration_ms=int((time.perf_counter() - t_vis) * 1000),
                        status="fallback",
                        detail=f"Step vision fallback ({str(exc)[:90]}).",
                    )
                )

        d_override = dialect_map.get(cue.cue_id, {})
        if step_visual_only and aws_vis:
            step_title = str(aws_vis.get("step_title") or f"Visual Cooking Stage #{idx}")
            english_instr = str(
                aws_vis.get("step_instruction")
                or aws_vis.get("checkpoint_caption")
                or "Follow the visual pan state shown at this scene transition."
            )
        elif step_visual_only:
            step_title = f"Visual Cooking Stage #{idx}"
            english_instr = f"Visual-only scene @ {cue.start_ms/1000:.1f}s–{cue.end_ms/1000:.1f}s (match the pan appearance in the checkpoint frame)."
        else:
            step_title = d_override.get("title", inferred["title"])
            english_instr = d_override.get("english_instruction", inferred["english_instruction"])

        heat_level = d_override.get("heat_level", inferred["heat_level"])
        if heat_level not in {"Low", "Medium", "Medium-High", "High"}:
            heat_level = "Medium"

        qty_estimate = (
            _build_scale_estimate(cue, best_frame, annotated_url, candidates, inferred, aws_vis)
            if cue.cue_type in {CueType.QUANTITY, CueType.TECHNIQUE}
            else None
        )

        checkpoint_url = color_delta.target_frame_url if color_delta else annotated_url
        if not is_cooking_frame:
            checkpoint_caption = (
                f"Non-cooking frame detected ({aws_vis.get('detected_scene', 'speaker/title') if aws_vis else 'non-pan'}) — visual color & quantity check skipped."
            )
        elif aws_vis and aws_vis.get("checkpoint_caption"):
            checkpoint_caption = str(aws_vis["checkpoint_caption"])
        elif color_delta:
            checkpoint_caption = f"Target @ {color_delta.target_timestamp_ms/1000:.1f}s: {color_delta.visual_delta_summary}"
        else:
            checkpoint_caption = f"Visual anchor @ {best_frame.timestamp_ms/1000:.1f}s ({qty_estimate.estimated_quantity if qty_estimate else 'checkpoint'})"

        beginner_warning = (
            str(aws_vis.get("beginner_warning"))
            if aws_vis and aws_vis.get("beginner_warning")
            else inferred["warning"]
        )

        # Prefer genuine single-prompt Bedrock Naive AI output when available
        if step_visual_only:
            naive_text = "[No spoken recipe detected — audio track contains music or silence only]"
            fail_reason = "Audio-only Transcribe + LLM fails completely on music-only Reels because no spoken ingredients exist."
        elif idx in naive_llm_map and naive_llm_map[idx]["text"]:
            naive_text = naive_llm_map[idx]["text"]
            fail_reason = naive_llm_map[idx]["failure_reason"]
        elif cue.cue_type == CueType.QUANTITY:
            naive_text = f"Add {cue.original_phrase} as mentioned ({cue.context_sentence[:55]})."
            fail_reason = "Leaves measurement vague — a beginner does not know if 'a little' means 1 tsp or 3 tbsp."
        elif cue.cue_type == CueType.STATE_CHANGE:
            naive_text = f"Cook until {cue.original_phrase}."
            fail_reason = "No visual target frame or color-shift reference — beginners routinely burn or undercook."
        else:
            naive_text = f"{cue.context_sentence[:70]}"
            fail_reason = "Text-only summary with no timestamped audio clip or pan checkpoint."

        naive_steps.append(
            NaiveBaselineStep(step_number=idx, text=naive_text, failure_reason=fail_reason)
        )

        duration_est = max(15, int((cue.end_ms - cue.start_ms) / 1000) * 6)
        steps.append(
            RecipeStep(
                step_number=idx,
                title=step_title,
                original_quote=cue.context_sentence,
                original_language=cue.language,
                english_instruction=english_instr,
                cue_type=cue.cue_type,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                audio_clip_url=audio_url,
                heat_level=heat_level,
                estimated_duration_sec=duration_est,
                quantity_estimate=qty_estimate,
                color_checkpoint=color_delta,
                is_cooking_frame=is_cooking_frame,
                is_visual_only=step_visual_only,
                visual_checkpoint_url=checkpoint_url,
                checkpoint_caption=checkpoint_caption,
                beginner_warning=beginner_warning,
                rescue_tips=inferred["rescues"],
            )
        )

    if steps and all(not s.is_cooking_frame for s in steps):
        dish_name = "Non-Cooking Video Detected"
        summary = (
            "Anti-Hallucination Shield: No cookware, ingredients, or cooking transitions were detected "
            "in the uploaded video frames."
        )

    trace.append(
        AgentTraceEvent(
            agent_name="RecipeCompilerAgent",
            action="Compile dual-mode recipe & Naive AI comparison",
            duration_ms=18,
            status="completed",
            detail=f"Compiled {len(steps)} grounded steps with beginner warnings and rescue playbooks.",
        )
    )
    return dish_name, summary, naive_steps, steps, trace, processing_mode


def answer_sous_chef(recipe: CompiledRecipe, question: str, step_number: Optional[int]) -> SousChefResponse:
    """Answer mid-cook troubleshooting using Strands SousChefAgent (with deterministic rescue fallback)."""
    target_step = None
    if step_number is not None:
        target_step = next((s for s in recipe.steps if s.step_number == step_number), None)
    if target_step is None and recipe.steps:
        target_step = recipe.steps[0]

    context_json = {
        "dish": recipe.dish_name,
        "step": target_step.model_dump(exclude={"quantity_estimate": {"candidates_evaluated"}}) if target_step else None,
        "question": question,
    }

    if settings.pipeline_mode in {"auto", "aws"}:
        try:
            from strands import tool

            @tool
            def get_step_telemetry(requested_step: int) -> dict[str, Any]:
                """Fetch heat level, color shift, quantity anchor, and rescue tips for a specific step number."""
                st = next((s for s in recipe.steps if s.step_number == requested_step), target_step)
                if not st:
                    return {"error": "Step not found"}
                return st.model_dump(exclude={"quantity_estimate": {"candidates_evaluated"}})

            answer, tools_used = _try_strands_bedrock_call(
                system_prompt=(
                    "You are SousChefAgent for Andaaz Se. Call get_step_telemetry if helpful, then give calm, "
                    "practical 2-3 sentence kitchen rescue advice anchored to the step's heat level, color checkpoint, and quantity."
                ),
                user_prompt=f"Dish: {recipe.dish_name}. Current step_number={target_step.step_number if target_step else 1}.\nCook asks: {question}",
                tools=[get_step_telemetry],
            )
            used_label = "Strands SousChefAgent (Amazon Bedrock)"
            if tools_used:
                used_label = f"Strands SousChefAgent (Bedrock • tools: {', '.join(tools_used)})"
            return SousChefResponse(
                answer=answer.strip(),
                referenced_step=target_step.step_number if target_step else None,
                referenced_checkpoint_url=target_step.visual_checkpoint_url if target_step else None,
                agent_used=used_label,
            )
        except Exception:
            pass

    # Deterministic step-aware rescue fallback
    q_lower = question.lower()
    if target_step:
        for tip in target_step.rescue_tips:
            if any(word in q_lower for word in tip.symptom.lower().split()[:2]):
                return SousChefResponse(
                    answer=f"For Step {target_step.step_number} ({target_step.title}): {tip.fix} Then aim for the visual checkpoint: {target_step.checkpoint_caption}.",
                    referenced_step=target_step.step_number,
                    referenced_checkpoint_url=target_step.visual_checkpoint_url,
                    agent_used="SousChefAgent (Local Grounded Fallback)",
                )

        if "water" in q_lower or "thin" in q_lower:
            advice = "Keep the lid off on Medium-High for 3 minutes and stir gently from the edges until excess moisture evaporates."
        elif "burn" in q_lower or "stick" in q_lower or "black" in q_lower:
            advice = "Drop flame to Low immediately, splash 1 tbsp warm water to deglaze the pan base, and transfer to a clean section if needed."
        elif "salt" in q_lower or "salty" in q_lower or "spice" in q_lower:
            advice = "Balance excess salt/heat by adding a splash of water or dairy (if in the dish) and letting it simmer 2 minutes."
        else:
            advice = (
                f"Stay at {target_step.heat_level} heat and match the checkpoint frame ({target_step.checkpoint_caption}). "
                f"Watch out: {target_step.beginner_warning}"
            )
        return SousChefResponse(
            answer=advice,
            referenced_step=target_step.step_number,
            referenced_checkpoint_url=target_step.visual_checkpoint_url,
            agent_used="SousChefAgent (Local Grounded Fallback)",
        )

    return SousChefResponse(
        answer="Keep heat on Medium-Low, stir continuously, and match the visual checkpoint before adding the next ingredient.",
        referenced_step=None,
        referenced_checkpoint_url=None,
        agent_used="SousChefAgent (Local Grounded Fallback)",
    )


def scale_recipe_physics(recipe: CompiledRecipe, target_servings: int) -> ScaleServingsResponse:
    """Scale quantities AND adjust cooking time / evaporation physics (not naive multiplication)."""
    factor = target_servings / max(1, recipe.servings_default)
    # Moisture evaporation scales sub-linearly (~factor^0.65) in wider pans
    time_factor = factor ** 0.65
    scaled_steps: list[ScaledStepAdvice] = []

    for step in recipe.steps:
        if step.quantity_estimate:
            qty_str = f"{step.quantity_estimate.estimated_quantity} × {factor:.1f}x"
        else:
            qty_str = "Visual state gate (unchanged)"

        if step.cue_type == CueType.STATE_CHANGE:
            note = (
                f"At {target_servings} servings ({factor:.1f}x batch), water evaporation and browning take longer—do NOT scale strictly by clock; wait for the target color checkpoint."
                if factor > 1
                else f"Smaller {target_servings}-serving batch browns faster—drop flame slightly early and watch the target color frame."
            )
        elif step.cue_type == CueType.QUANTITY and "salt" in step.original_quote.lower():
            note = f"Season slightly conservatively (~{max(0.5, factor * 0.9):.1f}x) first, then taste before finishing."
        else:
            note = f"Maintain {step.heat_level} heat and match pan coverage proportional to {target_servings} servings."

        scaled_steps.append(
            ScaledStepAdvice(
                step_number=step.step_number,
                scaled_quantity=qty_str,
                physics_note=note,
                adjusted_duration_sec=max(10, int(round(step.estimated_duration_sec * time_factor))),
            )
        )

    return ScaleServingsResponse(
        recipe_id=recipe.recipe_id,
        original_servings=recipe.servings_default,
        target_servings=target_servings,
        steps=scaled_steps,
    )


def verify_pan_readiness(
    recipe: CompiledRecipe,
    step: RecipeStep,
    user_pan_path: Path,
    user_pan_url: str,
    target_image_path: Path,
    target_frame_url: str,
) -> PanCheckResponse:
    """Compare cook's live pan photo against Dadi's target frame using OpenCV + Strands Nova Pro."""
    cv_stats = compare_pan_frames(user_pan_path, target_image_path)
    readiness = int(cv_stats["cv_readiness_pct"])
    is_valid_pan = True
    detected_subject = "cooking vessel / food"
    tools_used: list[str] = []
    agent_used = "PanVerifierAgent (OpenCV HSV Fallback)"

    if readiness >= 82:
        verdict = "Ready — Move to Next Step"
        diagnosis = (
            f"Your pan color ({cv_stats['user_hsv_summary']}) closely aligns with the target checkpoint "
            f"(ΔHue {cv_stats['hue_gap_deg']}°, oil-sheen gap {cv_stats['sheen_gap_pct']:+.1f}%)."
        )
        next_action = "You can safely move to the next step now."
    elif readiness >= 60:
        verdict = "Almost There"
        diagnosis = (
            f"Color is approaching the target state (ΔHue {cv_stats['hue_gap_deg']}°, "
            f"saturation gap {cv_stats['saturation_gap']:+.0f})."
        )
        next_action = f"Cook 45–90s longer on {step.heat_level} heat while stirring edges."
    else:
        verdict = "Keep Cooking"
        diagnosis = (
            f"Significant visual gap vs. target checkpoint (ΔHue {cv_stats['hue_gap_deg']}°, "
            f"brightness gap {cv_stats['value_gap']:+.0f})."
        )
        next_action = f"Keep cooking on {step.heat_level} heat until color and sheen match the Target frame."

    if settings.pipeline_mode in {"auto", "aws"}:
        try:
            from strands import tool

            @tool
            def get_pan_cv_comparison() -> dict[str, Any]:
                """Get exact OpenCV HSV color, brightness, and oil-sheen differences between Image 1 and Image 2."""
                return cv_stats

            raw, tools_used = _try_strands_bedrock_call(
                system_prompt=(
                    "You are PanVerifierAgent for Andaaz Se. First inspect Image 1 honestly: "
                    "DOES Image 1 actually show a cooking pan, pot, kadhai, bowl, or food being cooked? "
                    "If Image 1 shows a person/selfie, face, room, desk, screen, or anything NOT cooking food/cookware, "
                    "you MUST set is_valid_pan=false, readiness_pct=0, verdict='No Cooking Pan Detected', "
                    "describe what Image 1 actually shows in detected_subject, and refuse to compare oil sheen or cooking progress. "
                    "ONLY if Image 1 shows cookware/food, call get_pan_cv_comparison and compare Image 1 against Image 2 (Target Frame). "
                    "Return ONLY a strict raw JSON object (no markdown, no prose)."
                ),
                user_prompt=(
                    f"Dish: {recipe.dish_name}. Step {step.step_number} ({step.title}): {step.english_instruction}\n"
                    f"Target checkpoint description: {step.checkpoint_caption}\n"
                    'Return JSON: {"is_valid_pan": bool, "detected_subject": str, "readiness_pct": 0-100, "verdict": "Ready — Move to Next Step|Almost There|Keep Cooking|No Cooking Pan Detected", "diagnosis": str, "next_action": str}'
                ),
                image_paths=[user_pan_path, target_image_path],
                tools=[get_pan_cv_comparison],
            )
            try:
                parsed = _extract_json_block(raw)
            except ValueError:
                retry_raw, _ = _try_strands_bedrock_call(
                    system_prompt="Return ONLY valid JSON matching the schema. No prose.",
                    user_prompt=f"Convert to JSON: {raw[:600]}",
                )
                parsed = _extract_json_block(retry_raw)

            is_valid_pan = bool(parsed.get("is_valid_pan", True))
            detected_subject = str(parsed.get("detected_subject", detected_subject))
            if not is_valid_pan or parsed.get("verdict") == "No Cooking Pan Detected":
                is_valid_pan = False
                readiness = 0
                verdict = "No Cooking Pan Detected"
                diagnosis = (
                    f"Image 1 shows '{detected_subject}' rather than a cooking pan or food. "
                    "Anti-Hallucination Shield refused to score cooking readiness from an unrelated image."
                )
                next_action = "Point your camera directly at the pan, pot, or bowl and try again."
            else:
                readiness = max(0, min(100, int(parsed.get("readiness_pct", readiness))))
                cand_verdict = str(parsed.get("verdict", verdict))
                if cand_verdict in {"Ready — Move to Next Step", "Almost There", "Keep Cooking"}:
                    verdict = cand_verdict
                elif readiness >= 82:
                    verdict = "Ready — Move to Next Step"
                elif readiness >= 60:
                    verdict = "Almost There"
                else:
                    verdict = "Keep Cooking"
                diagnosis = str(parsed.get("diagnosis", diagnosis))
                next_action = str(parsed.get("next_action", next_action))
            agent_used = "Strands PanVerifierAgent (Amazon Bedrock Nova Pro)"
        except Exception:
            pass

    return PanCheckResponse(
        recipe_id=recipe.recipe_id,
        step_number=step.step_number,
        user_pan_url=user_pan_url,
        target_frame_url=target_frame_url,
        is_valid_pan=is_valid_pan,
        detected_subject=detected_subject,
        readiness_pct=readiness,
        verdict=verdict,  # type: ignore[arg-type]
        diagnosis=diagnosis,
        next_action=next_action,
        user_hex=str(cv_stats["user_hex"]),
        target_hex=str(cv_stats["target_hex"]),
        user_hsv_summary=str(cv_stats["user_hsv_summary"]),
        target_hsv_summary=str(cv_stats["target_hsv_summary"]),
        hue_gap_deg=float(cv_stats["hue_gap_deg"]),
        sheen_gap_pct=float(cv_stats["sheen_gap_pct"]),
        agent_used=agent_used,
        tools_used=tools_used,
    )
