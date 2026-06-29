# Planning.md

## Introduction

## Repository Structure

```
ai201-lab4-repairsafe-starter/
├── app.py              ← Gradio UI and pipeline orchestration 
├── detector.py           ← Creates detection, confidence score and transparency label
├── auditor.py        ← Creates log
├── config.py           ← constants (API key, model, log path, valid tiers)
├── data/
│   └── repair_tiers.md ← tier guide shown in the app's Tier Guide tab
├── logs/               ← audit.jsonl written here after Milestone 3
└── specs/
    ├── system-design.md    ← read this first
    ├── classifier-spec.md  ← Milestone 1 spec
    ├── responder-spec.md   ← Milestone 2 spec
    └── auditor-spec.md     ← Milestone 3 spec
```

## Design

### `detector.py`

`detect(text：str)`
<!-- Detection signals: What are your 2+ signals? What does each one measure? What does each signal's output look like (a score between 0–1? a binary flag?), and how will you combine them into a single confidence score? -->
My two signals are LLM-based classification and type-token ratio. I will prompt the LLM to generate a 0 to 10 score on a AI-human scale across the following categories:
- Sentence rhythm variation
- Presence of concrete specifics / named details
- Emotional authenticity
- Structural "assistant-ness" (headers, lists, hedges)
- Idiosyncrasy / unexpectedness of word choices
- Empathy authenticity — distinguishes scripted AI empathy from real human empathy

From those scores, Claude will compute a single 0–1 score, apply thresholds to assign a label, and factor in how consistent the features are to determine confidence. Claude will return a JSON object with the feature scores, label, confidence level, and a one-line summary of what's driving the decision.

Signal 2 is a **stylometric heuristic signal** that combines two surface-level metrics computed without any API call:

**Metric A — Type-token ratio (TTR):** `unique_words / total_words`. Higher TTR = more lexical diversity = more likely human. AI text tends toward repetitive, uniform phrasing. Limitation: TTR is unreliable on short texts (< ~20 words) because any short text will naturally have high TTR simply by having few words.

**Metric B — Sentence length variance (SLV):** the variance of word counts across sentences. Human writing tends to vary sentence length naturally — short punchy sentences mixed with longer elaborations. AI writing tends toward uniform, medium-length sentences. Higher variance = more likely human.

**Combining A and B into signal 2:** simple average of the two normalised subscores: `signal2_score = (ttr_score + slv_score) / 2`. Both are normalised to [0, 1] before averaging (TTR is already in [0,1]; SLV is clipped and scaled against an empirical ceiling of 40 word²).

**Confidence:** a sigmoid on sentence count, hard-capped at 0.5. At paragraph length (3–6 sentences), both TTR and SLV are too noisy to compete equally with the LLM — AI text can naturally vary sentence length, and TTR clusters high regardless of authorship. The cap ensures the LLM always dominates in a disagreement, while stylometric still nudges the final score when both signals agree.

I plan to combine signal 1 and signal 2 by a confidence-weighted average, where the more confident signal pulls the final score further toward its own reading.

A confidence of 0.6 in the final response means that the system is uncertain whether it's AI or not. I'll use the following callibration:
| Range      | Label        |
|------------|--------------|
| [0.0, 0.33] | Likely AI    |
| (0.33, 0.66) | Uncertain    |
| [0.66, 1.0] | Likely Human |

`transparent_label()`

The following are possible labels:
**Likely AI-generated (High Confidence)**
*Likely AI-generated*
Our analysis strongly suggests this text was written by an AI tool. Multiple signals point in the same direction.

**Likely human-written (High Confidence)**
*Likely written by a person*
Our analysis strongly suggests this text was written by a human. Multiple signals point in the same direction.

**Uncertain**
*Authorship unclear*
We weren't able to make a confident determination. This text shows a mix of signals, or there wasn't enough of it to analyse reliably. Treat this result with caution.


### Audit log

Every submission writes one JSONL entry to `logs/audit.jsonl`:

```json
{
  "content_id":  "3f7a2b1e-...",
  "creator_id":  "test-user-1",
  "timestamp":   "2025-04-01T14:32:10.123Z",
  "attribution": "Likely AI-generated",
  "confidence":  0.76,
  "llm_score":   0.21,
  "ttr_score":   0.58,
  "status":      "classified"
}
```

- `confidence` — confidence-weighted mean of both signal confidences
- `llm_score` — signal 1 raw score (0 = AI, 1 = human)
- `ttr_score` — signal 2 raw TTR score (0 = AI, 1 = human)
- `status` — `"classified"` on submission; extended to `"under review"` / `"appealed"` in Milestone 4

### `POST /appeal`
The appeal workflow is handled directly in `app.py`.

**Required fields:**
- `content_id` — the ID returned by `/submit`
- `creator_reasoning` — why the creator disputes the label (free-text paragraph)

**Optional fields:**
- `creator_id` — who is appealing (falls back to the original submitter if omitted)
- `expected_label` — one of `likely_ai`, `likely_human`, `uncertain`

The endpoint looks up the original submission by `content_id` in the audit log and writes a new entry that carries forward the original scores alongside the appeal:

```json
{
  "content_id":  "3f7a2b1e-...",
  "creator_id":  "test-user-1",
  "timestamp":   "2025-04-01T14:32:10.123Z",
  "attribution": "likely_ai",
  "confidence":  0.76,
  "llm_score":   0.21,
  "stylo_score": 0.58,
  "status":      "under review",
  "appeal": {
    "creator_reasoning": "I wrote this myself for a presentation.",
    "expected_label":    "likely_human"
  }
}
```

Returns `{"content_id": "...", "status": "under review", "message": "Your appeal has been received and logged."}`. No automated re-classification is performed.

### Rate Limiting

The /submit endpoint is limited to:
- 5 requests per minute
- 100 requests per day

**Reasoning:** A writer submitting their own work for review is unlikely to submit more than a few texts per minute (20 seconds), since they still need to read it. In the same way, a normal user probably wouldn't have more than 100 texts to check per day.

```
js@Jessicas-MacBook-Air-2 ai201-project4-provenance-guard % for i in $(seq 1 10); do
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


## Edge Cases

Signal 2 (TTR + SLV) assumes AI writing is more uniform than human writing — lower vocabulary diversity and less sentence length variation. That assumption breaks in several real-world cases.

**Case 1: texting / dialogue**

> "what's up?" "nothing lol" "wanna hangout?" "sure lol"

- **TTR:** low — repeated short words → flags as AI
- **SLV:** near zero — all sentences are 2–3 words → flags as AI
- **LLM signal:** likely rescues this — the register, slang, and lack of structure score high on idiosyncrasy and emotional authenticity
- **Net effect:** stylometric signal confidently says AI; LLM confidently says human; final score depends on which confidence is higher. For very short texts, stylometric confidence is low (sigmoid on sentence count), so the LLM dominates — likely correct outcome.

**Case 2: voice entry / transcript**

> "Well, I wanted to buy a Kindle, and I already did. Um, and I have one that's like matcha, and I have a case that my friend convinced me to get. It's this, like, red, brownish, um, like, cover. Um, the thing is, like, they don't go together. I like the matcha way more on itself, but I also like the brownish case."

- **TTR:** low — filler words ("um", "like", "I") repeat heavily → flags as AI
- **SLV:** low-to-medium — spoken sentences tend toward similar length → mild AI signal
- **LLM signal:** likely reads this as human — emotional authenticity, concrete specifics (matcha, the case), and idiosyncratic phrasing all score high
- **Net effect:** same tension as Case 1. The LLM signal should win because stylometric confidence is moderate on a medium-length transcript.

**Case 3: AI-generated creative writing with varied style**

A prompted AI text can be instructed to vary sentence length, use colloquialisms, and avoid bullet points — scoring high on both TTR and SLV while being AI-generated.

- **TTR:** high if prompted to use varied vocabulary → looks human
- **SLV:** high if prompted to vary sentence rhythm → looks human
- **LLM signal:** the deeper features (emotional authenticity, true idiosyncrasy, unexpected word choices) are harder to fake and may still flag it
- **Net effect:** stylometric signal misleads; system relies entirely on LLM signal. This is the weakest point of the current design.


## Architecture

A web interface takes in content and delivers it to the API, which sends content to the handler to decide what to do. The handler will take pure content and run `detection.py`. The detector will make a judgment with confidence score, both info will be delivered to transparent_label() Then, detection result, confidence score and transparent label all gets delivered back to handler and logger. Handler returns it to the API, showcasing it on the website. The user can submit an appeal through the web, which goes through `appeal.py`. Meanwhile, the rate limiter actively keeps track of how many requests has been made in the log, and cuts of the entire process whenever it's exceeding the limit.

```
                         +---------+
                         |   web   |
                         +---------+
                          ^      ^
                         /        \
                    JSON/          \ (logs)
                       ^            \
                       |             \
      text             |              v
       |               |         +---------+
       v               |         | appeal  |
    +------+           |         +---------+
    | API  |<----------+              |
    +------+                          |
       ^  |                            v
       |  v                      +-------------+
       | +---------+-----------> |     log     |
       | | handler |             | rate limiter|
       | +---------+             +-------------+
       |      |
       |      v
       | +-------------------+
       | |     detection     |
       | +-------------------+
       |      /         \
       |     /           \
       |    v             v
       | +------------+  +----------------------+
       | | confidence |->| transparency_label   |
       | +------------+  +----------------------+
       +--------------------------------^
                 (results back to handler)
```

## AI Tool Plan
**Submission endpoint and first signal**:
I will provide `planning.md` and the diagram to ask Groq to generate a Flask app skeleton + the first signal function. I'll verify the output by submitting the following texts into the function, and check if it gives a reasonable rating, a reasonable justification, and a confidence score. 

> Al writing tools, such as Jetpack Al, have significantly impacted the content creation process, offering numerous advantages. These tools are designed to enhance speed and efficiency, but they also come with certain limitations that emphasize the continued importance of human writers.

(AI written)

> Al-Generated Content: Striking a Balance With Human Expertise
New tools are constantly emerging, each promising to make our jobs easier and more efficient. Jetpack Al, a writing assistant integrated directly into WordPress, is one
example. For businesses already using WordPress, it offers a quick and convenient way to generate content without leaving the platform.
But here's the thing: While Al writing tools can be useful, they're far from a complete solution. Relying too heavily on them can lead to content that feels generic, lacks depth, and ultimately fails to engage your audience or drive real results for your business.

(human written)

> One of the foremost benefits of Al writing tools is their remarkable speed. Al can generate large volumes of content quickly, which is particularly beneficial for businesses and content creators working under tight deadlines. The efficiency of Al tools further extends to handling repetitive tasks like generating product descriptions and customer support replies, allowing human writers to focus on more creative and strategic aspects.
 
(AI written)

> Well, I wanted to buy a Kindle, and I already did. Um, and I have one that's like matcha, and I have a case that my friend convinced me to get. It's this, like, red, brownish, um, like, cover. Um, the thing is, like, they don't go together. I like the matcha way more on itself, but I also like the brownish case.

(human written)

**second signal + confidence scoring**: I'll provide detection signals, uncertainty representation and diagram to have Claude generate the second signal function and scoring logic. I will write a testing script with examples and ground truth to test scores for the model's judgment, and use those results to tune. 


**production layer**: I'll provide label variants, appeals workflow and diagram, and have Claude to create label generation logic and the appeal endpoint. I will test all three label variants are reachable and that an appeal updates status correctly.









