"""End-to-end orchestration pipeline for Andaaz Se."""

from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from app.config import settings
from app.schemas import (
    AgentTraceEvent,
    CompiledRecipe,
    CueType,
    DetectedCue,
    PipelineMetrics,
    TranscriptSegment,
)
from app.services.agents_pipeline import run_multi_agent_compilation
from app.services.cue_detector import detect_cues
from app.services.frame_analyzer import (
    compute_color_delta,
    get_video_duration_sec,
    select_sharpest_frame,
    slice_audio_clip,
)
from app.services.transcribe_service import (
    parse_aws_transcribe_json,
    parse_vtt_or_srt,
    transcribe_with_aws,
)


def _detect_scene_fallback_segments(video_path: Path, duration_sec: float, language: str) -> list[TranscriptSegment]:
    """Fallback when neither AWS Transcribe nor local .vtt/.srt subtitles exist."""
    cmd = [
        "ffmpeg",
        "-i",
        str(video_path),
        "-vf",
        "select='gt(scene,0.22)',showinfo",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    timestamps_ms: list[int] = [1500]
    for line in proc.stderr.splitlines():
        if "pts_time:" in line:
            try:
                part = line.split("pts_time:")[1].split()[0]
                ms = int(float(part) * 1000)
                if ms - timestamps_ms[-1] >= 4000:
                    timestamps_ms.append(ms)
            except (IndexError, ValueError):
                continue

    if len(timestamps_ms) < 3 and duration_sec > 8:
        step = int((duration_sec * 1000) / 4)
        timestamps_ms = [max(1000, step * i) for i in range(1, 4)]

    # Visual-only scene segments (never invent fake spoken Telugu/Hindi quotes)
    segments: list[TranscriptSegment] = []
    total_ms = int(max(duration_sec, 6.0) * 1000)
    for idx, ts in enumerate(timestamps_ms[:5]):
        end_ms = timestamps_ms[idx + 1] if idx + 1 < len(timestamps_ms) else total_ms
        end_ms = max(ts + 2500, min(end_ms, total_ms))
        segments.append(
            TranscriptSegment(
                segment_id=idx + 1,
                text=f"[Visual-only cooking scene @ {ts/1000:.1f}s–{end_ms/1000:.1f}s — no spoken recipe narration detected]",
                start_ms=ts,
                end_ms=min(total_ms, end_ms),
                language="visual-only",
                words=[],
            )
        )
    return segments


def _find_matching_subtitle(video_path: Path) -> Optional[Path]:
    """Look for .vtt or .srt subtitle files matching the video stem."""
    for ext in (".te.vtt", ".hi.vtt", ".en.vtt", ".vtt", ".te.srt", ".hi.srt", ".en.srt", ".srt"):
        candidate = video_path.with_name(f"{video_path.stem}{ext}")
        if candidate.exists():
            return candidate
    for p in video_path.parent.glob(f"{video_path.stem}*.vtt"):
        return p
    for p in video_path.parent.glob(f"{video_path.stem}*.srt"):
        return p
    return None


def _safe_recipe_id(stem: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_")[:40]
    prefix = slug if len(slug) >= 3 else "recipe"
    return f"{prefix}_{uuid.uuid4().hex[:6]}"


def process_video_pipeline(
    video_path: Path,
    language_hint: str = "te-IN",
    dish_hint: Optional[str] = None,
    recipe_id: Optional[str] = None,
    progress_cb: Optional[Callable[[str, int], None]] = None,
) -> CompiledRecipe:
    """Execute the full multimodal Andaaz Se pipeline on a video file."""
    t_start_all = time.perf_counter()
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    def report(stage: str, pct: int) -> None:
        if progress_cb:
            progress_cb(stage, pct)

    report("Extracting audio & running Amazon Transcribe", 18)

    rid = _safe_recipe_id(recipe_id or video_path.stem)
    job_dir = settings.artifacts_dir / rid
    frames_dir = job_dir / "frames"
    audio_dir = job_dir / "audio"
    frames_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    duration_sec = get_video_duration_sec(video_path)
    trace_prefix: list[AgentTraceEvent] = []

    # 1. Speech & Word Timestamp Acquisition
    t_transcribe = time.perf_counter()
    lang_detected = language_hint if language_hint != "auto" else "te-IN"
    segments: list[TranscriptSegment] = []

    cached_aws_json = video_path.with_suffix(".aws_transcribe.json")
    if cached_aws_json.exists():
        payload = json.loads(cached_aws_json.read_text(encoding="utf-8"))
        lang_detected, segments = parse_aws_transcribe_json(payload, fallback_lang=lang_detected)
        trace_prefix.append(
            AgentTraceEvent(
                agent_name="AmazonTranscribe",
                action="Load cached AWS Transcribe word timestamps",
                duration_ms=int((time.perf_counter() - t_transcribe) * 1000),
                status="completed",
                detail=f"Loaded {lang_detected} ({sum(len(s.words) for s in segments)} words) from {cached_aws_json.name}.",
            )
        )
    elif settings.pipeline_mode in {"auto", "aws"} and settings.s3_bucket:
        try:
            lang_detected, segments = transcribe_with_aws(video_path, job_dir, language_hint=language_hint)
            raw_aws = job_dir / "aws_transcribe.json"
            if raw_aws.exists():
                cached_aws_json.write_text(raw_aws.read_text(encoding="utf-8"), encoding="utf-8")
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="AmazonTranscribe",
                    action="Extract speech + word-level timestamps",
                    duration_ms=int((time.perf_counter() - t_transcribe) * 1000),
                    status="completed",
                    detail=f"Detected {lang_detected} with {sum(len(s.words) for s in segments)} timestamped words.",
                )
            )
        except Exception as exc:
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="AmazonTranscribe",
                    action="Extract speech + word-level timestamps",
                    duration_ms=int((time.perf_counter() - t_transcribe) * 1000),
                    status="fallback",
                    detail=f"AWS Transcribe unavailable ({str(exc)[:100]}); using local subtitle/scene fallback.",
                )
            )
    else:
        trace_prefix.append(
            AgentTraceEvent(
                agent_name="AmazonTranscribe",
                action="Check AWS S3 + Transcribe configuration",
                duration_ms=int((time.perf_counter() - t_transcribe) * 1000),
                status="fallback",
                detail="Using local subtitle / FFmpeg scene-transition extraction while AWS account is pending verification.",
            )
        )

    if not segments:
        sub_path = _find_matching_subtitle(video_path)
        if sub_path:
            segments = parse_vtt_or_srt(sub_path, language=lang_detected)
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="SubtitleParser",
                    action=f"Load timestamped captions ({sub_path.name})",
                    duration_ms=15,
                    status="completed",
                    detail=f"Parsed {len(segments)} timestamped clauses from {sub_path.name}.",
                )
            )
        else:
            segments = _detect_scene_fallback_segments(video_path, duration_sec, lang_detected)
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="FFmpegSceneDetector",
                    action="Detect cooking transition timestamps",
                    duration_ms=int((time.perf_counter() - t_transcribe) * 1000),
                    status="completed",
                    detail=f"Extracted {len(segments)} pan-transition segments from video frames.",
                )
            )

    report("Detecting vague quantities & color/state cues", 42)
    # 2. Dual Cue Detection (Quantity + State/Color)
    t_cue = time.perf_counter()
    cues: list[DetectedCue] = detect_cues(segments)
    if not cues:
        lang_detected = "visual-only"
        cues = detect_cues(_detect_scene_fallback_segments(video_path, duration_sec, lang_detected))
        trace_prefix.append(
            AgentTraceEvent(
                agent_name="FFmpegSceneDetector",
                action="Switch to visual-only mode (music / no cooking speech)",
                duration_ms=int((time.perf_counter() - t_cue) * 1000),
                status="fallback",
                detail="Audio contained music or non-cooking speech; extracted visual scene transitions for Nova Pro Vision.",
            )
        )
    elif all(c.language == "visual-only" for c in cues):
        lang_detected = "visual-only"

    # Prioritize QUANTITY and STATE_CHANGE cues over generic TECHNIQUE steps, then keep chronological order
    priority_cues = [c for c in cues if c.cue_type in {CueType.QUANTITY, CueType.STATE_CHANGE}]
    technique_cues = [c for c in cues if c.cue_type == CueType.TECHNIQUE]
    selected_cues = priority_cues[:7]
    if len(selected_cues) < 5:
        selected_cues.extend(technique_cues[: 5 - len(selected_cues)])
    cues = sorted(selected_cues, key=lambda c: c.start_ms)
    trace_prefix.append(
        AgentTraceEvent(
            agent_name="DualCueDetector",
            action="Flag vague quantities & color/state transitions",
            duration_ms=int((time.perf_counter() - t_cue) * 1000),
            status="completed",
            detail=(
                f"Flagged {sum(1 for c in cues if c.cue_type == CueType.QUANTITY)} quantity cues and "
                f"{sum(1 for c in cues if c.cue_type == CueType.STATE_CHANGE)} color/state checkpoints."
            ),
        )
    )

    report("Scoring candidate frames & HSV color deltas", 62)
    # 3. Sharpness Frame Selection, Color Delta & Audio Clip Slicing
    t_cv = time.perf_counter()
    url_frames_prefix = f"/artifacts/{rid}/frames"
    url_audio_prefix = f"/artifacts/{rid}/audio"
    cue_bundles: list[dict] = []
    frames_evaluated = 0
    frames_rejected_blur = 0

    for idx, cue in enumerate(cues):
        best_frame, annotated_url, candidates = select_sharpest_frame(
            video_path=video_path,
            window_start_ms=cue.search_window_start_ms,
            window_end_ms=cue.search_window_end_ms,
            out_dir=frames_dir,
            url_prefix=url_frames_prefix,
            cue_id=cue.cue_id,
            overlay_label=f"{cue.cue_type.value.upper()}: {cue.matched_keyword}",
        )
        if best_frame is None:
            continue

        frames_evaluated += len(candidates)
        frames_rejected_blur += sum(1 for c in candidates if not c.selected)

        color_delta = None
        before_frame_path = None
        if cue.cue_type == CueType.STATE_CHANGE or idx > 0:
            before_ms = max(0, cue.start_ms - 2500)
            target_ms = min(int(duration_sec * 1000) - 300, max(before_ms + 1200, cue.end_ms))
            color_delta = compute_color_delta(
                video_path=video_path,
                before_ms=before_ms,
                target_ms=target_ms,
                out_dir=frames_dir,
                url_prefix=url_frames_prefix,
                cue_id=cue.cue_id,
            )
            if color_delta:
                before_frame_path = frames_dir / Path(color_delta.before_frame_url).name

        audio_url = None
        if cue.language != "visual-only":
            audio_file = audio_dir / f"{cue.cue_id}.mp3"
            slice_audio_clip(video_path, cue.start_ms, cue.end_ms, audio_file)
            audio_url = f"{url_audio_prefix}/{audio_file.name}" if audio_file.exists() else None

        cue_bundles.append(
            {
                "cue": cue,
                "best_frame": best_frame,
                "annotated_url": annotated_url,
                "candidates": candidates,
                "color_delta": color_delta,
                "before_frame_path": before_frame_path,
                "audio_clip_url": audio_url,
            }
        )

    trace_prefix.append(
        AgentTraceEvent(
            agent_name="FrameSharpness&ColorEngine",
            action="Laplacian blur gate + HSV Before/Target delta",
            duration_ms=int((time.perf_counter() - t_cv) * 1000),
            status="completed",
            detail=f"Evaluated {frames_evaluated} candidate frames; rejected {frames_rejected_blur} blurry/suboptimal frames.",
        )
    )

    report("Running Strands multi-agent pipeline (Bedrock Nova Pro)", 80)
    # 4. Strands Multi-Agent Compilation
    video_url = f"/videos/{quote(video_path.name)}"
    dish_name, summary, naive_steps, steps, agent_trace, proc_mode = run_multi_agent_compilation(
        recipe_id=rid,
        dish_hint=dish_hint,
        language_detected=lang_detected,
        video_filename=video_path.name,
        video_url=video_url,
        duration_sec=duration_sec,
        cue_bundles=cue_bundles,
    )

    # 5. Upload final Nova Pro bounding-box annotated frames to S3
    if settings.pipeline_mode in {"auto", "aws"} and settings.s3_bucket:
        report("Syncing grounded keyframes to Amazon S3", 94)
        t_s3 = time.perf_counter()
        try:
            import boto3

            s3 = boto3.client("s3", region_name=settings.aws_region)
            uploaded_keys = 0
            for img_path in sorted(frames_dir.glob("*_annotated.jpg")):
                s3.upload_file(str(img_path), settings.s3_bucket, f"artifacts/{rid}/frames/{img_path.name}")
                uploaded_keys += 1
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="S3ArtifactStore",
                    action="Upload grounded checkpoint keyframes to S3",
                    duration_ms=int((time.perf_counter() - t_s3) * 1000),
                    status="completed",
                    detail=f"Uploaded {uploaded_keys} annotated checkpoint frames to s3://{settings.s3_bucket}/artifacts/{rid}/frames/.",
                )
            )
        except Exception as exc:
            trace_prefix.append(
                AgentTraceEvent(
                    agent_name="S3ArtifactStore",
                    action="Upload grounded checkpoint keyframes to S3",
                    duration_ms=int((time.perf_counter() - t_s3) * 1000),
                    status="fallback",
                    detail=f"Kept frames local ({str(exc)[:80]}).",
                )
            )

    full_trace = trace_prefix + agent_trace
    total_ms = int((time.perf_counter() - t_start_all) * 1000)

    metrics = PipelineMetrics(
        total_cues_detected=len(cues),
        quantity_cues_resolved=sum(1 for s in steps if s.cue_type == CueType.QUANTITY),
        state_cues_resolved=sum(1 for s in steps if s.cue_type == CueType.STATE_CHANGE),
        frames_evaluated=frames_evaluated,
        frames_rejected_blur=frames_rejected_blur,
        naive_vagueness_count=len(naive_steps),
        andaaz_grounded_count=len(steps),
        processing_mode=proc_mode,  # type: ignore[arg-type]
        total_duration_ms=total_ms,
    )

    compiled = CompiledRecipe(
        recipe_id=rid,
        dish_name=dish_name,
        source_video_name=video_path.name,
        language_detected=lang_detected,
        video_url=video_url,
        duration_sec=duration_sec,
        servings_default=2,
        summary=summary,
        naive_baseline=naive_steps,
        steps=steps,
        agent_trace=full_trace,
        metrics=metrics,
    )

    recipe_out = settings.recipes_dir / f"{rid}.json"
    recipe_out.write_text(compiled.model_dump_json(indent=2), encoding="utf-8")
    return compiled
