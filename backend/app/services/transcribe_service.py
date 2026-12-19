"""Speech transcription via Amazon Transcribe (with word-level timestamps) and VTT/SRT fallback."""

from __future__ import annotations

import json
import re
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings
from app.schemas import TranscriptSegment, WordToken
from app.services.frame_analyzer import extract_audio_wav


def _parse_vtt_timestamp_ms(ts: str) -> int:
    """Convert HH:MM:SS.mmm or MM:SS.mmm to milliseconds."""
    parts = ts.strip().replace(",", ".").split(":")
    if len(parts) == 3:
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    elif len(parts) == 2:
        h, m, s = 0, int(parts[0]), float(parts[1])
    else:
        return 0
    return int((h * 3600 + m * 60 + s) * 1000)


def parse_vtt_or_srt(sub_path: Path, language: str = "te-IN") -> list[TranscriptSegment]:
    """Parse .vtt or .srt (including YouTube inline <HH:MM:SS.mmm><c>word</c> rolling captions)."""
    raw = sub_path.read_text(encoding="utf-8", errors="ignore")
    lines = raw.splitlines()
    time_re = re.compile(
        r"(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})"
    )
    inline_ts_re = re.compile(r"<(\d{1,2}:\d{2}:\d{2}\.\d{3})>")

    # Collect timed word tokens from rolling YouTube VTT or plain SRT lines
    all_words: list[WordToken] = []
    seen_line_keys: set[str] = set()

    i = 0
    while i < len(lines):
        m = time_re.search(lines[i])
        if not m:
            i += 1
            continue
        start_ms = _parse_vtt_timestamp_ms(m.group(1))
        end_ms = _parse_vtt_timestamp_ms(m.group(2))
        i += 1
        block_lines: list[str] = []
        while i < len(lines) and lines[i].strip():
            block_lines.append(lines[i].strip())
            i += 1

        if end_ms - start_ms < 80 or not block_lines:
            continue

        # Prefer the line containing YouTube inline word timestamps (<00:00:..><c>)
        tagged_lines = [ln for ln in block_lines if "<c>" in ln or inline_ts_re.search(ln)]
        target_line = tagged_lines[-1] if tagged_lines else block_lines[-1]
        plain_clean = re.sub(r"<[^>]+>", "", target_line).strip()
        if not plain_clean or plain_clean in seen_line_keys:
            continue
        seen_line_keys.add(plain_clean)

        if tagged_lines:
            # Parse exact inline timestamps: first word uses cue start_ms, subsequent <ts> precede each word
            parts = inline_ts_re.split(target_line)
            # parts = [word0, ts1, chunk1, ts2, chunk2, ...]
            tokens_in_line: list[tuple[str, int]] = []
            first_word = re.sub(r"<[^>]+>", "", parts[0]).strip()
            if first_word:
                for w in first_word.split():
                    tokens_in_line.append((w, start_ms))
            for k in range(1, len(parts), 2):
                ts_ms = _parse_vtt_timestamp_ms(parts[k])
                chunk = re.sub(r"<[^>]+>", "", parts[k + 1]).strip() if k + 1 < len(parts) else ""
                for w in chunk.split():
                    tokens_in_line.append((w, ts_ms))

            for idx_w, (w_text, w_start) in enumerate(tokens_in_line):
                w_end = tokens_in_line[idx_w + 1][1] if idx_w + 1 < len(tokens_in_line) else end_ms
                w_end = max(w_start + 120, w_end)
                all_words.append(
                    WordToken(word=w_text, start_ms=w_start, end_ms=w_end, confidence=0.92, language=language)
                )
        else:
            words_raw = plain_clean.split()
            span = max(100, end_ms - start_ms)
            step = span / max(1, len(words_raw))
            for idx_w, w_text in enumerate(words_raw):
                w_start = int(start_ms + idx_w * step)
                w_end = int(start_ms + (idx_w + 1) * step)
                all_words.append(
                    WordToken(word=w_text, start_ms=w_start, end_ms=w_end, confidence=0.9, language=language)
                )
        i += 1

    # Group words into ~10-13 word cooking clauses or pause gaps > 800ms
    segments: list[TranscriptSegment] = []
    buf: list[WordToken] = []
    seg_id = 1

    def flush() -> None:
        nonlocal seg_id, buf
        if not buf:
            return
        segments.append(
            TranscriptSegment(
                segment_id=seg_id,
                text=" ".join(t.word for t in buf),
                start_ms=buf[0].start_ms,
                end_ms=buf[-1].end_ms,
                language=language,
                words=list(buf),
            )
        )
        seg_id += 1
        buf = []

    for tok in all_words:
        if buf and (tok.start_ms - buf[-1].end_ms > 850 or len(buf) >= 12):
            flush()
        buf.append(tok)
    flush()
    return segments


def parse_aws_transcribe_json(payload: dict, fallback_lang: str = "te-IN") -> tuple[str, list[TranscriptSegment]]:
    """Parse Amazon Transcribe JSON output into segments with exact word-level timestamps."""
    results = payload.get("results", {})
    lang_code = results.get("language_code") or fallback_lang
    items = results.get("items", [])

    segments: list[TranscriptSegment] = []
    current_words: list[WordToken] = []
    current_text: list[str] = []
    seg_id = 1

    def flush_segment() -> None:
        nonlocal seg_id, current_words, current_text
        if not current_words:
            return
        text = " ".join(current_text).replace(" ,", ",").replace(" .", ".").strip()
        segments.append(
            TranscriptSegment(
                segment_id=seg_id,
                text=text,
                start_ms=current_words[0].start_ms,
                end_ms=current_words[-1].end_ms,
                language=lang_code,
                words=list(current_words),
            )
        )
        seg_id += 1
        current_words = []
        current_text = []

    for item in items:
        item_type = item.get("type")
        alts = item.get("alternatives", [])
        content = alts[0].get("content", "") if alts else ""
        conf = float(alts[0].get("confidence", "0.95")) if alts else 0.95

        if item_type == "pronunciation":
            start_ms = int(float(item["start_time"]) * 1000)
            end_ms = int(float(item["end_time"]) * 1000)
            if current_words and (start_ms - current_words[-1].end_ms > 900):
                flush_segment()
            current_words.append(
                WordToken(
                    word=content,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    confidence=conf,
                    language=lang_code,
                )
            )
            current_text.append(content)
            # Split into readable cooking clauses every ~14 words or >0.9s pause
            if len(current_words) >= 14:
                flush_segment()
        elif item_type == "punctuation":
            if current_text:
                current_text[-1] = f"{current_text[-1]}{content}"
            if content in {".", "?", "!", "।"}:
                flush_segment()

    flush_segment()
    return lang_code, segments


KITCHEN_VOCABULARIES: dict[str, tuple[str, list[str]]] = {
    "te-IN": (
        "andaaz-kitchen-te-in-v1",
        [
            "కొంచెం",
            "తగినంత",
            "సరిపడా",
            "చిటికెడు",
            "నూనె",
            "నెయ్యి",
            "ఆయిల్",
            "పసుపు",
            "గరం-మసాలా",
            "మారినేషన్",
            "గోల్డెన్-బ్రౌన్",
            "పచ్చి-వాసన",
            "కడాయి",
        ],
    ),
    "hi-IN": (
        "andaaz-kitchen-hi-in-v1",
        [
            "थोड़ा-सा",
            "अंदाज़े-से",
            "स्वाद-अनुसार",
            "चुटकी-भर",
            "कढ़ाई",
            "घी",
            "तड़का",
            "हल्दी",
            "गरम-मसाला",
            "रंग-बदल",
            "भुन-जाए",
            "खोया",
        ],
    ),
}


def ensure_kitchen_vocabulary(transcribe_client, language_code: str) -> str | None:
    """Create/reuse an Indian kitchen Custom Vocabulary; attach only when READY."""
    spec = KITCHEN_VOCABULARIES.get(language_code)
    if not spec:
        return None
    vocab_name, phrases = spec
    try:
        resp = transcribe_client.get_vocabulary(VocabularyName=vocab_name)
        if resp.get("VocabularyState") == "READY":
            return vocab_name
        return None
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"NotFoundException", "BadRequestException"}:
            try:
                transcribe_client.create_vocabulary(
                    VocabularyName=vocab_name,
                    LanguageCode=language_code,
                    Phrases=phrases,
                )
            except Exception:
                pass
        return None


def transcribe_with_aws(
    video_path: Path,
    work_dir: Path,
    language_hint: str = "te-IN",
) -> Tuple[str, list[TranscriptSegment]]:
    """Upload audio to S3 and run Amazon Transcribe with word-level timestamps."""
    if not settings.s3_bucket:
        raise RuntimeError("S3_BUCKET is not configured in backend/.env")

    wav_path = work_dir / f"{video_path.stem}.wav"
    extract_audio_wav(video_path, wav_path)

    s3 = boto3.client("s3", region_name=settings.aws_region)
    transcribe = boto3.client("transcribe", region_name=settings.aws_region)

    job_id = f"andaaz-{uuid.uuid4().hex[:10]}"
    s3_key = f"inputs/{job_id}.wav"

    try:
        s3.upload_file(str(wav_path), settings.s3_bucket, s3_key)
        media_uri = f"s3://{settings.s3_bucket}/{s3_key}"

        job_kwargs: dict = {
            "TranscriptionJobName": job_id,
            "Media": {"MediaFileUri": media_uri},
            "MediaFormat": "wav",
        }
        if language_hint == "auto":
            job_kwargs["IdentifyLanguage"] = True
            job_kwargs["LanguageOptions"] = settings.transcribe_languages
        else:
            job_kwargs["LanguageCode"] = language_hint
            vocab_name = ensure_kitchen_vocabulary(transcribe, language_hint)
            if vocab_name:
                job_kwargs["Settings"] = {"VocabularyName": vocab_name}

        transcribe.start_transcription_job(**job_kwargs)

        deadline = time.time() + 180
        while time.time() < deadline:
            resp = transcribe.get_transcription_job(TranscriptionJobName=job_id)
            status = resp["TranscriptionJob"]["TranscriptionJobStatus"]
            if status == "COMPLETED":
                transcript_uri = resp["TranscriptionJob"]["Transcript"]["TranscriptFileUri"]
                with urllib.request.urlopen(transcript_uri, timeout=30) as f:
                    raw_json = f.read().decode("utf-8")
                (work_dir / "aws_transcribe.json").write_text(raw_json, encoding="utf-8")
                payload = json.loads(raw_json)
                return parse_aws_transcribe_json(payload, fallback_lang=language_hint)
            if status == "FAILED":
                reason = resp["TranscriptionJob"].get("FailureReason", "Unknown Transcribe error")
                raise RuntimeError(f"Amazon Transcribe failed: {reason}")
            time.sleep(3)

        raise TimeoutError("Amazon Transcribe job timed out after 180s")
    except (ClientError, BotoCoreError) as exc:
        raise RuntimeError(f"AWS Transcribe/S3 error: {exc}") from exc
