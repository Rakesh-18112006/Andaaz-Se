"""FastAPI entrypoint for Andaaz Se."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.schemas import (
    CompiledRecipe,
    JobStatus,
    PanCheckResponse,
    ProcessVideoRequest,
    ScaleServingsRequest,
    ScaleServingsResponse,
    SousChefRequest,
    SousChefResponse,
)
from app.services.agents_pipeline import (
    answer_sous_chef,
    scale_recipe_physics,
    verify_pan_readiness,
)
from app.services.orchestrator import process_video_pipeline


def _slugify_filename(raw_name: str) -> tuple[str, Optional[str]]:
    """Create a URL-safe filename (no #, ?, spaces) and extract a clean dish hint."""
    p = Path(raw_name or "uploaded.mp4")
    ext = p.suffix.lower() if p.suffix else ".mp4"
    # Extract readable words (removing hashtags and resolution tags) as an optional dish hint
    cleaned_words = re.sub(r"#\S+|\([^)]*\)", " ", p.stem)
    cleaned_words = re.sub(r"[-_|]+", " ", cleaned_words).strip()
    dish_hint = " ".join(cleaned_words.split()[:6]) or None

    ascii_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", p.stem).strip("_")
    if len(ascii_stem) < 3:
        ascii_stem = f"clip_{uuid.uuid4().hex[:8]}"
    else:
        ascii_stem = f"{ascii_stem[:40]}_{uuid.uuid4().hex[:4]}"
    return f"{ascii_stem}{ext}", dish_hint

app = FastAPI(title=settings.app_name, version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"https://.*\.(amplifyapp\.com|vercel\.app|awsapprunner\.com|sslip\.io)",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/artifacts", StaticFiles(directory=str(settings.artifacts_dir)), name="artifacts")
app.mount("/videos", StaticFiles(directory=str(settings.videos_dir)), name="videos")

JOBS: dict[str, JobStatus] = {}


def _run_background_job(
    job_id: str,
    video_path: Path,
    language_hint: str,
    dish_hint: Optional[str],
) -> None:
    def on_progress(stage: str, pct: int) -> None:
        JOBS[job_id] = JobStatus(
            job_id=job_id,
            status="running",
            stage=stage,
            progress_pct=pct,
        )

    try:
        on_progress("Starting multimodal pipeline", 10)
        recipe = process_video_pipeline(
            video_path=video_path,
            language_hint=language_hint,
            dish_hint=dish_hint,
            progress_cb=on_progress,
        )
        JOBS[job_id] = JobStatus(
            job_id=job_id,
            status="completed",
            stage="Recipe compiled & grounded",
            progress_pct=100,
            recipe_id=recipe.recipe_id,
            recipe=recipe,
        )
    except Exception as exc:
        JOBS[job_id] = JobStatus(
            job_id=job_id,
            status="failed",
            stage="Pipeline failed",
            progress_pct=100,
            error=str(exc),
        )


@app.get("/api/jobs/{job_id}", response_model=JobStatus)
def get_job_status(job_id: str) -> JobStatus:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    return job


def _load_recipe(recipe_id: str) -> CompiledRecipe:
    recipe_file = settings.recipes_dir / f"{recipe_id}.json"
    if not recipe_file.exists():
        raise HTTPException(status_code=404, detail=f"Recipe '{recipe_id}' not found")
    return CompiledRecipe.model_validate_json(recipe_file.read_text(encoding="utf-8"))


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "pipeline_mode": settings.pipeline_mode,
        "aws_region": settings.aws_region,
        "bedrock_model_id": settings.bedrock_model_id,
    }


@app.get("/api/videos")
def list_videos() -> dict:
    allowed_exts = {".mp4", ".mov", ".m4v", ".webm"}
    videos = sorted(
        [
            {"filename": p.name, "size_mb": round(p.stat().st_size / (1024 * 1024), 2)}
            for p in settings.videos_dir.iterdir()
            if p.is_file() and p.suffix.lower() in allowed_exts
        ],
        key=lambda x: x["filename"],
    )
    return {"videos": videos}


@app.get("/api/recipes")
def list_recipes() -> dict:
    recipes = []
    for p in sorted(settings.recipes_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            recipes.append(
                {
                    "recipe_id": data["recipe_id"],
                    "dish_name": data["dish_name"],
                    "language_detected": data["language_detected"],
                    "source_video_name": data["source_video_name"],
                    "duration_sec": data["duration_sec"],
                    "step_count": len(data.get("steps", [])),
                    "processing_mode": data.get("metrics", {}).get("processing_mode", "local_cv"),
                }
            )
        except Exception:
            continue
    return {"recipes": recipes}


@app.get("/api/recipes/{recipe_id}", response_model=CompiledRecipe)
def get_recipe(recipe_id: str) -> CompiledRecipe:
    return _load_recipe(recipe_id)


@app.post("/api/process")
def process_existing_video(
    req: ProcessVideoRequest,
    async_mode: bool = Query(False),
) -> CompiledRecipe | JobStatus:
    video_path = settings.videos_dir / req.video_filename
    if not video_path.exists():
        raise HTTPException(status_code=404, detail=f"Video '{req.video_filename}' not found in test_videos/")
    if async_mode:
        import threading

        job_id = f"job_{uuid.uuid4().hex[:8]}"
        JOBS[job_id] = JobStatus(job_id=job_id, status="queued", stage="Queued for processing", progress_pct=5)
        threading.Thread(
            target=_run_background_job,
            args=(job_id, video_path, req.language_hint, req.dish_hint),
            daemon=True,
        ).start()
        return JOBS[job_id]

    return process_video_pipeline(
        video_path=video_path,
        language_hint=req.language_hint,
        dish_hint=req.dish_hint,
    )


@app.post("/api/upload")
async def upload_and_process_video(
    file: UploadFile = File(...),
    language_hint: str = Form("te-IN"),
    dish_hint: Optional[str] = Form(None),
    async_mode: bool = Query(False),
) -> CompiledRecipe | JobStatus:
    orig_name = Path(file.filename or "uploaded.mp4").name
    if not orig_name.lower().endswith((".mp4", ".mov", ".m4v", ".webm")):
        raise HTTPException(status_code=400, detail="Upload an MP4, MOV, M4V, or WEBM video file.")

    safe_name, inferred_hint = _slugify_filename(orig_name)
    dest = settings.videos_dir / safe_name
    with dest.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    if async_mode:
        import threading

        job_id = f"job_{uuid.uuid4().hex[:8]}"
        JOBS[job_id] = JobStatus(job_id=job_id, status="queued", stage="Video saved; queued pipeline", progress_pct=8)
        threading.Thread(
            target=_run_background_job,
            args=(job_id, dest, language_hint, dish_hint or inferred_hint),
            daemon=True,
        ).start()
        return JOBS[job_id]

    return await run_in_threadpool(
        process_video_pipeline,
        video_path=dest,
        language_hint=language_hint,
        dish_hint=dish_hint or inferred_hint,
    )


@app.post("/api/sous-chef", response_model=SousChefResponse)
def sous_chef(req: SousChefRequest) -> SousChefResponse:
    recipe = _load_recipe(req.recipe_id)
    return answer_sous_chef(recipe=recipe, question=req.question, step_number=req.step_number)


@app.post("/api/scale", response_model=ScaleServingsResponse)
def scale_servings(req: ScaleServingsRequest) -> ScaleServingsResponse:
    recipe = _load_recipe(req.recipe_id)
    return scale_recipe_physics(recipe=recipe, target_servings=req.target_servings)


@app.post("/api/check-pan", response_model=PanCheckResponse)
async def check_pan_photo(
    file: UploadFile = File(...),
    recipe_id: str = Form(...),
    step_number: int = Form(...),
) -> PanCheckResponse:
    import cv2
    import numpy as np

    recipe = _load_recipe(recipe_id)
    step = next((s for s in recipe.steps if s.step_number == step_number), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Step {step_number} not found in recipe '{recipe_id}'")

    raw_bytes = await file.read()
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Invalid image file. Upload a JPG, PNG, or WEBP photo.")

    # Resize very large phone photos to <=1024px wide for fast Bedrock inference
    h, w = img.shape[:2]
    if w > 1024:
        new_h = int(h * (1024.0 / w))
        img = cv2.resize(img, (1024, new_h), interpolation=cv2.INTER_AREA)

    pan_dir = settings.artifacts_dir / recipe.recipe_id / "pan_checks"
    pan_dir.mkdir(parents=True, exist_ok=True)
    fname = f"step_{step.step_number}_{uuid.uuid4().hex[:6]}.jpg"
    user_pan_path = pan_dir / fname
    cv2.imwrite(str(user_pan_path), img)
    user_pan_url = f"/artifacts/{recipe.recipe_id}/pan_checks/{fname}"

    # Prefer the raw Target frame (without green bounding box) when color_checkpoint exists
    target_url = (
        step.color_checkpoint.target_frame_url
        if step.color_checkpoint
        else (step.quantity_estimate.selected_frame_url if step.quantity_estimate else step.visual_checkpoint_url)
    )
    rel_target = target_url.removeprefix("/artifacts/")
    target_path = settings.artifacts_dir / rel_target
    if not target_path.exists():
        raise HTTPException(status_code=404, detail="Target checkpoint frame not found on disk.")

    return await run_in_threadpool(
        verify_pan_readiness,
        recipe=recipe,
        step=step,
        user_pan_path=user_pan_path,
        user_pan_url=user_pan_url,
        target_image_path=target_path,
        target_frame_url=target_url,
    )
