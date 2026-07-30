"""
ai.py — swappable AI service module.

Exposes two functions used by the rest of the app:
    transcribe_audio(audio_bytes, mimetype) -> str
    analyze_transcript(transcript, context) -> dict (matches the `feedback` shape)

The provider is chosen by the AI_PROVIDER env var (default: "openai").
To swap providers, add a new `_transcribe_<provider>` / `_analyze_<provider>`
pair below and route to it in the public functions.

If AI_API_KEY is missing OR any call fails, we degrade gracefully and return
clear placeholder data so the rest of the app (UI, DB, progress tracking)
keeps working end-to-end without a working key.
"""

import os
import json
import re
import requests

PROVIDER = os.environ.get("AI_PROVIDER", "openai")
API_KEY = os.environ.get("AI_API_KEY", "")

OPENAI_BASE = "https://api.openai.com/v1"


def has_key():
    return bool(API_KEY)


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def transcribe_audio(audio_bytes: bytes, mimetype: str = "audio/webm") -> str:
    """Transcribe audio bytes to text. Returns '' on failure/no key."""
    if not audio_bytes:
        return ""
    if not has_key():
        return ""

    if PROVIDER == "openai":
        return _transcribe_openai(audio_bytes, mimetype)

    return ""


def analyze_transcript(transcript: str, context: dict) -> dict:
    """
    Analyze a transcript and return the structured feedback dict matching
    the `feedback` collection shape. Falls back to a rule-based / placeholder
    analysis if no key is configured or the AI call fails, so the app still
    demonstrates the full feature set without external dependencies.
    """
    if not transcript or not transcript.strip():
        return _empty_feedback("No speech was detected in this recording. Try again and speak clearly into your mic.")

    if has_key() and PROVIDER == "openai":
        try:
            result = _analyze_openai(transcript, context)
            if result:
                return result
        except Exception as e:
            print(f"[ai.py] OpenAI analysis failed, falling back to rule-based: {e}")

    return _rule_based_analysis(transcript, context)


# ---------------------------------------------------------------------------
# OpenAI provider
# ---------------------------------------------------------------------------

def _transcribe_openai(audio_bytes: bytes, mimetype: str) -> str:
    try:
        ext = "webm" if "webm" in mimetype else "wav" if "wav" in mimetype else "m4a"
        files = {"file": (f"audio.{ext}", audio_bytes, mimetype)}
        data = {"model": "whisper-1"}
        headers = {"Authorization": f"Bearer {API_KEY}"}
        resp = requests.post(
            f"{OPENAI_BASE}/audio/transcriptions",
            headers=headers,
            files=files,
            data=data,
            timeout=60,
        )
        if resp.status_code == 200:
            return resp.json().get("text", "").strip()
        print(f"[ai.py] Whisper error {resp.status_code}: {resp.text[:300]}")
        return ""
    except Exception as e:
        print(f"[ai.py] Transcription exception: {e}")
        return ""


ANALYSIS_PROMPT = """You are an encouraging English speaking coach. Analyze the transcript below \
from a student practicing spoken English (they read something, then explained it out loud).

Context: {context}

Transcript:
\"\"\"{transcript}\"\"\"

Return ONLY valid JSON (no markdown fences, no prose) matching exactly this shape:
{{
  "fillerWords": [{{"word": "um", "count": 3, "examples": ["...sentence with um..."]}}],
  "rewrites": [{{"original": "...", "improved": "..."}}],
  "vocabulary": [{{"term": "good", "suggestions": ["excellent", "remarkable"]}}],
  "pronunciation": {{"score": 78, "issues": [{{"word": "comfortable", "hint": "KUMF-tur-bul"}}]}},
  "delivery": {{"pauses": "a few long pauses noticed", "fumbling": "minor", "slurring": "none", "paceWpm": 132, "tips": ["..."]}},
  "confidence": {{"score": 72, "tips": ["..."]}},
  "expressionsNote": "Best-effort note or empty string",
  "modelAnswer": "A short, polished 2-4 sentence example of how a fluent speaker would explain the same point.",
  "score": 76,
  "summary": "Warm 2-3 sentence encouraging summary with concrete focus points."
}}
Base pronunciation/pace/confidence estimates on the transcript's phrasing, sentence complexity, \
filler frequency and structure since you cannot hear audio directly. Be realistic but encouraging.
"""


def _analyze_openai(transcript: str, context: dict) -> dict:
    prompt = ANALYSIS_PROMPT.format(context=json.dumps(context or {}), transcript=transcript)
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": "You are a precise JSON-only API. Never include markdown fences."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
    }
    resp = requests.post(f"{OPENAI_BASE}/chat/completions", headers=headers, json=body, timeout=60)
    if resp.status_code != 200:
        print(f"[ai.py] Chat completion error {resp.status_code}: {resp.text[:300]}")
        return None

    content = resp.json()["choices"][0]["message"]["content"].strip()
    content = re.sub(r"^```(json)?|```$", "", content, flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(content)
        return _normalize_feedback(parsed)
    except json.JSONDecodeError as e:
        print(f"[ai.py] Failed to parse model JSON: {e} | content: {content[:300]}")
        return None


# ---------------------------------------------------------------------------
# Rule-based fallback (no key required) — keeps the app fully functional
# ---------------------------------------------------------------------------

FILLERS = ["um", "uh", "like", "you know", "actually", "basically", "so yeah", "kind of", "sort of"]


def _rule_based_analysis(transcript: str, context: dict) -> dict:
    lower = transcript.lower()
    words = re.findall(r"[a-zA-Z']+", transcript)
    word_count = max(len(words), 1)

    filler_words = []
    for f in FILLERS:
        count = len(re.findall(r"\b" + re.escape(f) + r"\b", lower))
        if count > 0:
            sentence_hits = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript) if f in s.lower()]
            filler_words.append({"word": f, "count": count, "examples": sentence_hits[:2]})

    # crude vocabulary richness: repeated common/weak words
    weak_words = ["good", "nice", "very", "thing", "stuff", "great"]
    vocabulary = []
    for w in weak_words:
        if lower.count(w) >= 1:
            suggestions_map = {
                "good": ["excellent", "solid", "compelling"],
                "nice": ["pleasant", "enjoyable", "delightful"],
                "very": ["remarkably", "truly", "notably"],
                "thing": ["aspect", "element", "detail"],
                "stuff": ["material", "content", "ideas"],
                "great": ["outstanding", "impressive", "remarkable"],
            }
            vocabulary.append({"term": w, "suggestions": suggestions_map.get(w, ["a stronger synonym"])})

    total_fillers = sum(f["count"] for f in filler_words)
    est_seconds = max(context.get("actualSpeakingSeconds", 60), 15)
    pace_wpm = round(word_count / (est_seconds / 60))

    pronunciation_score = max(50, 90 - total_fillers * 3)
    confidence_score = max(45, 88 - total_fillers * 4)
    overall = round((pronunciation_score + confidence_score) / 2)

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript) if len(s.strip()) > 40]
    rewrites = []
    for s in sentences[:2]:
        rewrites.append({
            "original": s,
            "improved": s[:1].upper() + s[1:].rstrip(".") + ".",
        })

    return {
        "fillerWords": filler_words,
        "rewrites": rewrites,
        "vocabulary": vocabulary,
        "pronunciation": {
            "score": pronunciation_score,
            "issues": [],
        },
        "delivery": {
            "pauses": "Not enough data without an AI key — connect one for detailed pause detection.",
            "fumbling": "unknown",
            "slurring": "unknown",
            "paceWpm": pace_wpm,
            "tips": ["Try speaking a little slower and pausing between ideas instead of using filler words."],
        },
        "confidence": {
            "score": confidence_score,
            "tips": ["Take a breath before you start — a strong first sentence sets the tone."],
        },
        "expressionsNote": "",
        "modelAnswer": "Connect an AI key to unlock a polished model-answer example here.",
        "score": overall,
        "summary": (
            f"Nice work getting {word_count} words out! You used {total_fillers} filler word(s) — "
            "keep an eye on those. This is placeholder feedback because no AI key is configured; "
            "add one in your environment variables for full AI-powered analysis."
        ),
    }


def _empty_feedback(message: str) -> dict:
    return {
        "fillerWords": [],
        "rewrites": [],
        "vocabulary": [],
        "pronunciation": {"score": 0, "issues": []},
        "delivery": {"pauses": "", "fumbling": "", "slurring": "", "paceWpm": 0, "tips": []},
        "confidence": {"score": 0, "tips": []},
        "expressionsNote": "",
        "modelAnswer": "",
        "score": 0,
        "summary": message,
    }


def _normalize_feedback(d: dict) -> dict:
    """Make sure all expected keys exist even if the model omits one."""
    base = _empty_feedback("")
    base.update(d or {})
    return base
