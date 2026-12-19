"""CLI runner to process videos in test_videos/ and verify pipeline output."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import settings
from app.services.orchestrator import process_video_pipeline


def main() -> None:
    videos = sorted(settings.videos_dir.glob("*.mp4"))
    if not videos:
        print(f"No .mp4 files found in {settings.videos_dir}")
        sys.exit(1)

    for v in videos:
        lang = "hi-IN" if "hindi" in v.name.lower() else "te-IN"
        print(f"\n>>> Processing {v.name} ({lang}) ...")
        recipe = process_video_pipeline(video_path=v, language_hint=lang)
        print(
            f"    [OK] {recipe.dish_name} | recipe_id={recipe.recipe_id} | "
            f"steps={len(recipe.steps)} | mode={recipe.metrics.processing_mode} | "
            f"frames={recipe.metrics.frames_evaluated} (rejected={recipe.metrics.frames_rejected_blur})"
        )


if __name__ == "__main__":
    main()
