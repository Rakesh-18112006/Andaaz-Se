"""Multilingual (Telugu, Hindi, Indian English) Dual Cue Detector.

Detects two classes of intuitive cooking cues from timestamped transcripts:
1. QUANTITY cues: vague or gesture-based measurements ("konchem", "thoda sa", "taginanta")
2. STATE_CHANGE cues: visual/color/aroma transitions ("rang badal jaaye", "golden colour", "pachi vasana poye varaku")
"""

from __future__ import annotations

import re
from app.schemas import CueType, DetectedCue, TranscriptSegment

QUANTITY_PATTERNS: list[tuple[str, str]] = [
    # Telugu (Unicode & Tenglish)
    (r"కొంచెం|కొద్దిగా", "కొంచెం (a little)"),
    (r"తగినంత|సరిపడా", "తగినంత (as needed)"),
    (r"చిటికెడు", "చిటికెడు (a pinch)"),
    (r"\bkonchem\b|\bkoddiga\b", "konchem (a little)"),
    (r"\btaginanta\b|\bsaripada\b|\bruchi ki saripada\b", "taginanta (to taste)"),
    (r"\bchitikedu\b", "chitikedu (a pinch)"),
    (r"\bintha\b|\bandaza\b", "intha (this much)"),
    # Hindi (Devanagari & Hinglish)
    (r"थोड़ा\s*सा|थोड़ा|थोड़ी\s*सी", "थोड़ा सा (a little)"),
    (r"स्वाद\s*अनुसार|स्वादानुसार", "स्वाद अनुसार (to taste)"),
    (r"इतना\s*सा|इतना", "इतना (this much)"),
    (r"चुटकी\s*भर|चुटकी", "चुटकी भर (a pinch)"),
    (r"अंदाज़े\s*से|अंदाजे\s*से", "अंदाज़े से (by estimation)"),
    (r"\bthoda\s*sa\b|\bthoda\b|\bthodi\s*si\b", "thoda sa (a little)"),
    (r"\bswad\s*anusar\b", "swad anusar (to taste)"),
    (r"\bitna\b|\bandaze\s*se\b|\bandaaz\s*se\b", "itna / andaze se"),
    (r"\bchutki\b", "chutki (a pinch)"),
    # Indian English
    (r"\ba\s+little\b|\blittle\s+bit\b|\bsplash\s+of\b|\bpinch\s+of\b|\bto\s+taste\b|\bas\s+needed\b|\bsome\s+(oil|ghee|water|salt|turmeric|chilli|milk)\b", "vague English quantity"),
]

STATE_CHANGE_PATTERNS: list[tuple[str, str]] = [
    # Telugu (Unicode & Tenglish)
    (r"రంగు\s*మార|కలర్\s*(మార|వస్త)|గోల్డెన్\s*బ్రౌన్|బ్రౌన్\s*షేడ్|గోల్డెన్|బ్రౌన్", "కలర్ / బ్రౌన్ షేడ్ checkpoint"),
    (r"పచ్చి\s*వాసన", "పచ్చి వాసన పోయే వరకు (until raw smell leaves)"),
    (r"(నూనె|ఆయిల్).{0,18}(పైకి|తేల|విడిచి)|పైకి\s*ఆయిల్", "పైకి ఆయిల్ తేలే వరకు (oil separation)"),
    (r"పీల్.{0,18}(బయటికి|తీసుకో|రావాలి)|స్మాష్", "skin peel / mash visual gate"),
    (r"మంచిగా.{0,12}ఫ్రై|ఫ్రై\s*అయిన|వేగిన\s*తరువాత|వేగాక|వేగాలండి|మగ్గాక|మగ్గాలండి|మగ్గిన|వేయించ|చిక్కగా|ఉడికి|ఉడకబెట్టాలి", "roast / fry visual checkpoint"),
    (r"\b(colour|color)\s*(change|maaraka|vache|mare)\b", "colour change checkpoint"),
    (r"\bgolden\s*(brown|colour|color)?\b", "golden brown checkpoint"),
    (r"\bpachi\s*vasana\b", "pachi vasana poye varaku"),
    (r"\bnune\s*(paiki|thele)\b", "nune paiki thele varaku (oil separates)"),
    (r"\bvegaka\b|\bmaggaka\b|\bchikkaga\b|\budikaka\b", "roast / soften / thicken state"),
    # Hindi (Devanagari & Hinglish)
    (r"रंग\s*बदल|सुनहरा|लाल\s*होने", "रंग बदलने तक (color change)"),
    (r"तेल\s*छोड़|घी\s*छोड़|पिघल\s*जा|मेल्ट", "घी पिघलने / तेल छोड़ने तक (melt / oil separation)"),
    (r"कच्चापन|सूख\s*जा|भुन\s*जा|अच्छी\s*तरह.{0,10}भून|भूनेंगे", "bhuna / roast checkpoint"),
    (r"\brang\s*(badal|change)\b|\bsunhera\b", "rang badal jaaye (color shift)"),
    (r"\btel\s*chhod\b|\bghee\s*chhod\b", "tel chhod de (oil separates)"),
    (r"\bsookh\s*ja\b|\bbhun\s*ja\b|\bkachapan\b", "bhuna / dry state"),
    # English-IN
    (r"\b(turns?\s+golden|golden\s+brown|changes?\s+colo[u]?r|raw\s+smell|oil\s+separates|translucent|thickens|carameliz)\w*", "visual state transition"),
]


def _find_phrase_timestamp(segment: TranscriptSegment, match_start_char: int) -> tuple[int, int]:
    """Map a character offset inside a segment to its closest word-level timestamp."""
    if not segment.words:
        return segment.start_ms, segment.end_ms

    cursor = 0
    for token in segment.words:
        idx = segment.text.find(token.word, cursor)
        if idx == -1:
            idx = cursor
        token_end_char = idx + len(token.word)
        if token_end_char >= match_start_char:
            return token.start_ms, token.end_ms
        cursor = token_end_char
    return segment.start_ms, segment.end_ms


COOKING_ACTION_VERBS = re.compile(
    r"వేసు|వేయ|యాడ్|ఫ్రై|కలుపు|కట్|ఉడక|మగ్గ|స్మాష్|తీసుకో|పెట్టు|పాన్|నూనె|ఆయిల్|టమాటో|ఉల్లి|మారినేషన్|మసాలా|"
    r"डाल|भून|पका|काट|मिला|कढ़ाई|"
    r"\b(add|fry|roast|mix|stir|cook|boil|cut|chop|heat|pan|simmer|mash|marinat)\b",
    flags=re.IGNORECASE,
)

NON_COOKING_BANTER = re.compile(
    r"కామెంట్|షేర్|సేవ్|సబ్స్క్రైబ్|ఇష్టము|కాస్ట్\s*ఎక్కువ|ప్రైస్|చేయమని\s*చెప్ప|రోజులు\s*అవుతుంద|"
    r"\b(comment|share|subscribe|follow|like\s+this|price|cost)\b",
    flags=re.IGNORECASE,
)


def detect_cues(segments: list[TranscriptSegment]) -> list[DetectedCue]:
    """Scan timestamped transcript segments for quantity and color/state cues."""
    cues: list[DetectedCue] = []
    cue_idx = 1

    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue

        if seg.language == "visual-only":
            center_ms = (seg.start_ms + seg.end_ms) // 2
            cues.append(
                DetectedCue(
                    cue_id=f"cue_{cue_idx:02d}",
                    cue_type=CueType.STATE_CHANGE if cue_idx % 2 == 0 else CueType.TECHNIQUE,
                    original_phrase="Visual scene transition (music / no speech)",
                    matched_keyword="visual scene transition",
                    language="visual-only",
                    timestamp_ms=center_ms,
                    start_ms=seg.start_ms,
                    end_ms=seg.end_ms,
                    context_sentence=text,
                    search_window_start_ms=max(0, center_ms - 1500),
                    search_window_end_ms=center_ms + 1500,
                )
            )
            cue_idx += 1
            continue

        matched_for_segment = False
        for cue_type, pattern_list in (
            (CueType.QUANTITY, QUANTITY_PATTERNS),
            (CueType.STATE_CHANGE, STATE_CHANGE_PATTERNS),
        ):
            for pattern, label in pattern_list:
                match = re.search(pattern, text, flags=re.IGNORECASE)
                if not match:
                    continue
                t_start, t_end = _find_phrase_timestamp(seg, match.start())
                center_ms = (t_start + t_end) // 2
                cues.append(
                    DetectedCue(
                        cue_id=f"cue_{cue_idx:02d}",
                        cue_type=cue_type,
                        original_phrase=match.group(0),
                        matched_keyword=label,
                        language=seg.language,
                        timestamp_ms=center_ms,
                        start_ms=seg.start_ms,
                        end_ms=seg.end_ms,
                        context_sentence=text,
                        search_window_start_ms=max(0, center_ms - 2000),
                        search_window_end_ms=center_ms + 2000,
                    )
                )
                cue_idx += 1
                matched_for_segment = True
                break

        # Only include non-vague segments as TECHNIQUE if they describe an actual cooking action (skip banter)
        if (
            not matched_for_segment
            and len(text.split()) >= 4
            and COOKING_ACTION_VERBS.search(text)
            and not NON_COOKING_BANTER.search(text)
        ):
            center_ms = (seg.start_ms + seg.end_ms) // 2
            cues.append(
                DetectedCue(
                    cue_id=f"cue_{cue_idx:02d}",
                    cue_type=CueType.TECHNIQUE,
                    original_phrase=text[:48],
                    matched_keyword="cooking step checkpoint",
                    language=seg.language,
                    timestamp_ms=center_ms,
                    start_ms=seg.start_ms,
                    end_ms=seg.end_ms,
                    context_sentence=text,
                    search_window_start_ms=max(0, center_ms - 1500),
                    search_window_end_ms=center_ms + 1500,
                )
            )
            cue_idx += 1

    return cues
