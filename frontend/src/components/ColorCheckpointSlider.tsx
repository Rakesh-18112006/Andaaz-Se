"use client";

import React, { useState } from "react";
import { ZoomIn } from "lucide-react";
import { ColorDeltaMetrics } from "@/types/recipe";

interface Props {
  apiBase: string;
  delta: ColorDeltaMetrics;
  onZoom?: (src: string, caption: string) => void;
}

export default function ColorCheckpointSlider({ apiBase, delta, onZoom }: Props) {
  const [splitPct, setSplitPct] = useState<number>(62);

  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-semibold uppercase tracking-wide text-amber-900">
          Before vs. Target Visual State Gate
        </div>
        <div className="flex items-center gap-2 text-xs text-stone-700">
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 border border-stone-200">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full border border-stone-300"
              style={{ backgroundColor: delta.before_hex }}
            />
            Before @ {(delta.before_timestamp_ms / 1000).toFixed(1)}s
          </span>
          <span className="text-stone-400">→</span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 border border-emerald-300">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full border border-stone-300"
              style={{ backgroundColor: delta.target_hex }}
            />
            Target @ {(delta.target_timestamp_ms / 1000).toFixed(1)}s
          </span>
          {onZoom && (
            <>
              <button
                type="button"
                onClick={() =>
                  onZoom(
                    `${apiBase}${delta.before_frame_url}`,
                    `Before Frame @ ${(delta.before_timestamp_ms / 1000).toFixed(1)}s (${delta.before_hsv_summary})`
                  )
                }
                className="inline-flex items-center gap-1 rounded-md border border-stone-200 bg-white px-1.5 py-0.5 text-[11px] font-semibold text-stone-700 hover:bg-stone-100"
              >
                <ZoomIn className="h-3 w-3" />
                Before
              </button>
              <button
                type="button"
                onClick={() =>
                  onZoom(
                    `${apiBase}${delta.target_frame_url}`,
                    `Target Frame @ ${(delta.target_timestamp_ms / 1000).toFixed(1)}s (${delta.target_hsv_summary})`
                  )
                }
                className="inline-flex items-center gap-1 rounded-md border border-emerald-300 bg-white px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-50"
              >
                <ZoomIn className="h-3 w-3" />
                Target
              </button>
            </>
          )}
        </div>
      </div>

      <div className="relative w-full overflow-hidden rounded-lg border border-stone-300 bg-stone-950 select-none">
        <img
          src={`${apiBase}${delta.target_frame_url}`}
          alt="Target visual checkpoint"
          className="block max-h-[460px] w-full object-contain"
        />
        <img
          src={`${apiBase}${delta.before_frame_url}`}
          alt="Before frame"
          className="absolute inset-0 h-full w-full object-contain"
          style={{ clipPath: `inset(0 ${100 - splitPct}% 0 0)` }}
        />
        <div
          className="absolute inset-y-0 w-0.5 bg-white shadow-md"
          style={{ left: `${splitPct}%` }}
        >
          <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-amber-600 px-1.5 py-0.5 text-[10px] font-bold text-white shadow">
            ↔
          </div>
        </div>
        <span className="absolute left-2 top-2 rounded bg-stone-900/80 px-2 py-0.5 text-[11px] font-medium text-white">
          BEFORE ({delta.before_hsv_summary})
        </span>
        <span className="absolute right-2 top-2 rounded bg-emerald-700/90 px-2 py-0.5 text-[11px] font-medium text-white">
          TARGET ({delta.target_hsv_summary})
        </span>
      </div>

      <input
        type="range"
        min={5}
        max={95}
        value={splitPct}
        onChange={(e) => setSplitPct(Number(e.target.value))}
        className="mt-2 w-full accent-amber-600 cursor-pointer"
        aria-label="Compare before and target cooking frames"
      />

      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-stone-700">
        <span>
          <strong className="text-amber-900">Detected Delta:</strong>{" "}
          {delta.visual_delta_summary}
        </span>
        <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] border border-amber-200">
          ΔHue {delta.hue_shift_deg.toFixed(0)}° | Sheen{" "}
          {delta.sheen_increase_pct >= 0 ? "+" : ""}
          {delta.sheen_increase_pct.toFixed(1)}%
        </span>
      </div>
    </div>
  );
}
