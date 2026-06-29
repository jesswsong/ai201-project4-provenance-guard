# Provenance Guard

An AI-authorship detection API. Submit a piece of text and get back a structured verdict — likely AI-generated, likely human-written, or uncertain — with confidence scores, signal breakdowns, and a full audit log.

---

## How to Run

```bash
pip install -r requirements.txt
echo "GROQ_API_KEY=your_key_here" > .env
flask run --port 5001
```

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/submit` | Submit text for classification |
| `POST` | `/appeal` | Dispute a classification result |
| `GET`  | `/log`    | View recent audit log entries |

### `POST /submit`

```bash
curl -X POST http://127.0.0.1:5001/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "your text here", "creator_id": "optional-user-id"}'
```

**Response:**
```json
{
  "content_id":  "3f7a2b1e-...",
  "score":       0.21,
  "confidence":  0.78,
  "label":       "likely_ai",
  "short":       "Likely AI-generated",
  "description": "Our analysis strongly suggests this text was written by an AI tool. Multiple signals point in the same direction.",
  "signals": {
    "llm":         { "raw_score": 0.18, "confidence": 0.80, "features": {...}, "summary": "..." },
    "stylometric": { "raw_score": 0.24, "confidence": 0.50, "ttr": 0.81, "slv": 0.12 }
  }
}
```

### `POST /appeal`

```bash
curl -X POST http://127.0.0.1:5001/appeal \
  -H "Content-Type: application/json" \
  -d '{
    "content_id": "3f7a2b1e-...",
    "creator_reasoning": "I wrote this myself.",
    "expected_label": "likely_human"
  }'
```

**Required:** `content_id`, `creator_reasoning`
**Optional:** `creator_id`, `expected_label` (`likely_ai` | `likely_human` | `uncertain`)

---

## Detection Signals

### Signal 1 — LLM Classifier

The LLM scores the submitted text on five features, each from 0 (strongly AI) to 10 (strongly human):

- **Sentence rhythm** — variation in sentence length and structure
- **Concrete specifics** — named details, proper nouns, personal anecdotes
- **Emotional authenticity** — genuine emotional texture vs. generic sentiment
- **Structural assistant-ness** — headers, bullet lists, hedging phrases (inverted: 0 = lots of AI structure)
- **Lexical idiosyncrasy** — unexpected or distinctive word choices

The mean of the five scores, divided by 10, becomes the raw signal score (0–1). The LLM also rates its own confidence based on how consistently the features agree.

**Why this signal:** Surface heuristics like word count and TTR can't capture register, tone, or whether a text contains real personal detail. The LLM can. It's the primary signal because it evaluates the features that actually distinguish AI writing from human writing at the semantic level.

**For real deployment:** The LLM's confidence self-rating is the weakest part — it's not calibrated against ground truth. A deployed system would replace this with a fine-tuned classifier trained on labeled human/AI text pairs, with calibrated probability outputs.

---

### Signal 2 — Stylometric Heuristics (TTR + SLV)

Two surface-level metrics computed locally with no API call:

**Type-token ratio (TTR):** `unique_words / total_words`. Higher = more lexically diverse = more likely human. AI text tends toward repetitive, uniform phrasing.

**Sentence length variance (SLV):** variance of per-sentence word counts, normalised against a ceiling of 40 word². Human writing naturally mixes short and long sentences; AI tends toward uniform medium-length sentences.

Combined score: `(ttr + slv_normalised) / 2`

Confidence is a sigmoid on sentence count, hard-capped at 0.5. At paragraph length (3–6 sentences) both metrics are too noisy to compete equally with the LLM, so the cap ensures the LLM always dominates a disagreement while stylometric still nudges the score when both signals agree.

**Why this signal:** It's fast, free, and catches a different surface property than the LLM. TTR and SLV are most useful as a corroborating signal — when they agree with the LLM, overall confidence rises; when they disagree, the system correctly returns "uncertain."

**For real deployment:** TTR is essentially useless at paragraph length — every text between 50–200 words clusters at 0.75–0.95 regardless of authorship. It would be replaced with something that discriminates at this text length, like perplexity under a small language model, or average dependency parse depth.

---

## Confidence Scoring

The final score is a confidence-weighted average of both signals:

```
final_score = (llm_score × llm_confidence + stylo_score × stylo_confidence)
              / (llm_confidence + stylo_confidence)
```

The signal with higher confidence pulls the combined score further toward its own reading. Combined confidence is the mean of the two signal confidences.

A confidence gate controls labeling: if combined confidence is below 0.6, the system returns "Uncertain" regardless of the score. Only high-confidence predictions get the strong AI or Human label.

### Example: Low-confidence classification

<!-- FILL IN: paste a real log entry with confidence ≤ 0.55 here, ideally one where signals disagreed -->

text: "Al writing tools, such as Jetpack Al, have significantly impacted the content creation process, offering numerous advantages. These tools are designed to enhance speed and efficiency, but they also come with certain limitations that emphasize the continued importance of human writers.", "creator_id": "test-user-1"

Result:
```
{
    "confidence": 0.4945,
    "content_id": "0584597a-0f8c-4d6f-ad2f-26c8ac415e49",
    "description": "We weren't able to make a confident determination. This text shows a mix of signals, or there wasn't enough of it to analyse reliably. Treat this result with caution.",
    "label": "uncertain",
    "score": 0.4704,
    "short": "Authorship unclear",
    "signals": {
        "llm": {
            "confidence": 0.7,
            "features": {
                "concrete_specifics": 2,
                "emotional_authenticity": 2,
                "empathy_authenticity": 5,
                "lexical_idiosyncrasy": 3,
                "sentence_rhythm": 4,
                "structural_assistant": 8
            },
            "raw_score": 0.4,
            "summary": "The text exhibits a formal and generic tone, suggesting it was likely generated by an AI writing tool."
        },
        "stylometric": {
            "confidence": 0.2891,
            "raw_score": 0.6409,
            "slv": 0.3063,
            "ttr": 0.9756
        }
    }
}
```



### Example: High-confidence classification

text: ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after. my friend got the spicy version and said it was better. probably won'\''t go back unless someone drags me there

Result:
```
{
    "confidence": 0.7,
    "content_id": "3257b793-3d0f-4ed2-a3d9-ceabb4d58dc1",
    "description": "Our analysis strongly suggests this text was written by a human. Multiple signals point in the same direction.",
    "label": "likely_human",
    "score": 0.8744,
    "short": "Likely written by a person",
    "signals": {
        "llm": {
            "confidence": 0.9,
            "features": {
                "concrete_specifics": 9,
                "emotional_authenticity": 9,
                "lexical_idiosyncrasy": 7,
                "sentence_rhythm": 8,
                "structural_assistant": 9
            },
            "raw_score": 0.84,
            "summary": "The text exhibits strong characteristics of human-written language, including personal experience, emotional tone, and informal language use."
        },
        "stylometric": {
            "confidence": 0.5,
            "raw_score": 0.9364,
            "slv": 1.0,
            "ttr": 0.8727
        }
    }
}
```
The confidence score was really high because the LLM was extremely confident that this text is human generated, shifting the confidence level to high.

---

## Transparency Labels

The label returned changes based on both the score and the confidence. Three variants:

**Likely AI-generated** — score ≤ 0.33 and confidence ≥ 0.5
> *Likely AI-generated*
> Our analysis strongly suggests this text was written by an AI tool. Multiple signals point in the same direction.

**Likely human-written** — score ≥ 0.66 and confidence ≥ 0.5
> *Likely written by a person*
> Our analysis strongly suggests this text was written by a human. Multiple signals point in the same direction.

**Uncertain** — score in (0.33, 0.66), or confidence < 0.5 regardless of score
> *Authorship unclear*
> We weren't able to make a confident determination. This text shows a mix of signals, or there wasn't enough of it to analyse reliably. Treat this result with caution.

The confidence gate is the important part: a text that scores 0.10 (strongly AI) but where signals disagree enough to produce confidence of 0.45 will return "Authorship unclear" — the system won't claim certainty it doesn't have.

**Reaching `likely_ai`:**
```bash
curl -s -X POST http://127.0.0.1:5001/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "Whats making you sad right now? \n Did something happen today, or is it more like everything caught up with you? \n Im here to listen. You do not have to organize your thoughts first—you can vent, tell the story out of order, or even just say, I do not know why. We can figure it out together.", "creator_id": "test-user-1"}' \
  | python3 -m json.tool
```

```
{
    "confidence": 0.7,
    "content_id": "5070c4b3-f8f2-43d9-8921-142537d9b9ad",
    "description": "We weren't able to make a confident determination. This text shows a mix of signals, or there wasn't enough of it to analyse reliably. Treat this result with caution.",
    "label": "uncertain",
    "score": 0.439,
    "short": "Authorship unclear",
    "signals": {
        "llm": {
            "confidence": 0.9,
            "features": {
                "concrete_specifics": 0,
                "emotional_authenticity": 2,
                "empathy_authenticity": 0,
                "lexical_idiosyncrasy": 2,
                "sentence_rhythm": 4,
                "structural_assistant": 2
            },
            "raw_score": 0.167,
            "summary": "The text exhibits strong characteristics of AI-generated therapeutic writing, with scripted empathetic phrases and a lack of personal or specific details."
        },
        "stylometric": {
            "confidence": 0.5,
            "raw_score": 0.9286,
            "slv": 1.0,
            "ttr": 0.8571
        }
    }
}
```

**Reaching `likely_human`:**
```bash
curl -s -X POST http://127.0.0.1:5001/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after. my friend got the spicy version and said it was better. probably won'\''t go back unless someone drags me there", "creator_id": "test-user-1"}' \
  | python3 -m json.tool
```

```
{
    "confidence": 0.7,
    "content_id": "3257b793-3d0f-4ed2-a3d9-ceabb4d58dc1",
    "description": "Our analysis strongly suggests this text was written by a human. Multiple signals point in the same direction.",
    "label": "likely_human",
    "score": 0.8744,
    "short": "Likely written by a person",
    "signals": {
        "llm": {
            "confidence": 0.9,
            "features": {
                "concrete_specifics": 9,
                "emotional_authenticity": 9,
                "lexical_idiosyncrasy": 7,
                "sentence_rhythm": 8,
                "structural_assistant": 9
            },
            "raw_score": 0.84,
            "summary": "The text exhibits strong characteristics of human-written language, including personal experience, emotional tone, and informal language use."
        },
        "stylometric": {
            "confidence": 0.5,
            "raw_score": 0.9364,
            "slv": 1.0,
            "ttr": 0.8727
        }
    }
}
```

**Reaching `uncertain`:**
```bash
curl -s -X POST http://127.0.0.1:5001/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "Al writing tools, such as Jetpack Al, have significantly impacted the content creation process, offering numerous advantages. These tools are designed to enhance speed and efficiency, but they also come with certain limitations that emphasize the continued importance of human writers.", "creator_id": "test-user-1"}' \
  | python3 -m json.tool
```

```
{
    "confidence": 0.4945,
    "content_id": "0584597a-0f8c-4d6f-ad2f-26c8ac415e49",
    "description": "We weren't able to make a confident determination. This text shows a mix of signals, or there wasn't enough of it to analyse reliably. Treat this result with caution.",
    "label": "uncertain",
    "score": 0.4704,
    "short": "Authorship unclear",
    "signals": {
        "llm": {
            "confidence": 0.7,
            "features": {
                "concrete_specifics": 2,
                "emotional_authenticity": 2,
                "empathy_authenticity": 5,
                "lexical_idiosyncrasy": 3,
                "sentence_rhythm": 4,
                "structural_assistant": 8
            },
            "raw_score": 0.4,
            "summary": "The text exhibits a formal and generic tone, suggesting it was likely generated by an AI writing tool."
        },
        "stylometric": {
            "confidence": 0.2891,
            "raw_score": 0.6409,
            "slv": 0.3063,
            "ttr": 0.9756
        }
    }
}
```

---

## Audit Log

Every submission writes a structured entry to `logs/audit.jsonl`. The log is append-only — appeals write a second entry for the same `content_id` rather than mutating the original.

```json
{
  "content_id":  "3f7a2b1e-...",
  "creator_id":  "test-user-1",
  "timestamp":   "2025-04-01T14:32:10.123Z",
  "attribution": "likely_ai",
  "confidence":  0.76,
  "llm_score":   0.21,
  "stylo_score": 0.58,
  "status":      "classified"
}
```

Appeal entries carry the same fields plus a `status: "under review"` and an `appeal` block:

```json
{
  "content_id":  "3f7a2b1e-...",
  "status":      "under review",
  "appeal": {
    "creator_reasoning": "I wrote this myself for a presentation.",
    "expected_label":    "likely_human"
  }
}
```

**Sample log entries from `GET /log`:**

```json
[
  {"content_id": "71e0a9f2-e20d-4564-8bf3-9a8e78071e9b", "creator_id": "test-user-1", "timestamp": "2026-06-29T03:00:02.934Z", "attribution": "likely_human", "confidence": 0.65, "llm_score": 0.66, "stylo_score": 0.9286, "status": "classified", "appeal": null},
{"content_id": "5070c4b3-f8f2-43d9-8921-142537d9b9ad", "creator_id": "test-user-1", "timestamp": "2026-06-29T03:06:42.094Z", "attribution": "uncertain", "confidence": 0.7, "llm_score": 0.167, "stylo_score": 0.9286, "status": "classified", "appeal": null},
{"content_id": "2c9a947e-e99c-43bd-8a82-a7a185f7c5d8", "creator_id": "test", "timestamp": "2026-06-28T22:59:39.809Z", "attribution": "uncertain", "confidence": 0.55, "llm_score": 0.7, "stylo_score": 0.4257, "status": "under review", "appeal": {"creator_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.", "expected_label": null}}

]
```

View recent entries: `GET /log`

---

## Rate Limiting

`POST /submit` is limited to **5 requests per minute** and **100 requests per day**.

A writer submitting their own work for review is unlikely to submit more than a few texts per minute — each result warrants reading before the next submission. The per-day cap prevents automated scraping while giving a genuine user ample daily quota.

Verified with a 10-request loop — requests 6–10 return `429`:

```
for i in $(seq 1 10); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:5001/submit \
    -H "Content-Type: application/json" \
    -d '{"text": "This is a test submission for rate limit testing purposes only.", "creator_id": "ratelimit-test"}'
done
200
200
200
200
200
429
429
429
429
429
```

---

## Known Limitations

**Short AI paragraphs with naturally varied sentence length will be misclassified as uncertain.**

The SLV metric measures variance across sentences. With only 3–4 sentences, one longer sentence creates high variance by chance — a 3-sentence AI paragraph scoring SLV=0.74 looks "human" to signal 2, even when the LLM correctly flags it as AI. The LLM's dominance (via the 0.5 confidence cap on stylometric) prevents full misclassification, but it pulls the combined confidence down enough that the label often stays "uncertain" instead of "likely_ai." This is a structural problem with SLV at paragraph length, not a tuning issue.

Similarly, **voice transcripts and casual dialogue** will score low on both TTR and SLV (repetitive vocabulary, short uniform sentences) and will be flagged as AI by signal 2 even when they're clearly human. The LLM rescues these cases by scoring high on emotional authenticity and idiosyncrasy, but the combined confidence ends up lower than it should be.

---

## Spec Reflection

**Where the spec helped:** The planning spec's decision to separate `label` (machine key), `short` (display label), and `description` (explanation paragraph) into three distinct fields forced a clean separation early on. Without that, the implementation would have conflated the machine-readable attribution value with the user-facing text, which would have made the appeal endpoint harder to build — the appeal log stores `attribution: "likely_ai"` rather than the display string, which is easier to validate and query.

**Where the implementation diverged:** Initially, I thought the spec described signal 2 as one stylometric signal, so I designed one that's purely TTR-based. During implementation, TTR turned out to be nearly useless at paragraph length — all texts clustered at 0.75–0.95 regardless of authorship. Sentence length variance (SLV) was added as a second metric within signal 2, with the SLV ceiling requiring empirical tuning (400 → 40 word²) after the first test run showed every text scoring near zero on SLV. The final signal 2 is meaningfully different from what the spec anticipated, and its confidence is hard-capped at 0.5 — a design decision not in the original spec — because testing showed it consistently misled the combiner on AI text.

---

## AI Tool Usage

**1. Generating the Flask skeleton and LLM signal**

I provided `planning.md` and the architecture diagram and asked Claude to generate the Flask app skeleton with a `POST /submit` stub and the first signal function. It produced a working `llm_signal()` with a well-structured system prompt and JSON parsing, and a `_combine()` function that matched my planned confidence-weighted average. I overrode the SLV ceiling it chose (400 word²) after testing showed every text scoring near zero — the right value turned out to be 40 word², which I found empirically by looking at actual sentence length variances in the test texts.

**2. Designing the multi-feature LLM scoring approach and confidence combination**

My original plan was for the LLM to output a single AI/human score. I was skeptical of this — a single number generated without any grounding felt arbitrary and hard to interpret. I asked Claude how to make the LLM output more reliable and explainable. It suggested scoring multiple stylometric categories independently (sentence rhythm, concrete specifics, emotional authenticity, etc.) and averaging them into a final score, which gives each prediction an audit trail of feature-level reasoning rather than an opaque number.

I adopted that structure and directed Claude to implement it. I then faced a separate design question: how to combine the LLM score and the stylometric signal score into a final prediction when they might disagree. Claude proposed several options — equal weighting, fixed weighting, and confidence-weighted averaging. I chose confidence-weighted averaging because it means the signal that is more certain about its reading pulls the final score further toward its own result, which matched my intuition about how disagreement should be handled. Claude implemented the combiner; the choice of approach was mine.
