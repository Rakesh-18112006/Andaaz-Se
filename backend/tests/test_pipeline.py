"""Unit and integration tests for Andaaz Se backend pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.main import _slugify_filename, app
from app.schemas import CompiledRecipe, CueType, PipelineMetrics, RecipeStep, ScaleAnchorEstimate, TranscriptSegment, VerificationStatus, WordToken
from app.services.agents_pipeline import scale_recipe_physics
from app.services.cue_detector import detect_cues
from app.services.frame_analyzer import _normalize_bbox_to_pixels, compare_pan_frames
from app.services.transcribe_service import parse_aws_transcribe_json, parse_vtt_or_srt


def test_slugify_filename_removes_hash_and_unicode() -> None:
    safe, hint = _slugify_filename("చేపల fry  fish fry recipe  #telugufood #shorts (1080p).mp4")
    assert "#" not in safe
    assert " " not in safe
    assert safe.endswith(".mp4")
    assert hint is not None and "fry" in hint.lower()


def test_cue_detector_multilingual_telugu_and_hindi() -> None:
    segments = [
        TranscriptSegment(
            segment_id=1,
            text="పాన్ లో కొంచెం ఆయిల్ వేసి వేడి చేయండి",
            start_ms=1000,
            end_ms=4000,
            language="te-IN",
        ),
        TranscriptSegment(
            segment_id=2,
            text="ఆనియన్స్ గోల్డెన్ బ్రౌన్ వచ్చేదాకా ఫ్రై చేసుకోండి",
            start_ms=4500,
            end_ms=8000,
            language="te-IN",
        ),
        TranscriptSegment(
            segment_id=3,
            text="अब कढ़ाई में थोड़ा सा घी डालें और रंग बदलने तक भूनें",
            start_ms=8500,
            end_ms=12000,
            language="hi-IN",
        ),
        TranscriptSegment(
            segment_id=4,
            text="కామెంట్ బాక్స్ లో కామెంట్ చేసి షేర్ చేయండి",
            start_ms=12500,
            end_ms=15000,
            language="te-IN",
        ),
    ]
    cues = detect_cues(segments)
    assert len(cues) == 4  # seg 3 yields both quantity & state_change; seg 4 banter ignored
    assert [c.cue_type for c in cues] == [
        CueType.QUANTITY,
        CueType.STATE_CHANGE,
        CueType.QUANTITY,
        CueType.STATE_CHANGE,
    ]


def test_parse_aws_transcribe_json_word_timestamps() -> None:
    payload = {
        "results": {
            "language_code": "te-IN",
            "items": [
                {"type": "pronunciation", "start_time": "1.2", "end_time": "1.5", "alternatives": [{"content": "కొంచెం", "confidence": "0.91"}]},
                {"type": "pronunciation", "start_time": "1.55", "end_time": "1.9", "alternatives": [{"content": "నూనె", "confidence": "0.88"}]},
                {"type": "punctuation", "alternatives": [{"content": "."}]},
            ],
        }
    }
    lang, segs = parse_aws_transcribe_json(payload)
    assert lang == "te-IN"
    assert len(segs) == 1
    assert segs[0].text == "కొంచెం నూనె."
    assert segs[0].words[0].start_ms == 1200
    assert segs[0].words[1].end_ms == 1900


def test_parse_vtt_rolling_youtube_captions(tmp_path: Path) -> None:
    vtt = tmp_path / "sample.te.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:02.000 --> 00:00:04.000\nకొంచెం<00:00:02.500><c> ఆయిల్</c><00:00:03.200><c> వేసుకోండి</c>\n",
        encoding="utf-8",
    )
    segs = parse_vtt_or_srt(vtt, language="te-IN")
    assert len(segs) == 1
    assert "కొంచెం ఆయిల్ వేసుకోండి" in segs[0].text
    assert len(segs[0].words) == 3


def test_bbox_normalization_handles_1000_and_unit_scales() -> None:
    x1, y1, x2, y2 = _normalize_bbox_to_pixels([200, 250, 700, 750], 1000, 500)
    assert (x1, y1, x2, y2) == (250, 100, 750, 350)

    ux1, uy1, ux2, uy2 = _normalize_bbox_to_pixels([0.2, 0.25, 0.7, 0.75], 1000, 500)
    assert (ux1, uy1, ux2, uy2) == (250, 100, 750, 350)


def test_physics_scaling_non_linear_evaporation() -> None:
    recipe = CompiledRecipe(
        recipe_id="test_1",
        dish_name="Test Dish",
        source_video_name="test.mp4",
        language_detected="te-IN",
        video_url="/videos/test.mp4",
        duration_sec=30.0,
        servings_default=2,
        summary="Test",
        naive_baseline=[],
        steps=[
            RecipeStep(
                step_number=1,
                title="Roast Onions",
                original_quote="గోల్డెన్ బ్రౌన్ వచ్చేదాకా",
                original_language="te-IN",
                english_instruction="Sauté until golden brown",
                cue_type=CueType.STATE_CHANGE,
                start_ms=1000,
                end_ms=5000,
                heat_level="Medium",
                estimated_duration_sec=60,
                visual_checkpoint_url="/artifacts/x.jpg",
                checkpoint_caption="Golden",
                beginner_warning="Stir",
                rescue_tips=[],
            )
        ],
        agent_trace=[],
        metrics=PipelineMetrics(
            total_cues_detected=1,
            quantity_cues_resolved=0,
            state_cues_resolved=1,
            frames_evaluated=5,
            frames_rejected_blur=4,
            naive_vagueness_count=1,
            andaaz_grounded_count=1,
            processing_mode="local_cv",
            total_duration_ms=100,
        ),
    )
    scaled = scale_recipe_physics(recipe, target_servings=4)
    # 2x servings -> factor^0.65 (~1.57x) rather than naive 2.0x (120s)
    assert 85 <= scaled.steps[0].adjusted_duration_sec <= 105


def test_api_health_and_recipes() -> None:
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/recipes").status_code == 200
    assert client.get("/api/jobs/nonexistent_job").status_code == 404


def test_compare_pan_frames_detects_identical_vs_different(tmp_path: Path) -> None:
    raw_img = np.full((240, 240, 3), (220, 230, 240), dtype=np.uint8)  # pale/white
    cooked_img = np.full((240, 240, 3), (20, 95, 185), dtype=np.uint8)  # deep amber brown (BGR)
    p1 = tmp_path / "raw.jpg"
    p2 = tmp_path / "cooked.jpg"
    cv2.imwrite(str(p1), raw_img)
    cv2.imwrite(str(p2), cooked_img)

    same = compare_pan_frames(p2, p2)
    diff = compare_pan_frames(p1, p2)
    assert same["cv_readiness_pct"] >= 95
    assert diff["cv_readiness_pct"] < same["cv_readiness_pct"]
    assert diff["hue_gap_deg"] > 0


def test_visual_only_music_mode_never_fabricates_quotes() -> None:
    from app.services.orchestrator import _detect_scene_fallback_segments

    # Create a tiny synthetic 2-frame/duration check using existing test video if present
    vids = list((BACKEND_DIR.parent / "test_videos").glob("*.mp4"))
    if not vids:
        return
    segs = _detect_scene_fallback_segments(vids[0], duration_sec=20.0, language="te-IN")
    assert len(segs) >= 1
    assert all(s.language == "visual-only" for s in segs)
    assert all("కొంచెం" not in s.text for s in segs)
    cues = detect_cues(segs)
    assert all(c.language == "visual-only" for c in cues)
