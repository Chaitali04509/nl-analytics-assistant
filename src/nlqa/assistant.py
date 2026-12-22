"""End-to-end: question -> retrieve -> generate -> guard -> execute -> score -> log."""

from __future__ import annotations

import csv
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from nlqa.config import Settings
from nlqa.db import Backend, QueryResult
from nlqa.dictionary import build_chunks, load_dictionary, table_names
from nlqa.generator import Generation, GenerationError, SQLGenerator
from nlqa.guard import UnsafeSQLError, check_sql
from nlqa.retriever import BM25Retriever
from nlqa.review import ConfidenceReport, ReviewQueue, score_confidence


@dataclass
class Answer:
    question: str
    sql: str
    explanation: str
    result: QueryResult | None
    confidence: ConfidenceReport
    generation: Generation | None
    error: str | None = None
    review_id: str | None = None
    retrieved_ids: list[str] = field(default_factory=list)
    latency_s: float = 0.0


USAGE_FIELDS = [
    "timestamp", "question", "backend", "model", "prompt_version", "confidence",
    "needs_review", "error", "row_count", "latency_s", "input_tokens", "output_tokens", "source",
]


class Assistant:
    def __init__(self, settings: Settings, backend: Backend, generator: SQLGenerator | None = None):
        self.settings = settings
        self.backend = backend
        self.dictionary = load_dictionary(settings.dictionary_path)
        self.allowed_tables = set(table_names(self.dictionary))
        self.retriever = BM25Retriever(build_chunks(self.dictionary))
        self.generator = generator or SQLGenerator(settings.model, settings.effort)
        self.review_queue = ReviewQueue(settings.log_dir / "review_queue.jsonl")
        self.usage_path = settings.log_dir / "usage.csv"

    def ask(self, question: str, *, source: str = "cli", enqueue_review: bool = True) -> Answer:
        t0 = time.perf_counter()
        context, hits = self.retriever.context_for(question, self.settings.retrieval_k)
        retrieved_tables = {h.chunk.table for h in hits if h.chunk.table}
        # tables pulled in for their summaries count as retrieved too
        retrieved_tables |= {
            line.split()[2].rstrip(":") for line in context.splitlines() if line.startswith("- Table ")
        }

        gen: Generation | None = None
        sql, explanation, error, result = "", "", None, None
        guard_warnings: list[str] = []
        sql_tables: list[str] = []
        try:
            gen = self.generator.generate(question, context)
            explanation = gen.explanation
            if not gen.sql:
                error = "model declined: question not answerable from this dataset"
            else:
                guarded = check_sql(gen.sql, self.allowed_tables, self.settings.max_rows)
                sql, guard_warnings, sql_tables = guarded.sql, guarded.warnings, guarded.tables
                result = self.backend.run(sql)
        except GenerationError as e:
            error = f"generation: {e}"
        except UnsafeSQLError as e:
            sql = gen.sql if gen else ""
            error = f"guard: {e}"
        except Exception as e:  # warehouse errors: bad column, type mismatch, ...
            error = f"execution: {e}".splitlines()[0][:300]

        report = score_confidence(
            model_confidence=gen.model_confidence if gen else 0.0,
            ambiguities=gen.ambiguities if gen else [],
            sql_tables=sql_tables,
            retrieved_tables=retrieved_tables,
            row_count=len(result.rows) if result else None,
            execution_error=error,
            guard_warnings=guard_warnings,
            served_by_fallback=bool(gen and gen.notes),
            threshold=self.settings.review_threshold,
        )
        answer = Answer(
            question=question, sql=sql, explanation=explanation, result=result,
            confidence=report, generation=gen, error=error,
            retrieved_ids=[h.chunk.id for h in hits],
            latency_s=round(time.perf_counter() - t0, 2),
        )
        if report.needs_review and enqueue_review:
            answer.review_id = self.review_queue.add(question, sql, explanation, report).id
        self._log_usage(answer, source)
        return answer

    def _log_usage(self, a: Answer, source: str) -> None:
        self.usage_path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.usage_path.exists()
        with open(self.usage_path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=USAGE_FIELDS)
            if new:
                w.writeheader()
            g = a.generation
            w.writerow({
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "question": a.question,
                "backend": self.backend.name,
                "model": g.model if g else self.settings.model,
                "prompt_version": g.prompt_version if g else "",
                "confidence": a.confidence.score,
                "needs_review": a.confidence.needs_review,
                "error": a.error or "",
                "row_count": len(a.result.rows) if a.result else "",
                "latency_s": a.latency_s,
                "input_tokens": g.input_tokens if g else 0,
                "output_tokens": g.output_tokens if g else 0,
                "source": source,
            })
