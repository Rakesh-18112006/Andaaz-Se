"use client";

import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, Flame, Loader2, Upload, Video, X } from "lucide-react";
import { PanCheckResponse, RecipeStep } from "@/types/recipe";

interface Props {
  apiBase: string;
  recipeId: string;
  step: RecipeStep;
  onZoom?: (src: string, caption: string) => void;
}

export default function PanCheckWidget({ apiBase, recipeId, step, onZoom }: Props) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PanCheckResponse | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraOn(false);
  };

  useEffect(() => {
    return () => stopCamera();
  }, []);

  const submitBlob = async (blob: Blob, filename: string) => {
    setLoading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", blob, filename);
      formData.append("recipe_id", recipeId);
      formData.append("step_number", String(step.step_number));

      const res = await fetch(`${apiBase}/api/check-pan`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Pan check failed (HTTP ${res.status})`);
      }
      const data: PanCheckResponse = await res.json();
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Pan check failed");
    } finally {
      setLoading(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    await submitBlob(file, file.name);
  };

  const startCamera = async () => {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
      });
      streamRef.current = stream;
      setCameraOn(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => {});
        }
      }, 60);
    } catch {
      setError("Camera unavailable or permission denied. Upload a pan photo instead.");
    }
  };

  const captureFromCamera = async () => {
    if (!videoRef.current) return;
    const vid = videoRef.current;
    const canvas = document.createElement("canvas");
    canvas.width = vid.videoWidth || 720;
    canvas.height = vid.videoHeight || 540;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
    stopCamera();
    canvas.toBlob(
      async (blob) => {
        if (blob) await submitBlob(blob, "webcam_pan.jpg");
      },
      "image/jpeg",
      0.9
    );
  };

  const testEarlyFrame = async () => {
    const earlyUrl = step.color_checkpoint?.before_frame_url;
    if (!earlyUrl) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}${earlyUrl}`);
      const blob = await res.blob();
      await submitBlob(blob, "early_pan_sample.jpg");
    } catch {
      setError("Could not load early sample frame.");
      setLoading(false);
    }
  };

  const badgeTone =
    result?.verdict === "No Cooking Pan Detected"
      ? "border-red-300 bg-red-50 text-red-900"
      : result?.verdict === "Ready — Move to Next Step"
      ? "border-emerald-300 bg-emerald-50 text-emerald-900"
      : result?.verdict === "Almost There"
      ? "border-amber-300 bg-amber-50 text-amber-900"
      : "border-orange-300 bg-orange-50 text-orange-950";

  return (
    <div className="mt-3 rounded-xl border border-stone-200 bg-stone-50/70 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold text-stone-900">
          <Camera className="h-3.5 w-3.5 text-terracotta-500" />
          <span>Does My Pan Look Ready? (Closed-Loop Verifier)</span>
        </div>
        <button
          type="button"
          onClick={() => {
            if (open) stopCamera();
            setOpen(!open);
          }}
          className="rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-[11px] font-bold text-stone-800 hover:bg-stone-100"
        >
          {open ? "Hide" : "Check My Pan"}
        </button>
      </div>

      {open && (
        <div className="mt-3 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-1.5 font-semibold text-white hover:bg-stone-800">
              <Upload className="h-3.5 w-3.5" />
              Upload Pan Photo
              <input
                type="file"
                accept="image/*"
                capture="environment"
                onChange={handleFileChange}
                disabled={loading}
                className="hidden"
              />
            </label>

            {!cameraOn ? (
              <button
                type="button"
                onClick={startCamera}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-1.5 font-semibold text-stone-800 hover:bg-stone-100"
              >
                <Video className="h-3.5 w-3.5" />
                Use Webcam
              </button>
            ) : (
              <button
                type="button"
                onClick={stopCamera}
                className="inline-flex items-center gap-1 rounded-lg border border-red-300 bg-red-50 px-2.5 py-1.5 font-semibold text-red-800"
              >
                <X className="h-3.5 w-3.5" />
                Cancel Camera
              </button>
            )}

            {step.color_checkpoint && (
              <button
                type="button"
                onClick={testEarlyFrame}
                disabled={loading}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 font-semibold text-amber-900 hover:bg-amber-100"
                title="Tests the early Before frame against the Target frame to verify readiness detection"
              >
                <Flame className="h-3.5 w-3.5" />
                Test w/ Early Pan Frame
              </button>
            )}
          </div>

          {cameraOn && (
            <div className="space-y-2 rounded-xl border border-stone-300 bg-black p-2">
              <video ref={videoRef} playsInline muted className="max-h-56 w-full rounded object-contain" />
              <button
                type="button"
                onClick={captureFromCamera}
                className="w-full rounded-lg bg-emerald-600 py-1.5 font-bold text-white hover:bg-emerald-500"
              >
                Capture &amp; Compare Against Target
              </button>
            </div>
          )}

          {loading && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-amber-950">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Comparing your pan HSV &amp; texture against Dadi&apos;s target frame via Strands Nova Pro...</span>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-2 text-red-800">
              {error}
            </div>
          )}

          {result && (
            <div className="space-y-3 rounded-xl border border-stone-200 bg-white p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-bold ${badgeTone}`}>
                  {result.verdict === "No Cooking Pan Detected" ? (
                    <AlertTriangle className="h-3.5 w-3.5" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  {result.verdict}
                </div>
                <div className="font-mono text-sm font-extrabold text-stone-900">
                  {result.is_valid_pan ? `${result.readiness_pct}% Match` : "Invalid Input"}
                </div>
              </div>

              {!result.is_valid_pan && (
                <div className="rounded-lg border border-red-200 bg-red-50/80 px-3 py-2 text-xs text-red-900">
                  <strong>Anti-Hallucination Shield Triggered:</strong> Detected{" "}
                  <span className="underline">{result.detected_subject}</span> instead of cookware/food — refusing to estimate cooking readiness.
                </div>
              )}

              <div className="h-2 w-full overflow-hidden rounded-full bg-stone-200">
                <div
                  className={`h-full transition-all ${
                    !result.is_valid_pan
                      ? "bg-red-500"
                      : result.readiness_pct >= 82
                      ? "bg-emerald-600"
                      : result.readiness_pct >= 60
                      ? "bg-amber-500"
                      : "bg-orange-600"
                  }`}
                  style={{ width: `${result.is_valid_pan ? Math.max(4, result.readiness_pct) : 0}%` }}
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-lg border border-stone-200 p-1.5">
                  <div className="mb-1 flex items-center justify-between text-[11px] font-semibold">
                    <span>Your Pan</span>
                    <span className="inline-flex items-center gap-1 font-mono text-[10px] text-stone-600">
                      <span
                        className="inline-block h-2.5 w-2.5 rounded-full border border-stone-300"
                        style={{ backgroundColor: result.user_hex }}
                      />
                      {result.user_hsv_summary}
                    </span>
                  </div>
                  <img
                    src={`${apiBase}${result.user_pan_url}`}
                    alt="Your pan snapshot"
                    onClick={() => onZoom?.(`${apiBase}${result.user_pan_url}`, `Your Pan (${result.user_hsv_summary})`)}
                    className="h-36 w-full cursor-zoom-in rounded bg-stone-950 object-contain"
                  />
                </div>

                <div className="rounded-lg border border-emerald-200 p-1.5">
                  <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-emerald-900">
                    <span>Target Frame</span>
                    <span className="inline-flex items-center gap-1 font-mono text-[10px] text-emerald-800">
                      <span
                        className="inline-block h-2.5 w-2.5 rounded-full border border-stone-300"
                        style={{ backgroundColor: result.target_hex }}
                      />
                      {result.target_hsv_summary}
                    </span>
                  </div>
                  <img
                    src={`${apiBase}${result.target_frame_url}`}
                    alt="Target checkpoint frame"
                    onClick={() => onZoom?.(`${apiBase}${result.target_frame_url}`, `Target Checkpoint (${result.target_hsv_summary})`)}
                    className="h-36 w-full cursor-zoom-in rounded bg-stone-950 object-contain"
                  />
                </div>
              </div>

              <div className="space-y-1 text-stone-800">
                <p>
                  <strong>Visual Diagnosis:</strong> {result.diagnosis}
                </p>
                <p className="text-emerald-900">
                  <strong>Next Action:</strong> {result.next_action}
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-stone-100 pt-2 text-[11px] text-stone-500">
                <span>
                  ΔHue {result.hue_gap_deg}° • Sheen gap {result.sheen_gap_pct >= 0 ? "+" : ""}
                  {result.sheen_gap_pct}%
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span>{result.agent_used}</span>
                  {result.tools_used.map((t) => (
                    <span
                      key={t}
                      className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 font-mono text-[10px] text-amber-900"
                    >
                      @tool: {t}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
