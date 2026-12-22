"""Confidence scoring and the human review queue.

The model's self-reported confidence is a useful signal but over-confident on its
own, so it is combined with checks the system can verify: did retrieval actually
surface the tables the SQL uses, did the model list open ambiguities, did the query
return rows. Anything under the threshold is answered with a "needs review" banner
and written to the review queue for an analyst to approve or correct.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class ConfidenceReport:
    score: float
    needs_review: bool
    reasons: list[str] = field(default_factory=list)


def score_confidence(
    *,
    model_confidence: float,
    ambiguities: list[str],
    sql_tables: list[str],
    retrieved_tables: set[str],
    row_count: int | None,
    execution_error: str | None,
    guard_warnings: list[str],
    served_by_fallback: bool,
    threshold: float,
) -> ConfidenceReport:
    reasons: list[str] = []
    score = model_confidence
    if model_confidence < threshold:
        reasons.append(f"model confidence {model_confidence:.2f}")

    if ambiguities:
        penalty = min(0.1 * len(ambiguities), 0.3)
        score -= penalty
        reasons.append(f"{len(ambiguities)} open ambiguity(ies)")

    ungrounded = [t for t in sql_tables if t not in retrieved_tables]
    if ungrounded:
        score -= 0.15
        reasons.append(f"tables not found by retrieval: {', '.join(ungrounded)}")

    real_warnings = [w for w in guard_warnings if not w.startswith("row cap")]
    if real_warnings:
        score -= 0.05 * len(real_warnings)
        reasons.extend(real_warnings)

    if served_by_fallback:
        score -= 0.1
        reasons.append("answered by fallback model")

    if execution_error:
        score = 0.0
        reasons.append(f"execution failed: {execution_error}")
    elif row_count == 0:
        score -= 0.2
        reasons.append("query returned no rows")

    score = round(max(0.0, min(1.0, score)), 3)
    return ConfidenceReport(score=score, needs_review=score < threshold, reasons=reasons)


@dataclass
class ReviewItem:
    id: str
    created_at: str
    question: str
    sql: str
    explanation: str
    confidence: float
    reasons: list[str]
    status: str = "pending"         # pending | approved | corrected | rejected
    reviewer_note: str = ""
    corrected_sql: str = ""


class ReviewQueue:
    """Append-only JSONL file; the latest record for an id wins."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, question: str, sql: str, explanation: str, report: ConfidenceReport) -> ReviewItem:
        item = ReviewItem(
            id=uuid.uuid4().hex[:8],
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            question=question,
            sql=sql,
            explanation=explanation,
            confidence=report.score,
            reasons=report.reasons,
        )
        self._append(item)
        return item

    def _append(self, item: ReviewItem) -> None:
        with open(self.path, "a") as f:
            f.write(json.dumps(asdict(item)) + "\n")

    def items(self) -> dict[str, ReviewItem]:
        out: dict[str, ReviewItem] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    out[d["id"]] = ReviewItem(**d)
        return out

    def pending(self) -> list[ReviewItem]:
        return [i for i in self.items().values() if i.status == "pending"]

    def resolve(self, item_id: str, status: str, note: str = "", corrected_sql: str = "") -> ReviewItem:
        if status not in {"approved", "corrected", "rejected"}:
            raise ValueError(f"bad status {status}")
        items = self.items()
        if item_id not in items:
            raise KeyError(item_id)
        item = items[item_id]
        item.status, item.reviewer_note, item.corrected_sql = status, note, corrected_sql
        self._append(item)
        return item
