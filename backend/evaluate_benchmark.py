"""Generate quantitative benchmark summary across all compiled recipes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.schemas import CompiledRecipe


def main() -> None:
    files = sorted(settings.recipes_dir.glob("*.json"))
    if not files:
        print("No compiled recipes found.")
        return

    print("| Recipe | Language | Mode | Steps Grounded | Frames Evaluated (Blur Rejected) | Latency |")
    print("| :--- | :--- | :--- | :---: | :---: | :---: |")

    totals = {"steps": 0, "frames": 0, "rejected": 0}
    for f in files:
        r = CompiledRecipe.model_validate_json(f.read_text(encoding="utf-8"))
        totals["steps"] += len(r.steps)
        totals["frames"] += r.metrics.frames_evaluated
        totals["rejected"] += r.metrics.frames_rejected_blur
        print(
            f"| {r.dish_name} | {r.language_detected} | {r.metrics.processing_mode} | "
            f"{r.metrics.andaaz_grounded_count}/{r.metrics.total_cues_detected} "
            f"({r.metrics.quantity_cues_resolved} qty, {r.metrics.state_cues_resolved} state) | "
            f"{r.metrics.frames_evaluated} ({r.metrics.frames_rejected_blur} rejected) | "
            f"{r.metrics.total_duration_ms/1000:.1f}s |"
        )

    print(
        f"\nTotals across {len(files)} videos: {totals['steps']} grounded steps, "
        f"{totals['frames']} frames evaluated, {totals['rejected']} blurry/suboptimal frames rejected."
    )


if __name__ == "__main__":
    main()
