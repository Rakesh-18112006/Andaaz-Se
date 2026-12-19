"use client";

import React, { useState } from "react";
import { Sparkles, Send } from "lucide-react";
import { RecipeStep } from "@/types/recipe";

interface Props {
  apiBase: string;
  recipeId: string;
  activeStep: RecipeStep | null;
}

export default function SousChefPanel({ apiBase, recipeId, activeStep }: Props) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [agentUsed, setAgentUsed] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const ask = async (promptText: string) => {
    if (!promptText.trim()) return;
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/sous-chef`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipe_id: recipeId,
          step_number: activeStep?.step_number ?? 1,
          question: promptText,
        }),
      });
      const data = await res.json();
      setAnswer(data.answer);
      setAgentUsed(data.agent_used);
    } catch {
      setAnswer("Could not reach SousChefAgent. Check that the backend is running on port 8000.");
    } finally {
      setLoading(false);
    }
  };

  const quickPrompts = activeStep?.rescue_tips?.map((r) => r.symptom) ?? [
    "Too watery",
    "Started sticking",
    "Added too much salt",
  ];

  return (
    <div className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-terracotta-500" />
          <h3 className="text-sm font-bold text-stone-900">
            Live Sous-Chef Rescue{" "}
            {activeStep ? `(Step ${activeStep.step_number})` : ""}
          </h3>
        </div>
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5">
        {quickPrompts.map((symptom) => (
          <button
            key={symptom}
            type="button"
            onClick={() => {
              setQuestion(symptom);
              ask(symptom);
            }}
            className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100 transition"
          >
            {symptom}?
          </button>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(question);
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask mid-cook (e.g. 'My pan is smoking' or 'Still smells raw')..."
          className="flex-1 rounded-xl border border-stone-200 px-3 py-2 text-xs focus:border-amber-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center gap-1 rounded-xl bg-stone-900 px-3 py-2 text-xs font-semibold text-white hover:bg-stone-800 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          {loading ? "..." : "Ask"}
        </button>
      </form>

      {answer && (
        <div className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-stone-800">
          <p className="leading-relaxed">{answer}</p>
          {agentUsed && (
            <div className="mt-1.5 text-[11px] font-medium text-emerald-800">
              Answered by {agentUsed}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
