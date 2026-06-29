"""
detector.py — AI-authorship detection pipeline.

Signals
-------
1. llm_signal        : LLM scores 5 stylometric features → 0–1 human score + confidence.
2. stylometric_signal: Three heuristic metrics combined into one score:
     a. Type-token ratio (TTR)          — vocabulary diversity
     b. Sentence length variance (SLV)  — rhythm irregularity
     c. Punctuation density (PD)        — informal markers (!, ?, ...)

Both signals return {"raw_score": float, "confidence": float}.
_combine() merges them via confidence-weighted average (planning.md §Design).
"""

import json
import math
from groq import Groq

from config import GROQ_API_KEY, MODEL

_client = Groq(api_key=GROQ_API_KEY)

# ── Thresholds ────────────────────────────────────────────────────────────────
_LIKELY_AI_MAX    = 0.33   
_LIKELY_HUMAN_MIN = 0.66  
                           

_LLM_SYSTEM = """\
You are an expert forensic linguist specialising in AI-vs-human authorship detection.

Score the submitted text on each of the five features below using a 0–10 scale where:
  0 = strongly characteristic of AI-generated writing
 10 = strongly characteristic of human-written text

Features:
  1. sentence_rhythm      – variation in sentence length and structure
  2. concrete_specifics   – presence of named details, proper nouns, personal anecdotes
  3. emotional_authenticity – genuine emotional texture vs. generic sentiment
  4. structural_assistant – prevalence of headers, bullet lists, hedging phrases
     (invert: 0 means lots of AI structure, 10 means none)
  5. lexical_idiosyncrasy – unexpected or distinctive word choices
  6. empathy_authenticity – distinguish performed empathy from real empathy.
     AI-generated supportive/therapeutic text uses scripted patterns: open-ended
     follow-up questions ("Did something happen, or is it more like...?"), mirroring
     phrases ("I'm here to listen"), permission-giving ("you don't have to..."),
     and generic emotional validation with no personal grounding.
     Score 0 if the empathy feels scripted and universal (AI assistant style).
     Score 10 if emotional engagement is specific, grounded, and unpredictable.
     Score 5 if the text is not empathetic in nature (neutral/informational).

Then compute:
  raw_score = mean of the six feature scores, divided by 10  → float in [0, 1]
              (0 = likely AI, 1 = likely human)

Also rate your own confidence in this assessment:
  confidence = float in [0, 1], where 1 means all six features agree strongly.

Return ONLY a JSON object — no prose, no markdown fences — with this exact shape:
{
  "features": {
    "sentence_rhythm":       <int 0-10>,
    "concrete_specifics":    <int 0-10>,
    "emotional_authenticity":<int 0-10>,
    "structural_assistant":  <int 0-10>,
    "lexical_idiosyncrasy":  <int 0-10>,
    "empathy_authenticity":  <int 0-10>
  },
  "raw_score":  <float 0-1>,
  "confidence": <float 0-1>,
  "summary":    "<one sentence explaining the dominant signal>"
}
"""


def llm_signal(text: str) -> dict:
    """
    Call the LLM to score 5 stylometric features.

    Returns
    -------
    dict with keys:
        features   : dict of per-feature scores (0–10)
        raw_score  : float [0, 1]  — 0 = likely AI, 1 = likely human
        confidence : float [0, 1]
        summary    : str
    """
    response = _client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": _LLM_SYSTEM},
            {"role": "user",   "content": f"Text to analyse:\n\n{text}"},
        ],
        temperature=0.0,
    )

    raw = response.choices[0].message.content.strip()

    # Strip accidental markdown fences the model sometimes adds.
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    return json.loads(raw)


# ── Signal 2: Stylometric heuristics (TTR + SLV) ─────────────────────────────

def _sentences(text: str) -> list[list[str]]:
    """Split text into sentences and return each as a list of words."""
    import re
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    return [p.split() for p in parts if p.split()]


def stylometric_signal(text: str) -> dict:
    """
    Two surface-level heuristics combined into one score (planning.md §Design).

    Metric A — Type-token ratio (TTR)
      unique_words / total_words.  Higher = more lexically diverse = more human.
      AI tends toward uniform, repetitive word choice.

    Metric B — Sentence length variance (SLV)
      Variance of per-sentence word counts.  Human writing mixes short punchy
      sentences with longer elaborations; AI tends toward uniform medium length.
      Normalised against an empirical ceiling of 40 word² and clipped to [0, 1].
      (Typical AI variance: 1–10 word². Typical varied human writing: 20–60 word².)

    Combined score: simple average of the two normalised subscores.

    Confidence: sigmoid on sentence count.  SLV is meaningless on 1–2 sentences;
    TTR is unreliable under ~20 words.  Both become credible around 4–5 sentences.
      s=2  → confidence ≈ 0.27
      s=4  → confidence ≈ 0.73
      s=6  → confidence ≈ 0.88
      s=10 → confidence ≈ 0.98
    """
    words = text.lower().split()
    n = len(words)
    if n == 0:
        return {"raw_score": 0.5, "confidence": 0.0, "ttr": 0.5, "slv": 0.5}

    # Metric A: TTR
    ttr = len(set(words)) / n

    # Metric B: SLV
    sents = _sentences(text)
    s = len(sents)
    if s < 2:
        slv_score = 0.5                         # not enough sentences to measure
    else:
        lengths = [len(w) for w in sents]
        mean = sum(lengths) / s
        variance = sum((l - mean) ** 2 for l in lengths) / s
        slv_score = min(variance / 40.0, 1.0)   # normalise; ceiling = 40 word²

    combined = (ttr + slv_score) / 2

    # Confidence: sigmoid on sentence count, capped at 0.5.
    # At paragraph length (3–6 sentences), TTR and SLV are too noisy to compete
    # equally with the LLM signal. The cap ensures the LLM always dominates in
    # a disagreement while stylometric still nudges the score when they agree.
    confidence = round(min(1 / (1 + math.exp(-0.9 * (s - 3))), 0.5), 4)

    return {
        "raw_score":  round(combined, 4),
        "confidence": confidence,
        "ttr":        round(ttr, 4),
        "slv":        round(slv_score, 4),
    }


# ── Combiner ──────────────────────────────────────────────────────────────────

def _combine(llm: dict, stylo: dict) -> tuple[float, float]:
    """
    Confidence-weighted average of both signal scores (planning.md §Design).

    The signal with higher confidence pulls the combined score further toward
    its own reading.  Combined confidence is the mean of both confidences.
    """
    w_llm   = llm["confidence"]
    w_stylo = stylo["confidence"]
    total   = w_llm + w_stylo

    if total == 0:
        return 0.5, 0.0

    score      = (llm["raw_score"] * w_llm + stylo["raw_score"] * w_stylo) / total
    confidence = (w_llm + w_stylo) / 2
    return round(score, 4), round(confidence, 4)


_CONFIDENCE_THRESHOLD = 0.5   # below this, always return Uncertain (planning.md §Design)

def transparent_label(score: float, confidence: float) -> dict:
    """
    Map score + confidence to one of three label variants (planning.md §transparent_label).

    Confidence gates the label: if confidence < 0.6, the system isn't sure enough
    to commit to an AI or Human verdict regardless of the score, so it returns
    Uncertain. Only high-confidence predictions get the strong label text.

      label       — machine key: likely_ai / likely_human / uncertain
      short       — italic display label shown to users
      description — full explanatory paragraph
    """
    if confidence >= _CONFIDENCE_THRESHOLD and score <= _LIKELY_AI_MAX:
        label       = "likely_ai"
        short       = "Likely AI-generated"
        description = (
            "Our analysis strongly suggests this text was written by an AI tool. "
            "Multiple signals point in the same direction."
        )
    elif confidence >= _CONFIDENCE_THRESHOLD and score >= _LIKELY_HUMAN_MIN:
        label       = "likely_human"
        short       = "Likely written by a person"
        description = (
            "Our analysis strongly suggests this text was written by a human. "
            "Multiple signals point in the same direction."
        )
    else:
        label       = "uncertain"
        short       = "Authorship unclear"
        description = (
            "We weren't able to make a confident determination. This text shows "
            "a mix of signals, or there wasn't enough of it to analyse reliably. "
            "Treat this result with caution."
        )

    return {"label": label, "short": short, "description": description}


# ── Public entry point ────────────────────────────────────────────────────────

def detect(text: str) -> dict:
    """
    Run both signals, combine them, and return a full detection result.

    Returns
    -------
    {
        "score":       float,   # 0 = likely AI, 1 = likely human
        "confidence":  float,
        "label":       str,
        "short":       str,
        "description": str,
        "signals": {
            "llm": { features, raw_score, confidence, summary },
            "ttr": { raw_score, confidence }
        }
    }
    """
    llm   = llm_signal(text)
    stylo = stylometric_signal(text)

    score, confidence = _combine(llm, stylo)
    label_info = transparent_label(score, confidence)

    return {
        "score":       score,
        "confidence":  confidence,
        **label_info,
        "signals": {"llm": llm, "stylometric": stylo},
    }
