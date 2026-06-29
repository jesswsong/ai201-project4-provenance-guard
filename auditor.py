import json
import os
from datetime import datetime, timezone
from config import LOG_PATH


def write_log(entry: dict) -> None:
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")


def log_submission(
    *,
    content_id: str,
    creator_id: str | None,
    attribution: str,
    confidence: float,
    llm_score: float,
    stylo_score: float,
) -> None:
    """Write one structured submission entry to the audit log."""
    write_log({
        "content_id":   content_id,
        "creator_id":   creator_id,
        "timestamp":    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "attribution":  attribution,
        "confidence":   confidence,
        "llm_score":    llm_score,
        "stylo_score":  stylo_score,
        "status":       "classified",
        "appeal": None
    })


def read_log(limit: int = 50) -> list[dict]:
    if not os.path.exists(LOG_PATH):
        return []
    with open(LOG_PATH) as f:
        lines = [l for l in f if l.strip()]
    return [json.loads(l) for l in lines[-limit:]]
