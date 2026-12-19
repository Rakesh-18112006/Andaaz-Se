"use client";

import React from "react";
import { Activity, CheckCircle2, AlertTriangle } from "lucide-react";
import { AgentTraceEvent, PipelineMetrics } from "@/types/recipe";

interface Props {
  trace: AgentTraceEvent[];
  metrics: PipelineMetrics;
}

export default function AgentTraceDrawer({ trace, metrics }: Props) {
  return (
    <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-amber-600" />
          <h3 className="text-sm font-bold text-stone-900">
            Strands Multi-Agent Execution Trace
          </h3>
        </div>
        <span className="rounded-full bg-stone-100 px-2.5 py-0.5 font-mono text-xs text-stone-700">
          Mode: {metrics.processing_mode} • {metrics.total_duration_ms}ms
        </span>
      </div>

      <div className="space-y-2">
        {trace.map((ev, idx) => (
          <div
            key={`${ev.agent_name}-${idx}`}
            className="flex items-start justify-between gap-3 rounded-xl border border-stone-100 bg-stone-50/70 p-2.5 text-xs"
          >
            <div className="flex items-start gap-2">
              {ev.status === "completed" ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              ) : (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              )}
              <div>
                <div className="font-semibold text-stone-900">
                  {ev.agent_name}{" "}
                  <span className="font-normal text-stone-500">— {ev.action}</span>
                </div>
                <p className="mt-0.5 text-stone-600">{ev.detail}</p>
                {ev.tools_used && ev.tools_used.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {ev.tools_used.map((toolName) => (
                      <span
                        key={toolName}
                        className="rounded-md border border-amber-200 bg-amber-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-900"
                      >
                        @tool: {toolName}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <span className="shrink-0 font-mono text-[11px] text-stone-500">
              {ev.duration_ms}ms
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
