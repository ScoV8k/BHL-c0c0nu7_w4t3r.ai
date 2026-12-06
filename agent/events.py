"""Turn pipeline output into the text event the agent receives.

The pipeline (Whisper -> cleaning LLM -> basal-omni -> rules engine) runs before the agent,
so a new incident reaches the agent already labelled. Labels follow basal.classify() output.
"""

REVIEW_THRESHOLD = 0.6  # same threshold the rules engine uses for "do sprawdzenia"


def format_labels(labels: dict) -> str:
    lines = []
    for axis, lab in labels.items():
        value = lab["value"]
        value = str(value).lower() if isinstance(value, bool) else value
        mark = " (to review)" if lab["confidence"] < REVIEW_THRESHOLD else ""
        lines.append(f"- {axis} = {value} (confidence {lab['confidence']:.2f}){mark}")
    return "\n".join(lines)


def new_incident_event(incident_id: int, summary: str, fields: dict, labels: dict,
                       evaluation: dict | None = None) -> str:
    """Event text for a freshly evaluated incident (pipeline -> agent)."""
    parts = [f"New incident #{incident_id}.", f"Summary: {summary}"]
    if fields:
        parts.append("Fields: " + ", ".join(f"{k}={v}" for k, v in fields.items()))
    parts.append("Labels from basal-omni:\n" + format_labels(labels))
    if evaluation:
        rules = [f"{k}={v}" for k, v in evaluation.items() if k in ("priority", "scenario", "gap_minutes")]
        if evaluation.get("reasons"):
            rules.append("reasons: " + "; ".join(evaluation["reasons"]))
        parts.append("Rules engine: " + ", ".join(rules))
    parts.append("Brief the operator: what happened, priority and why, what to do next.")
    return "\n".join(parts)
