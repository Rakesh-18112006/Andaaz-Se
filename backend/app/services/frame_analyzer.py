"""Video frame extraction, sharpness gating, and HSV color/sheen delta analysis."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np

from app.schemas import ColorDeltaMetrics, FrameCandidate


def get_video_duration_sec(video_path: Path) -> float:
    """Return video duration in seconds using OpenCV or ffprobe."""
    cap = cv2.VideoCapture(str(video_path))
    if cap.isOpened():
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        cap.release()
        if frames > 0 and fps > 0:
            return round(float(frames / fps), 2)

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return round(float(proc.stdout.strip()), 2)
    except ValueError:
        return 0.0


def extract_audio_wav(video_path: Path, output_wav: Path) -> Path:
    """Extract 16kHz mono WAV for speech transcription."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_wav),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return output_wav


def slice_audio_clip(video_path: Path, start_ms: int, end_ms: int, output_mp3: Path) -> Path:
    """Slice exact spoken clip [start_ms, end_ms] for click-to-hear playback."""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    start_sec = max(0.0, start_ms / 1000.0)
    duration_sec = max(1.0, (end_ms - start_ms) / 1000.0)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_sec:.2f}",
        "-t",
        f"{duration_sec:.2f}",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "libmp3lame",
        "-q:a",
        "4",
        str(output_mp3),
    ]
    subprocess.run(cmd, capture_output=True, check=False)
    return output_mp3


def _read_frame_at_ms(video_path: Path, timestamp_ms: int) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0, timestamp_ms))
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return None
    return frame


def _score_frame(frame: np.ndarray) -> Tuple[float, float, float]:
    """Compute Laplacian sharpness, mean brightness, and edge density."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    edges = cv2.Canny(gray, 60, 150)
    edge_density = float(np.mean(edges > 0))
    return round(lap_var, 2), round(brightness, 2), round(edge_density, 4)


def _normalize_bbox_to_pixels(
    bbox: list[float] | None, width: int, height: int
) -> tuple[int, int, int, int]:
    """Convert normalized [ymin, xmin, ymax, xmax] (0..1 or 0..1000) to pixel coords."""
    if not bbox or len(bbox) != 4:
        return int(width * 0.16), int(height * 0.24), int(width * 0.84), int(height * 0.82)

    ymin, xmin, ymax, xmax = [float(v) for v in bbox]
    scale = 1000.0 if max(abs(ymin), abs(xmin), abs(ymax), abs(xmax)) > 1.5 else 1.0
    x1 = max(8, min(width - 24, int((xmin / scale) * width)))
    y1 = max(32, min(height - 24, int((ymin / scale) * height)))
    x2 = max(x1 + 20, min(width - 8, int((xmax / scale) * width)))
    y2 = max(y1 + 20, min(height - 8, int((ymax / scale) * height)))
    return x1, y1, x2, y2


def draw_focus_overlay_from_file(
    source_image_path: Path,
    label: str,
    out_path: Path,
    bbox: list[float] | None = None,
) -> None:
    """Load an image and draw a bounding-box focus overlay around the detected anchor."""
    frame = cv2.imread(str(source_image_path))
    if frame is None:
        return
    _draw_focus_overlay(frame, label, out_path, bbox=bbox)


def _draw_focus_overlay(
    frame: np.ndarray,
    label: str,
    out_path: Path,
    bbox: list[float] | None = None,
) -> None:
    """Annotate the detected cooking pan/spoon ROI to visualize grounding."""
    annotated = frame.copy()
    h, w = annotated.shape[:2]
    x1, y1, x2, y2 = _normalize_bbox_to_pixels(bbox, w, h)

    cv2.rectangle(annotated, (x1, y1), (x2, y2), (34, 197, 94), 3)
    banner_h = 38
    cv2.rectangle(annotated, (x1, max(0, y1 - banner_h)), (max(x2, min(w - 8, x1 + 260)), y1), (15, 23, 42), -1)
    cv2.putText(
        annotated,
        label[:44],
        (x1 + 8, max(22, y1 - 12)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.54,
        (248, 250, 252),
        2,
        cv2.LINE_AA,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), annotated)


def select_sharpest_frame(
    video_path: Path,
    window_start_ms: int,
    window_end_ms: int,
    out_dir: Path,
    url_prefix: str,
    cue_id: str,
    overlay_label: str = "Grounded Visual Anchor",
) -> tuple[FrameCandidate | None, str, list[FrameCandidate]]:
    """Sample 5 candidate frames across [start, end], reject blur/dark frames, pick sharpest."""
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_ms = int(get_video_duration_sec(video_path) * 1000)
    clamped_start = max(0, min(window_start_ms, max(0, duration_ms - 500)))
    clamped_end = max(clamped_start + 300, min(window_end_ms, max(500, duration_ms)))

    sample_points = np.linspace(clamped_start, clamped_end, num=5, dtype=int).tolist()
    candidates: list[FrameCandidate] = []
    loaded_frames: dict[int, np.ndarray] = {}

    for idx, ts_ms in enumerate(sample_points):
        frame = _read_frame_at_ms(video_path, ts_ms)
        if frame is None:
            continue
        sharpness, brightness, edge_density = _score_frame(frame)
        fname = f"{cue_id}_cand_{idx}_{ts_ms}.jpg"
        fpath = out_dir / fname
        cv2.imwrite(str(fpath), frame)
        loaded_frames[idx] = frame
        candidates.append(
            FrameCandidate(
                timestamp_ms=int(ts_ms),
                image_path=str(fpath),
                image_url=f"{url_prefix}/{fname}",
                sharpness_score=sharpness,
                brightness=brightness,
                edge_density=edge_density,
                selected=False,
                rejection_reason=None,
            )
        )

    if not candidates:
        return None, "", []

    # Score candidates while penalizing overly dark (< 35) or occluded/flat (edge_density < 0.015) frames
    def rank_key(c: FrameCandidate) -> float:
        penalty = 1.0
        if c.brightness < 35:
            penalty *= 0.25
        if c.edge_density < 0.015:
            penalty *= 0.4
        return c.sharpness_score * penalty

    best = max(candidates, key=rank_key)
    best_idx = candidates.index(best)

    for i, cand in enumerate(candidates):
        if i == best_idx:
            cand.selected = True
            cand.rejection_reason = None
        elif cand.brightness < 35:
            cand.rejection_reason = f"Too dark (brightness={cand.brightness:.0f})"
        elif cand.edge_density < 0.015:
            cand.rejection_reason = f"Low detail / possible occlusion (edges={cand.edge_density:.3f})"
        elif cand.sharpness_score < best.sharpness_score * 0.75:
            cand.rejection_reason = f"Motion blur (sharpness={cand.sharpness_score:.1f} < {best.sharpness_score:.1f})"
        else:
            cand.rejection_reason = f"Lower sharpness ({cand.sharpness_score:.1f} vs {best.sharpness_score:.1f})"

    annotated_name = f"{cue_id}_annotated.jpg"
    annotated_path = out_dir / annotated_name
    _draw_focus_overlay(loaded_frames[best_idx], overlay_label, annotated_path)
    return best, f"{url_prefix}/{annotated_name}", candidates


def _center_roi_hsv_stats(frame: np.ndarray) -> tuple[str, float, float, float, float]:
    """Compute dominant HSV and specular sheen ratio in the center pan region."""
    h, w = frame.shape[:2]
    roi = frame[int(h * 0.28) : int(h * 0.78), int(w * 0.20) : int(w * 0.80)]
    if roi.size == 0:
        roi = frame

    mean_bgr = np.mean(roi, axis=(0, 1))
    hex_color = "#{:02x}{:02x}{:02x}".format(
        int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0])
    )
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mean_h = float(np.mean(hsv[:, :, 0]) * 2.0)  # OpenCV H is 0..179 -> 0..358 deg
    mean_s = float(np.mean(hsv[:, :, 1]))
    mean_v = float(np.mean(hsv[:, :, 2]))
    # High-value / low-saturation highlights approximate oil sheen or bubbling glaze
    sheen_mask = (hsv[:, :, 2] > 210) & (hsv[:, :, 1] < 95)
    sheen_ratio = float(np.mean(sheen_mask) * 100.0)
    return hex_color, round(mean_h, 1), round(mean_s, 1), round(mean_v, 1), round(sheen_ratio, 2)


def compute_color_delta(
    video_path: Path,
    before_ms: int,
    target_ms: int,
    out_dir: Path,
    url_prefix: str,
    cue_id: str,
) -> ColorDeltaMetrics | None:
    """Extract Before and Target frames and measure real HSV color & sheen shift."""
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_ms = int(get_video_duration_sec(video_path) * 1000)
    b_ms = max(0, min(before_ms, max(0, duration_ms - 500)))
    t_ms = max(b_ms + 400, min(target_ms, max(500, duration_ms)))

    before_frame = _read_frame_at_ms(video_path, b_ms)
    target_frame = _read_frame_at_ms(video_path, t_ms)
    if before_frame is None or target_frame is None:
        return None

    b_name = f"{cue_id}_before_{b_ms}.jpg"
    t_name = f"{cue_id}_target_{t_ms}.jpg"
    cv2.imwrite(str(out_dir / b_name), before_frame)
    cv2.imwrite(str(out_dir / t_name), target_frame)

    b_hex, b_h, b_s, b_v, b_sheen = _center_roi_hsv_stats(before_frame)
    t_hex, t_h, t_s, t_v, t_sheen = _center_roi_hsv_stats(target_frame)

    hue_diff = abs(t_h - b_h)
    if hue_diff > 180:
        hue_diff = 360.0 - hue_diff
    sat_delta = round(t_s - b_s, 1)
    val_delta = round(t_v - b_v, 1)
    sheen_delta = round(t_sheen - b_sheen, 2)

    direction_parts: list[str] = []
    if hue_diff >= 8:
        direction_parts.append(f"hue shifted {hue_diff:.0f}°")
    if sat_delta > 8:
        direction_parts.append("richer spice/browning saturation")
    elif sat_delta < -8:
        direction_parts.append("lighter/translucent color")
    if val_delta < -10:
        direction_parts.append("deeper roasted tone")
    elif val_delta > 10:
        direction_parts.append("brighter/milk-simmered tone")
    if sheen_delta > 0.5:
        direction_parts.append(f"+{sheen_delta:.1f}% surface oil sheen")

    summary = ", ".join(direction_parts) if direction_parts else "subtle texture & moisture stabilization"

    return ColorDeltaMetrics(
        before_timestamp_ms=b_ms,
        target_timestamp_ms=t_ms,
        before_frame_url=f"{url_prefix}/{b_name}",
        target_frame_url=f"{url_prefix}/{t_name}",
        before_hex=b_hex,
        target_hex=t_hex,
        before_hsv_summary=f"H:{b_h:.0f}° S:{b_s:.0f} V:{b_v:.0f}",
        target_hsv_summary=f"H:{t_h:.0f}° S:{t_s:.0f} V:{t_v:.0f}",
        hue_shift_deg=round(hue_diff, 1),
        saturation_delta=sat_delta,
        value_delta=val_delta,
        sheen_increase_pct=sheen_delta,
        visual_delta_summary=summary.capitalize(),
    )


def compare_pan_frames(user_image_path: Path, target_image_path: Path) -> dict:
    """Compare a cook's live pan photo against a step's target frame using HSV + sheen."""
    user_img = cv2.imread(str(user_image_path))
    target_img = cv2.imread(str(target_image_path))
    if user_img is None or target_img is None:
        raise ValueError("Could not decode pan image or target checkpoint frame.")

    u_hex, u_h, u_s, u_v, u_sheen = _center_roi_hsv_stats(user_img)
    t_hex, t_h, t_s, t_v, t_sheen = _center_roi_hsv_stats(target_img)

    hue_gap = abs(t_h - u_h)
    if hue_gap > 180:
        hue_gap = 360.0 - hue_gap
    sat_gap = round(t_s - u_s, 1)
    val_gap = round(u_v - t_v, 1)
    sheen_gap = round(t_sheen - u_sheen, 2)

    # Normalized perceptual HSV distance -> 0..100 readiness estimate
    norm_dist = (
        (hue_gap / 60.0) * 0.45
        + (abs(sat_gap) / 120.0) * 0.25
        + (abs(val_gap) / 120.0) * 0.20
        + (min(abs(sheen_gap), 10.0) / 10.0) * 0.10
    )
    cv_readiness = max(12, min(98, int(round((1.0 - min(1.0, norm_dist)) * 100))))

    return {
        "user_hex": u_hex,
        "target_hex": t_hex,
        "user_hsv_summary": f"H:{u_h:.0f}° S:{u_s:.0f} V:{u_v:.0f}",
        "target_hsv_summary": f"H:{t_h:.0f}° S:{t_s:.0f} V:{t_v:.0f}",
        "hue_gap_deg": round(hue_gap, 1),
        "saturation_gap": sat_gap,
        "value_gap": val_gap,
        "sheen_gap_pct": sheen_gap,
        "cv_readiness_pct": cv_readiness,
    }
