"use client";

import React, { useEffect, useState } from "react";
import { RotateCcw, X, ZoomIn, ZoomOut } from "lucide-react";

interface Props {
  src: string | null;
  caption?: string;
  onClose: () => void;
}

export default function ImageZoomModal({ src, caption, onClose }: Props) {
  const [scale, setScale] = useState<number>(1);

  useEffect(() => {
    setScale(1);
  }, [src]);

  useEffect(() => {
    if (!src) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "+" || e.key === "=") {
        setScale((s) => Math.min(4, Number((s + 0.5).toFixed(1))));
      }
      if (e.key === "-") {
        setScale((s) => Math.max(0.5, Number((s - 0.5).toFixed(1))));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [src, onClose]);

  if (!src) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-black/90 backdrop-blur-sm"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
    >
      {/* Top Toolbar */}
      <div
        className="flex items-center justify-between gap-3 border-b border-white/10 bg-stone-950/90 px-4 py-3 text-white"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="truncate text-xs font-medium text-stone-200">
          {caption || "Frame Preview"}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setScale((s) => Math.max(0.5, Number((s - 0.5).toFixed(1))))}
            className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-2.5 py-1.5 text-xs font-semibold hover:bg-white/20"
            title="Zoom out (-)"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="min-w-[44px] text-center font-mono text-xs text-amber-300">
            {Math.round(scale * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setScale((s) => Math.min(4, Number((s + 0.5).toFixed(1))))}
            className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-2.5 py-1.5 text-xs font-semibold hover:bg-white/20"
            title="Zoom in (+)"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setScale(1)}
            className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-2.5 py-1.5 text-xs font-semibold hover:bg-white/20"
            title="Reset zoom"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            1x
          </button>
          <button
            type="button"
            onClick={onClose}
            className="ml-2 inline-flex items-center gap-1 rounded-lg bg-white/15 px-2.5 py-1.5 text-xs font-semibold hover:bg-red-600/80"
            title="Close (Esc)"
          >
            <X className="h-4 w-4" />
            Close
          </button>
        </div>
      </div>

      {/* Scrollable Zoom Area */}
      <div
        className="flex-1 overflow-auto flex items-center justify-center p-6"
        onClick={onClose}
      >
        <img
          src={src}
          alt={caption || "Zoomed cooking frame"}
          onClick={(e) => {
            e.stopPropagation();
            setScale((s) => (s >= 2.5 ? 1 : Number((s + 0.5).toFixed(1))));
          }}
          style={{
            transform: `scale(${scale})`,
            transformOrigin: "center center",
          }}
          className="max-h-[82vh] max-w-[90vw] cursor-zoom-in rounded-lg object-contain transition-transform duration-150 shadow-2xl"
        />
      </div>
    </div>
  );
}
