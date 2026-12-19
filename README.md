# Andaaz Se — Vernacular Kitchen Intelligence

> Turning intuitive Indian home-cooking phrases (*"thoda sa"*, *"konchem"*, *"taginanta"*, *"ee brown shade lo vegaalandi"*, *"pachi vasana poye varaku"*) into grounded measurements, audio-synced clips, and visual color-transition gates.

---

## Why Existing Video-to-Recipe AI Fails
1. **Audio-only LLMs leave the hard part unsolved:** Piping a cooking video through speech-to-text + a single LLM prompt produces `"Add a little oil"` or `"Cook until color changes"` — useless for first-time cooks.
2. **Naive frame sampling catches motion blur or occluded hands:** Grabbing a single frame at timestamp `t` frequently lands mid-stir or behind a hand.
3. **Color & texture state changes are ignored:** In Indian home cooking, *"when oil floats to the top"* or *"until onions shift to this brown shade"* matters more than fixed timers.

---

## Key Capabilities & Differentiators
* **Multilingual Dual Cue Detector (`te-IN`, `hi-IN`, `en-IN`):** Parses Amazon Transcribe word-level timestamps (plus Custom Kitchen Vocabularies `andaaz-kitchen-te-in-v1` and `andaaz-kitchen-hi-in-v1`) to flag both **vague quantities** (*konchem, thoda sa, chitikedu, taginanta*) and **color/state transitions** (*golden brown, brown shade, peel lifting, paiki oil*).
* **Anti-Blur & Anti-Occlusion Frame Gate:** Samples 5 candidate frames across `[t - 2s, t + 2s]` and ranks them by OpenCV Laplacian sharpness, brightness, and edge density — transparently rejecting blurry candidates in the UI.
* **Before vs. Target HSV Color & Sheen Slider:** Extracts pan-entry (*Before*) and completion (*Target*) frames, computes actual HSV hue shift, saturation, brightness, and specular oil-sheen delta, and renders an interactive split comparison slider with fullscreen zoom.
* **Strands Multi-Agent Pipeline (`@tool` Enabled on Amazon Bedrock):**
  * `DialectIntentAgent`: Normalizes vernacular speech (`te-IN` / `hi-IN`) into concrete English cooking actions.
  * `NaiveTranscriptBaseline`: Runs an authentic single-prompt audio-only LLM baseline for the side-by-side **Naive AI vs. Andaaz Se** comparison.
  * `VisualEstimatorAgent`: Calls Strands `@tool` functions (`inspect_frame_quality`, `inspect_color_delta`, `lookup_indian_culinary_reference`) alongside Bedrock Nova Pro Vision to locate physical anchors (`anchor_bbox`), estimate concrete quantities, and enforce the **Anti-Hallucination Shield** (`Low Confidence` when occluded).
  * `RecipeCompilerAgent` & `SousChefAgent`: Compiles dual-mode recipes (**First-Timer Mode** vs. **Amma / Dadi Mode** with sliced audio clips) plus live step-grounded rescue Q&A (`get_step_telemetry`) and non-linear serving physics scaling (`factor^0.65`).
  * `PanVerifierAgent` (**Closed-Loop `"Check My Pan"`**): Accepts a live webcam snap or phone photo of the cook's pan, calls `@tool get_pan_cv_comparison`, and uses dual-image Bedrock Nova Pro Vision against the step's target frame to return a `0–100%` readiness score (`Ready — Move to Next Step`, `Almost There`, or `Keep Cooking`).
* **Async Job Queue + Live Progress Stepper:** Non-blocking uploads (`POST /api/upload?async_mode=1` + `GET /api/jobs/{job_id}`) stream real-time pipeline stages to the UI.

---

## System Architecture

```mermaid
flowchart LR
    U["User / Cook (Next.js UI)"] -->|MP4 + Language Hint| API["FastAPI Backend"]
    API -->|Extract 16kHz WAV| FF["FFmpeg & OpenCV Engine"]
    API -->|Upload Audio & Final Frames| S3["Amazon S3 Bucket"]
    S3 -->|Media URI + Custom Vocab| TR["Amazon Transcribe (te-IN / hi-IN / en-IN)"]
    TR -->|Word-Level Timestamps JSON| CUE["Multilingual Dual Cue Detector"]

    CUE -->|Quantity & Color/State Windows| FF
    FF -->|5 Frames per Cue: Laplacian Blur Gate| CV["OpenCV Sharpness & HSV Color Delta"]
    FF -->|Slice Start-End MP3| AUD["Step Audio Clips"]

    CV -->|Selected Frame + HSV Metrics| A1["Strands Agent 1: DialectIntentAgent"]
    A1 -->|Normalized Clauses| A2["Strands Agent 2: VisualEstimatorAgent (@tools)"]
    A2 -->|Bedrock Nova Pro Vision + BBox| A3["Strands Agent 3: RecipeCompilerAgent"]

    A3 -->|Compiled Recipe JSON + Trace| API
    API -->|Interactive Cards, Audio Sync, Zoom, Slider| U
    U -->|Mid-Cook Rescue Question| A4["Strands Agent 4: SousChefAgent (Bedrock)"]
```

---

## Verified 5-Video Multilingual Benchmark (`aws_live`)

Evaluated via [`backend/evaluate_benchmark.py`](backend/evaluate_benchmark.py) across 4 Telugu (`te-IN`) and 1 Hindi (`hi-IN`) real home-cooking clips running live on **S3 + Amazon Transcribe + Strands Agents (Bedrock `apac.amazon.nova-pro-v1:0`)**:

| Recipe | Language | Mode | Steps Grounded | Frames Evaluated (Blur Rejected) | End-to-End Latency |
| :--- | :--- | :--- | :---: | :---: | :---: |
| Rice and Lentil Curry | `te-IN` | `aws_live` | 5/5 (4 qty, 0 state) | 25 (20 rejected) | 109.6s |
| Marinated Fried Fish | `te-IN` | `aws_live` | 3/3 (2 qty, 1 state) | 15 (12 rejected) | 56.9s |
| Carrot Fry (`Gajar Halwa`) | `hi-IN` | `aws_live` | 5/5 (0 qty, 2 state) | 25 (20 rejected) | 49.0s |
| Tomato Onion Curry | `te-IN` | `aws_live` | 6/6 (2 qty, 4 state) | 30 (24 rejected) | 55.8s |
| Chicken Fry | `te-IN` | `aws_live` | 7/7 (3 qty, 4 state) | 35 (28 rejected) | 55.8s |

**Totals across 5 videos:** `26` grounded steps, `130` candidate frames evaluated, `104` blurry/suboptimal frames rejected.

---

## Engineering Tradeoffs
* **Sharpness-gated keyframe slicing vs. full-video VLM ingestion:** Sending a 90s raw video to a multimodal LLM costs significantly more tokens, increases latency, and cannot guarantee crisp frame grounding. Sampling `[t - 2s, t + 2s]` around Transcribe word timestamps and filtering with OpenCV Laplacian variance gives deterministic millisecond grounding at a fraction of the cost.
* **Confidence-gated refusal ("Anti-Hallucination Shield"):** If Nova Pro Vision marks `visually_clear=false` (e.g., oil already covered by marinated fish) or OpenCV detects low edge density, the pipeline explicitly flags `Low Confidence` rather than fabricating false precision.
* **Non-linear evaporation scaling:** Scaling servings from `2` to `6` does not blindly multiply cooking time by `3x`; `scale_recipe_physics` scales moisture-evaporation steps by `factor^0.65` and instructs cooks to rely on the target color checkpoint.

---

## Quick Start

### 1. Backend Setup
```bash
cd backend
/opt/homebrew/bin/python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Set S3_BUCKET and AWS_REGION=ap-south-1
```

### 2. Verify AWS Services (`S3`, `Transcribe`, `Strands + Bedrock`)
```bash
backend/.venv/bin/python backend/aws_smoke_test.py
```

### 3. Process the Golden Test Set & Print Benchmark
```bash
backend/.venv/bin/python backend/run_local_demo.py
backend/.venv/bin/python backend/evaluate_benchmark.py
```

### 4. Run Tests
```bash
backend/.venv/bin/pytest -v backend/tests/test_pipeline.py
```

### 5. Start Full-Stack App (`localhost:8000` + `localhost:3000`)
```bash
./start_dev.sh
```
