import uuid
from datetime import datetime, timezone
from flask import Flask, request, jsonify
from auditor import read_log, log_submission, write_log
from detector import detect

app = Flask(__name__)

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.route("/")
def home():
    return "Provenance Guard is running."


@app.route("/submit", methods=["POST"])
@limiter.limit("5 per minute; 100 per day")
def submit():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    creator_id = data.get("creator_id")

    if not text:
        return jsonify({"error": "'text' is required and must not be empty."}), 400

    content_id = str(uuid.uuid4())

    result = detect(text)       # runs both signals + confidence-weighted combine

    label_info = {
        "label":       result["label"],        # machine key: likely_ai / likely_human / uncertain
        "short":       result["short"],        # display label shown to user
        "description": result["description"],  # full explanation paragraph
    }

    response = {
        "content_id":  content_id,
        "score":       result["score"],
        "confidence":  result["confidence"],
        **label_info,
        "signals": {
            "llm":         result["signals"]["llm"],
            "stylometric": result["signals"]["stylometric"],
        },
    }

    log_submission(
        content_id=content_id,
        creator_id=creator_id,
        attribution=result["label"],
        confidence=result["confidence"],
        llm_score=result["signals"]["llm"]["raw_score"],
        stylo_score=result["signals"]["stylometric"]["raw_score"],
    )

    return jsonify(response), 200
    
@app.route("/appeal", methods=["POST"])
def appeal():
    """
    Accept an appeal for a prior classification.

    Required fields:
      content_id        — ID returned by /submit
      creator_reasoning — why the creator disputes the label

    Optional fields:
      creator_id      — who is appealing
      expected_label  — likely_ai | likely_human | uncertain
    """
    data = request.get_json(silent=True) or {}

    content_id        = (data.get("content_id") or "").strip()
    creator_reasoning = (data.get("creator_reasoning") or "").strip()
    creator_id        = data.get("creator_id")
    expected_label    = data.get("expected_label")

    if not content_id:
        return jsonify({"error": "'content_id' is required."}), 400
    if not creator_reasoning:
        return jsonify({"error": "'creator_reasoning' is required."}), 400

    if expected_label is not None:
        valid_labels = {"likely_ai", "likely_human", "uncertain"}
        if expected_label not in valid_labels:
            return jsonify({"error": f"'expected_label' must be one of: {sorted(valid_labels)}"}), 400

    # Look up the original submission to carry its scores into the appeal log entry.
    entries = read_log()
    original = next((e for e in reversed(entries) if e.get("content_id") == content_id), None)
    if original is None:
        return jsonify({"error": f"No submission found for content_id '{content_id}'."}), 404

    appeal_entry = {
        "content_id":  content_id,
        "creator_id":  creator_id or original.get("creator_id"),
        "timestamp":   datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "attribution": original.get("attribution"),
        "confidence":  original.get("confidence"),
        "llm_score":   original.get("llm_score"),
        "stylo_score": original.get("stylo_score"),
        "status":      "under review",
        "appeal": {
            "creator_reasoning": creator_reasoning,
            "expected_label":    expected_label,
        },
    }

    write_log(appeal_entry)

    return jsonify({
        "content_id": content_id,
        "status":     "under review",
        "message":    "Your appeal has been received and logged.",
    }), 200


@app.route("/log", methods=["GET"])
def view_log():
    return jsonify({"entries": read_log()})
    

if __name__ == "__main__":
    app.run(port=5001, debug=True)
    