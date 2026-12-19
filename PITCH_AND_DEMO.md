# Andaaz Se — 4-Slide Pitch Deck & 2.5-Minute Demo Script
---

## 4-Slide Pitch Deck Outline

### Slide 1: The Problem & Cultural Hook
* **Title:** *Recipes Live in Gestures, Not Teaspoons.*
* **Visual:** Split frame of a home cook pouring oil while saying *"konchem oil"* / *"thoda sa ghee"* vs. a generic AI chatbot outputting `"Add a little oil."`
* **Key Points:**
  * Ask your mother or grandmother how much oil or when to add spices, and you get intuitive cues: *"konchem"*, *"thoda sa"*, *"ee brown shade lo vegaalandi"*, *"pachi vasana poye varaku"*.
  * Audio-only AI loses the **two things beginners actually need**: physical scale (*how much*) and visual state gates (*how it must look before the next step*).

### Slide 2: Solution — Andaaz Se
* **Title:** *Multimodal Grounding for Vernacular Indian Kitchens (`te-IN` + `hi-IN` + `en-IN`)*
* **4 Core Innovations (Show UI Screenshots):**
  1. **Naive AI vs. Andaaz Se:** Real single-prompt LLM baseline side-by-side against frame-grounded steps.
  2. **Anti-Blur Frame Gate + Physical Scale Anchor:** Evaluates 5 frames around each cue via OpenCV Laplacian sharpness, rejects blurry frames, and anchors estimates with Nova Pro bounding boxes.
  3. **Before vs. Target Color & Sheen Slider:** Quantifies actual HSV hue/saturation shift and oil-sheen increase for *"until golden brown"* steps.
  4. **Anti-Hallucination Shield + Amma/Dadi Mode:** Flags `Low Confidence` when the pour is occluded, and embeds click-to-hear original voice clips + live `SousChefAgent` rescue.

### Slide 3: AWS & Strands Agents Architecture
* **Visual:** Mermaid Architecture Diagram (`S3 -> Amazon Transcribe (word timestamps + Custom Vocab) -> DualCueDetector -> OpenCV Sharpness & HSV Engine -> 4 Strands Agents on Bedrock Nova Pro -> Next.js`).
* **Why This Architecture Wins:**
  * **Real Strands `@tool` orchestration:** `VisualEstimatorAgent` and `SousChefAgent` invoke real Python telemetry tools (`inspect_frame_quality`, `inspect_color_delta`, `lookup_indian_culinary_reference`, `get_step_telemetry`).
  * **Cost & Latency Discipline:** Slicing 5 candidate frames around flagged cues avoids expensive full-video VLM ingestion.

### Slide 4: Benchmark Proof & Future Impact
* **Visual:** 5-Video Multilingual Benchmark Table (`aws_live`):
  * **5 real cooking videos** (`4 Telugu + 1 Hindi` — Rice & Lentil Curry, Marinated Fried Fish, Carrot Fry/Gajar Halwa, Tomato Onion Curry, Chicken Fry).
  * **26/26 steps grounded**, **130 frames evaluated**, **104 blurry/suboptimal frames rejected**.
* **Closing Line:** *"Every family has heirloom recipes that disappear because they live in gestures, not teaspoons. Andaaz Se preserves them for every first-time cook."*

---

## Word-for-Word 2.5-Minute Demo Script (`http://localhost:3000`)

### 0:00–0:25 — The Hook (Play 6s of Video)
> *"Ask your mom or grandmother how to make a curry, and she won't say 15 milliliters of oil—she'll say 'konchem oil' or 'thoda sa ghee' while pouring, and 'ee brown shade lo vegaalandi'—fry until this exact brown shade. If you feed that video to standard speech-to-text and a single LLM prompt, AI fails completely."*

*(Action: Select **Tomato Onion Curry** or **Chicken Fry** in the Golden Test Set bar and play 5 seconds where the cue happens.)*

### 0:25–1:15 — Proving We Solved "The Hard Part"
> *"Look at the **Naive AI vs. Andaaz Se** tab. On the left is a real single-prompt Bedrock summary of the transcript—it leaves measurements vague and gives zero visual reference. On the right, **Andaaz Se** anchors every cue to exact timestamps and frames."*

*(Action: Switch to **Interactive Recipe** tab.)*
> *"Click **Hear Clip** to hear the original Telugu instruction, or toggle between **Amma/Dadi Mode** and **First-Timer Mode**. For color-change steps, our OpenCV engine extracts Before and Target frames and measures actual HSV hue and oil-sheen shifts—you can drag the slider and click **Zoom** to inspect the exact transition. Open **Inspect 5 candidates**—you can see how our Laplacian blur gate evaluated 5 frames around the timestamp and automatically rejected blurry motion frames. And when the pan is already covered—like in **Marinated Fried Fish**—our **Anti-Hallucination Shield** refuses to fake precision and marks **Low Confidence**."*

### 1:15–1:55 — AWS Depth: Strands `@tool` Trace + Live Sous-Chef
> *"Under the hood, we don't just wrap one prompt. Open **Agent Trace X-Ray**: audio goes to **S3** and **Amazon Transcribe** with Telugu and Hindi kitchen custom vocabularies for word-level timestamps. Then **Strands Agents** on **Amazon Bedrock Nova Pro** actually invoke our OpenCV telemetry tools—`inspect_frame_quality`, `inspect_color_delta`, and `lookup_indian_culinary_reference`—and return dynamic bounding boxes synced back to S3."*

*(Action: Briefly show **Agent Trace X-Ray** `@tool:` pills, switch back to **Interactive Recipe**, open **"Does My Pan Look Ready?" -> Check My Pan**, click **Test w/ Early Pan Frame** (or snap a photo) to show **Strands PanVerifierAgent** returning `30% Match — Keep Cooking` with `@tool: get_pan_cv_comparison`, then bump **Servings** from `2` to `6` to highlight the `factor^0.65` evaporation physics note.)*

### 1:55–2:30 — Benchmark & Closing
> *"We tested Andaaz Se live across five real Telugu and Hindi cooking videos: 26 out of 26 steps grounded, 130 candidate frames scored, and 104 blurry frames filtered out automatically. Andaaz Se preserves family recipes that live in intuition, and makes them foolproof for first-timers."*
