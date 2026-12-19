"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  ChefHat,
  Flame,
  Languages,
  Play,
  ShieldAlert,
  Sparkles,
  Upload,
  Volume2,
  ZoomIn,
} from "lucide-react";
import { CompiledRecipe, RecipeStep, ScaledStepAdvice } from "@/types/recipe";
import ColorCheckpointSlider from "@/components/ColorCheckpointSlider";
import AgentTraceDrawer from "@/components/AgentTraceDrawer";
import SousChefPanel from "@/components/SousChefPanel";
import ImageZoomModal from "@/components/ImageZoomModal";
import PanCheckWidget from "@/components/PanCheckWidget";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

interface VideoSummary {
  filename: string;
  size_mb: number;
}

interface RecipeSummary {
  recipe_id: string;
  dish_name: string;
  language_detected: string;
  source_video_name: string;
  duration_sec: number;
  step_count: number;
  processing_mode: string;
}

export default function HomePage() {
  const [videos, setVideos] = useState<VideoSummary[]>([]);
  const [recipes, setRecipes] = useState<RecipeSummary[]>([]);
  const [activeRecipe, setActiveRecipe] = useState<CompiledRecipe | null>(null);
  const [activeStep, setActiveStep] = useState<RecipeStep | null>(null);

  const [languageHint, setLanguageHint] = useState<"te-IN" | "hi-IN" | "auto">("te-IN");
  const [viewMode, setViewMode] = useState<"first_timer" | "dadi">("first_timer");
  const [activeTab, setActiveTab] = useState<"cook" | "compare" | "trace">("cook");
  const [expandedStepFrames, setExpandedStepFrames] = useState<number | null>(null);

  const [servings, setServings] = useState<number>(2);
  const [scaledAdvice, setScaledAdvice] = useState<Record<number, ScaledStepAdvice>>({});

  const [processing, setProcessing] = useState(false);
  const [progressStage, setProgressStage] = useState<string>("");
  const [progressPct, setProgressPct] = useState<number>(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [zoomedImage, setZoomedImage] = useState<{ src: string; caption: string } | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const stopTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refreshLists = async () => {
    try {
      const [vRes, rRes] = await Promise.all([
        fetch(`${API_BASE}/api/videos`),
        fetch(`${API_BASE}/api/recipes`),
      ]);
      const vData = await vRes.json();
      const rData = await rRes.json();
      setVideos(vData.videos || []);
      const loadedRecipes: RecipeSummary[] = rData.recipes || [];
      setRecipes(loadedRecipes);

      if (!activeRecipe && loadedRecipes.length > 0) {
        await loadRecipe(loadedRecipes[0].recipe_id);
      }
    } catch (err) {
      const detail = err instanceof Error ? ` (${err.message})` : "";
      setErrorMsg(`Backend not reachable yet at ${API_BASE}.${detail}`);
    }
  };

  const loadRecipe = async (recipeId: string) => {
    setErrorMsg(null);
    const res = await fetch(`${API_BASE}/api/recipes/${encodeURIComponent(recipeId)}`);
    if (!res.ok) return;
    const data: CompiledRecipe = await res.json();
    setActiveRecipe(data);
    setActiveStep(data.steps[0] ?? null);
    setServings(data.servings_default || 2);
    setScaledAdvice({});
  };

  useEffect(() => {
    refreshLists();
  }, []);

  const pollJobUntilDone = async (jobId: string): Promise<CompiledRecipe> => {
    while (true) {
      await new Promise((r) => setTimeout(r, 850));
      const res = await fetch(`${API_BASE}/api/jobs/${encodeURIComponent(jobId)}`);
      if (!res.ok) throw new Error(`Job status failed (HTTP ${res.status})`);
      const job = await res.json();
      setProgressStage(job.stage || "Processing...");
      setProgressPct(job.progress_pct ?? 50);
      if (job.status === "completed" && job.recipe) {
        return job.recipe as CompiledRecipe;
      }
      if (job.status === "failed") {
        throw new Error(job.error || "Pipeline failed");
      }
    }
  };

  const processExistingVideo = async (filename: string) => {
    setProcessing(true);
    setProgressStage("Queued for multimodal analysis");
    setProgressPct(5);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/process?async_mode=1`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          video_filename: filename,
          language_hint: languageHint,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Processing failed");
      }
      const job = await res.json();
      const data = job.job_id ? await pollJobUntilDone(job.job_id) : (job as CompiledRecipe);
      setActiveRecipe(data);
      setActiveStep(data.steps[0] ?? null);
      setActiveTab("cook");
      setScaledAdvice({});
      await refreshLists();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to process video");
    } finally {
      setProcessing(false);
    }
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setProcessing(true);
    setProgressStage("Uploading video to Andaaz Se backend");
    setProgressPct(6);
    setErrorMsg(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("language_hint", languageHint);
      const res = await fetch(`${API_BASE}/api/upload?async_mode=1`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Upload failed (HTTP ${res.status})`);
      }
      const job = await res.json();
      const data = job.job_id ? await pollJobUntilDone(job.job_id) : (job as CompiledRecipe);
      setActiveRecipe(data);
      setActiveStep(data.steps[0] ?? null);
      setActiveTab("cook");
      setScaledAdvice({});
      await refreshLists();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Upload error");
    } finally {
      setProcessing(false);
    }
  };

  const playSegment = (step: RecipeStep) => {
    setActiveStep(step);
    if (videoRef.current) {
      videoRef.current.currentTime = Math.max(0, step.start_ms / 1000);
      videoRef.current.play().catch(() => {});
      if (stopTimeoutRef.current) clearTimeout(stopTimeoutRef.current);
      const dur = Math.max(1500, step.end_ms - step.start_ms);
      stopTimeoutRef.current = setTimeout(() => {
        videoRef.current?.pause();
      }, dur);
    }
  };

  const playAudioSnippet = (step: RecipeStep) => {
    setActiveStep(step);
    if (step.audio_clip_url && audioRef.current) {
      audioRef.current.src = `${API_BASE}${step.audio_clip_url}`;
      audioRef.current.play().catch(() => playSegment(step));
    } else {
      playSegment(step);
    }
  };

  const handleScaleChange = async (nextServings: number) => {
    setServings(nextServings);
    if (!activeRecipe) return;
    if (nextServings === activeRecipe.servings_default) {
      setScaledAdvice({});
      return;
    }
    const res = await fetch(`${API_BASE}/api/scale`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        recipe_id: activeRecipe.recipe_id,
        target_servings: nextServings,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      const mapped: Record<number, ScaledStepAdvice> = {};
      for (const item of data.steps) {
        mapped[item.step_number] = item;
      }
      setScaledAdvice(mapped);
    }
  };

  return (
    <div className="min-h-screen pb-16">
      <audio ref={audioRef} className="hidden" />

      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-amber-200/80 bg-[#fbf8f3]/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-amber-600 to-terracotta-500 text-white shadow-sm">
              <ChefHat className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-extrabold tracking-tight text-stone-900">
                  Andaaz Se
                </h1>
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                  Telugu • Hindi • Strands Agents
                </span>
              </div>
              <p className="text-xs text-stone-600">
                Turning &ldquo;konchem&rdquo; &amp; &ldquo;thoda sa&rdquo; into grounded quantities + visual color checkpoints
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-2.5 py-1.5 text-xs">
              <Languages className="h-3.5 w-3.5 text-amber-700" />
              <select
                value={languageHint}
                onChange={(e) =>
                  setLanguageHint(e.target.value as "te-IN" | "hi-IN" | "auto")
                }
                className="bg-transparent font-medium text-stone-800 focus:outline-none"
              >
                <option value="te-IN">Telugu (te-IN)</option>
                <option value="hi-IN">Hindi (hi-IN)</option>
                <option value="auto">Auto-Detect</option>
              </select>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-stone-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-stone-800 transition">
              <Upload className="h-3.5 w-3.5" />
              {processing ? "Processing..." : "Upload Video"}
              <input
                type="file"
                accept="video/mp4,video/quicktime,video/webm"
                onChange={handleUpload}
                disabled={processing}
                className="hidden"
              />
            </label>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 pt-5 space-y-5">
        {errorMsg && (
          <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {processing && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950 shadow-sm space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Sparkles className="h-4 w-4 shrink-0 animate-spin text-amber-700" />
                <span>
                  <strong>Andaaz Se Pipeline:</strong> {progressStage || "Processing video..."}
                </span>
              </div>
              <span className="font-mono font-bold text-amber-900">{progressPct}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-amber-200">
              <div
                className="h-full rounded-full bg-amber-600 transition-all duration-300"
                style={{ width: `${Math.max(5, progressPct)}%` }}
              />
            </div>
          </div>
        )}

        {/* Golden Test Set Selector */}
        <section className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-stone-500">
                Golden Test Set &amp; Processed Recipes
              </h2>
              <p className="text-xs text-stone-600 mt-0.5">
                Load a compiled recipe instantly or run the multimodal pipeline on any clip in{" "}
                <code className="rounded bg-stone-100 px-1 py-0.5">test_videos/</code>.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {recipes.map((r) => (
                <button
                  key={r.recipe_id}
                  type="button"
                  onClick={() => loadRecipe(r.recipe_id)}
                  className={`rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                    activeRecipe?.recipe_id === r.recipe_id
                      ? "border-amber-600 bg-amber-50 text-amber-950"
                      : "border-stone-200 bg-stone-50 text-stone-700 hover:bg-stone-100"
                  }`}
                >
                  {r.dish_name} ({r.language_detected})
                </button>
              ))}
              {videos.map((v) => (
                <button
                  key={v.filename}
                  type="button"
                  disabled={processing}
                  onClick={() => processExistingVideo(v.filename)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-dashed border-amber-400 bg-amber-50/40 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Analyze {v.filename} ({v.size_mb} MB)
                </button>
              ))}
            </div>
          </div>
        </section>

        {activeRecipe && (
          <>
            {/* Metrics & Mode Banner */}
            <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <div className="rounded-2xl border border-stone-200 bg-white p-3.5 shadow-sm">
                <div className="text-[11px] font-semibold uppercase text-stone-500">
                  Vague Cues Resolved
                </div>
                <div className="mt-1 text-xl font-extrabold text-stone-900">
                  {activeRecipe.metrics.andaaz_grounded_count} /{" "}
                  {activeRecipe.metrics.total_cues_detected}
                </div>
                <div className="text-[11px] text-emerald-700">
                  {activeRecipe.metrics.quantity_cues_resolved} quantity •{" "}
                  {activeRecipe.metrics.state_cues_resolved} color/state
                </div>
              </div>

              <div className="rounded-2xl border border-stone-200 bg-white p-3.5 shadow-sm">
                <div className="text-[11px] font-semibold uppercase text-stone-500">
                  Anti-Blur Frame Gate
                </div>
                <div className="mt-1 text-xl font-extrabold text-stone-900">
                  {activeRecipe.metrics.frames_evaluated} frames
                </div>
                <div className="text-[11px] text-amber-800">
                  {activeRecipe.metrics.frames_rejected_blur} blurry/suboptimal rejected
                </div>
              </div>

              <div className="rounded-2xl border border-stone-200 bg-white p-3.5 shadow-sm">
                <div className="text-[11px] font-semibold uppercase text-stone-500">
                  Pipeline Mode
                </div>
                <div className="mt-1 text-xl font-extrabold text-stone-900 uppercase">
                  {activeRecipe.metrics.processing_mode.replace("_", " ")}
                </div>
                <div className="text-[11px] text-stone-600">
                  Completed in {activeRecipe.metrics.total_duration_ms} ms
                </div>
              </div>

              <div className="rounded-2xl border border-stone-200 bg-white p-3.5 shadow-sm">
                <div className="text-[11px] font-semibold uppercase text-stone-500">
                  Language Grounding
                </div>
                <div className="mt-1 text-xl font-extrabold text-stone-900">
                  {activeRecipe.language_detected}
                </div>
                <div className="text-[11px] text-stone-600">
                  Clip duration: {activeRecipe.duration_sec}s
                </div>
              </div>
            </section>

            {/* Primary View Tabs + Mode Toggles */}
            <section className="flex flex-wrap items-center justify-between gap-3">
              <div className="inline-flex rounded-xl border border-stone-200 bg-white p-1 shadow-sm">
                {[
                  { id: "cook", label: "Interactive Recipe" },
                  { id: "compare", label: "Naive AI vs. Andaaz Se" },
                  { id: "trace", label: "Agent Trace X-Ray" },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id as "cook" | "compare" | "trace")}
                    className={`rounded-lg px-3.5 py-1.5 text-xs font-bold transition ${
                      activeTab === tab.id
                        ? "bg-stone-900 text-white"
                        : "text-stone-600 hover:text-stone-900"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <div className="inline-flex items-center gap-2 rounded-xl border border-stone-200 bg-white px-3 py-1.5 text-xs">
                  <span className="font-semibold text-stone-600">Servings:</span>
                  {[1, 2, 4, 6].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => handleScaleChange(n)}
                      className={`h-6 w-6 rounded-md font-bold transition ${
                        servings === n
                          ? "bg-amber-600 text-white"
                          : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                      }`}
                    >
                      {n}
                    </button>
                  ))}
                </div>

                <div className="inline-flex rounded-xl border border-amber-200 bg-amber-50 p-1 text-xs">
                  <button
                    type="button"
                    onClick={() => setViewMode("first_timer")}
                    className={`rounded-lg px-3 py-1 font-bold transition ${
                      viewMode === "first_timer"
                        ? "bg-amber-600 text-white"
                        : "text-amber-900"
                    }`}
                  >
                    First-Timer Mode
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("dadi")}
                    className={`rounded-lg px-3 py-1 font-bold transition ${
                      viewMode === "dadi"
                        ? "bg-amber-600 text-white"
                        : "text-amber-900"
                    }`}
                  >
                    Amma / Dadi Mode
                  </button>
                </div>
              </div>
            </section>

            {activeTab === "compare" && (
              <section className="grid gap-4 md:grid-cols-2">
                <div className="rounded-2xl border border-red-200 bg-red-50/40 p-5">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-sm font-extrabold text-red-900">
                      Naive AI (Transcribe + Single LLM Prompt)
                    </h3>
                    <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-[11px] font-bold text-red-800">
                      Fails Beginners
                    </span>
                  </div>
                  <div className="space-y-3">
                    {activeRecipe.naive_baseline.map((item) => (
                      <div
                        key={item.step_number}
                        className="rounded-xl border border-red-200/80 bg-white p-3.5"
                      >
                        <div className="text-xs font-bold text-stone-900">
                          Step {item.step_number}: {item.text}
                        </div>
                        <p className="mt-1.5 text-xs text-red-700">
                          <strong>Why it fails:</strong> {item.failure_reason}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-5">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="text-sm font-extrabold text-emerald-900">
                      Andaaz Se (Timestamp + Sharpness + Color Delta)
                    </h3>
                    <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-bold text-emerald-800">
                      Visually Grounded
                    </span>
                  </div>
                  <div className="space-y-3">
                    {activeRecipe.steps.map((step) => (
                      <div
                        key={step.step_number}
                        className="rounded-xl border border-emerald-200/80 bg-white p-3.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-bold text-stone-900">
                            Step {step.step_number}: {step.title}
                          </span>
                          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-900">
                            {step.quantity_estimate
                              ? step.quantity_estimate.estimated_quantity
                              : "Visual Color Gate"}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-stone-700">
                          {step.english_instruction}
                        </p>
                        <div className="mt-2 text-[11px] font-medium text-emerald-800">
                          ✓ {step.checkpoint_caption}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            )}

            {activeTab === "trace" && (
              <AgentTraceDrawer
                trace={activeRecipe.agent_trace}
                metrics={activeRecipe.metrics}
              />
            )}

            {activeTab === "cook" && (
              <section className="grid gap-5 lg:grid-cols-12">
                {/* Left Column: Synced Video Player + Live Sous-Chef */}
                <div className="space-y-4 lg:col-span-5">
                  <div className="sticky top-20 space-y-4">
                    <div className="overflow-hidden rounded-2xl border border-stone-200 bg-stone-950 shadow-sm">
                      <video
                        ref={videoRef}
                        src={`${API_BASE}${activeRecipe.video_url}`}
                        controls
                        className="aspect-[9/12] max-h-[460px] w-full object-contain bg-black"
                      />
                      <div className="bg-stone-900 px-4 py-2.5 text-xs text-stone-200 flex items-center justify-between">
                        <span>{activeRecipe.dish_name}</span>
                        {activeStep && (
                          <span className="font-mono text-amber-400">
                            Active: Step {activeStep.step_number} (
                            {(activeStep.start_ms / 1000).toFixed(1)}s–
                            {(activeStep.end_ms / 1000).toFixed(1)}s)
                          </span>
                        )}
                      </div>
                    </div>

                    <SousChefPanel
                      apiBase={API_BASE}
                      recipeId={activeRecipe.recipe_id}
                      activeStep={activeStep}
                    />
                  </div>
                </div>

                {/* Right Column: Interactive Recipe Cards */}
                <div className="space-y-4 lg:col-span-7">
                  {activeRecipe.steps.map((step) => {
                    const scaled = scaledAdvice[step.step_number];
                    const isActive = activeStep?.step_number === step.step_number;
                    return (
                      <article
                        key={step.step_number}
                        className={`rounded-2xl border bg-white p-4 shadow-sm transition ${
                          isActive
                            ? "border-amber-500 ring-2 ring-amber-200"
                            : "border-stone-200"
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-stone-900 text-xs font-bold text-white">
                                {step.step_number}
                              </span>
                              <h3 className="text-base font-extrabold text-stone-900">
                                {step.title}
                              </h3>
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                                {step.cue_type.replace("_", " ")}
                              </span>
                            </div>
                          </div>

                          <div className="flex items-center gap-1.5">
                            {step.is_visual_only ? (
                              <span className="rounded-lg border border-stone-200 bg-stone-100 px-2.5 py-1 text-[11px] font-semibold text-stone-700">
                                Visual-Only (Music)
                              </span>
                            ) : (
                              <button
                                type="button"
                                onClick={() => playAudioSnippet(step)}
                                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-950 hover:bg-amber-100"
                              >
                                <Volume2 className="h-3.5 w-3.5" />
                                Hear Clip
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => playSegment(step)}
                              className="inline-flex items-center gap-1 rounded-lg bg-stone-900 px-2.5 py-1 text-xs font-semibold text-white hover:bg-stone-800"
                            >
                              <Play className="h-3.5 w-3.5" />
                              {(step.start_ms / 1000).toFixed(1)}s
                            </button>
                          </div>
                        </div>

                        {/* Quote vs Instruction */}
                        <div className="mt-3 space-y-2">
                          {viewMode === "dadi" ? (
                            <blockquote className="rounded-xl border-l-4 border-amber-500 bg-amber-50/70 p-3 text-sm font-medium text-stone-900">
                              &ldquo;{step.original_quote}&rdquo;
                              <div className="mt-1 text-xs font-normal text-stone-600">
                                {step.english_instruction}
                              </div>
                            </blockquote>
                          ) : (
                            <div className="space-y-2">
                              <p className="text-sm text-stone-800 leading-relaxed">
                                {step.english_instruction}
                              </p>
                              <div className="flex flex-wrap gap-2 text-xs">
                                <span className="inline-flex items-center gap-1 rounded-lg bg-orange-50 px-2.5 py-1 font-semibold text-orange-900 border border-orange-200">
                                  <Flame className="h-3.5 w-3.5" />
                                  Heat: {step.heat_level}
                                </span>
                                <span className="inline-flex items-center gap-1 rounded-lg bg-stone-100 px-2.5 py-1 font-semibold text-stone-800">
                                  ~
                                  {scaled
                                    ? scaled.adjusted_duration_sec
                                    : step.estimated_duration_sec}
                                  s
                                </span>
                                {step.quantity_estimate && (
                                  <span
                                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold border ${
                                      step.quantity_estimate.confidence === "High"
                                        ? "bg-emerald-50 text-emerald-900 border-emerald-200"
                                        : "bg-amber-50 text-amber-900 border-amber-200"
                                    }`}
                                  >
                                    <CheckCircle2 className="h-3.5 w-3.5" />
                                    {scaled
                                      ? scaled.scaled_quantity
                                      : step.quantity_estimate.estimated_quantity}{" "}
                                    ({step.quantity_estimate.confidence} confidence)
                                  </span>
                                )}
                              </div>

                              {scaled && (
                                <div className="rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-2 text-xs text-blue-900">
                                  <strong>Cooking Physics ({servings} servings):</strong>{" "}
                                  {scaled.physics_note}
                                </div>
                              )}
                            </div>
                          )}
                        </div>

                        {/* Visual Checkpoint: Either Color-Delta Slider OR Annotated Frame */}
                        {step.is_cooking_frame === false && (
                          <div className="mt-3 rounded-xl border border-red-200 bg-red-50/70 px-3 py-2 text-xs text-red-900">
                            <strong>Anti-Hallucination Shield:</strong> Non-cooking / camera-cut frame detected — visual quantity &amp; color delta suppressed.
                          </div>
                        )}
                        <div className="mt-3">
                          {step.color_checkpoint ? (
                            <ColorCheckpointSlider
                              apiBase={API_BASE}
                              delta={step.color_checkpoint}
                              onZoom={(src, caption) => setZoomedImage({ src, caption })}
                            />
                          ) : (
                            <div className="overflow-hidden rounded-xl border border-stone-200 bg-stone-50">
                              <div className="relative group">
                                <img
                                  src={`${API_BASE}${step.visual_checkpoint_url}`}
                                  alt={step.checkpoint_caption}
                                  onClick={() =>
                                    setZoomedImage({
                                      src: `${API_BASE}${step.visual_checkpoint_url}`,
                                      caption: `Step ${step.step_number}: ${step.checkpoint_caption}`,
                                    })
                                  }
                                  className="max-h-[460px] w-full cursor-zoom-in bg-stone-950 object-contain"
                                />
                                <button
                                  type="button"
                                  onClick={() =>
                                    setZoomedImage({
                                      src: `${API_BASE}${step.visual_checkpoint_url}`,
                                      caption: `Step ${step.step_number}: ${step.checkpoint_caption}`,
                                    })
                                  }
                                  className="absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-lg bg-stone-900/80 px-2.5 py-1 text-xs font-semibold text-white hover:bg-stone-900 shadow"
                                >
                                  <ZoomIn className="h-3.5 w-3.5" />
                                  Zoom
                                </button>
                              </div>
                              <div className="px-3 py-2 text-xs text-stone-700">
                                <strong>Visual Anchor:</strong> {step.checkpoint_caption}
                              </div>
                            </div>
                          )}
                        </div>

                        {/* Confidence & Blur Gate Inspector */}
                        {step.quantity_estimate && (
                          <div className="mt-3 rounded-xl border border-stone-200 bg-stone-50/60 p-3 text-xs">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-stone-700">
                                <strong>Scale Anchor:</strong>{" "}
                                {step.quantity_estimate.confidence_reason}
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedStepFrames(
                                    expandedStepFrames === step.step_number
                                      ? null
                                      : step.step_number
                                  )
                                }
                                className="inline-flex items-center gap-1 font-semibold text-amber-800 hover:underline"
                              >
                                <Camera className="h-3.5 w-3.5" />
                                {expandedStepFrames === step.step_number
                                  ? "Hide"
                                  : "Inspect"}{" "}
                                {step.quantity_estimate.candidates_evaluated.length} candidates
                              </button>
                            </div>

                            {expandedStepFrames === step.step_number && (
                              <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
                                {step.quantity_estimate.candidates_evaluated.map((cand) => (
                                  <div
                                    key={cand.timestamp_ms}
                                    className={`rounded-lg border p-1.5 ${
                                      cand.selected
                                        ? "border-emerald-500 bg-emerald-50"
                                        : "border-stone-200 bg-white opacity-75"
                                    }`}
                                  >
                                    <img
                                      src={`${API_BASE}${cand.image_url}`}
                                      alt={`Candidate @ ${cand.timestamp_ms}ms`}
                                      onClick={() =>
                                        setZoomedImage({
                                          src: `${API_BASE}${cand.image_url}`,
                                          caption: `Candidate @ ${(cand.timestamp_ms / 1000).toFixed(1)}s • Sharpness ${cand.sharpness_score.toFixed(1)}`,
                                        })
                                      }
                                      className="h-32 w-full cursor-zoom-in rounded bg-stone-950 object-contain"
                                    />
                                    <div className="mt-1 text-[10px] font-mono">
                                      {(cand.timestamp_ms / 1000).toFixed(1)}s • Lap{" "}
                                      {cand.sharpness_score.toFixed(0)}
                                    </div>
                                    <div className="text-[10px] font-semibold">
                                      {cand.selected ? (
                                        <span className="text-emerald-700">✓ Selected</span>
                                      ) : (
                                        <span className="text-stone-500">
                                          {cand.rejection_reason}
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {/* Beginner Mistake Warning */}
                        <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/50 p-2.5 text-xs text-amber-950">
                          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                          <div>
                            <strong>Common Mistake:</strong> {step.beginner_warning}
                          </div>
                        </div>

                        <PanCheckWidget
                          apiBase={API_BASE}
                          recipeId={activeRecipe.recipe_id}
                          step={step}
                          onZoom={(src, caption) => setZoomedImage({ src, caption })}
                        />
                      </article>
                    );
                  })}
                </div>
              </section>
            )}
          </>
        )}
      </main>

      <ImageZoomModal
        src={zoomedImage?.src ?? null}
        caption={zoomedImage?.caption}
        onClose={() => setZoomedImage(null)}
      />
    </div>
  );
}
