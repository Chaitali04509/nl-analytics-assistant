"""Command line: `nlqa ask`, `nlqa review`, `nlqa context`."""

from __future__ import annotations

import argparse
import sys

from nlqa.config import get_settings


def _print_table(columns: list[str], rows: list[tuple], limit: int = 25) -> None:
    shown = rows[:limit]
    widths = [max(len(str(c)), *(len(str(r[i])) for r in shown)) if shown else len(str(c)) for i, c in enumerate(columns)]
    print(" | ".join(str(c).ljust(w) for c, w in zip(columns, widths)))
    print("-+-".join("-" * w for w in widths))
    for r in shown:
        print(" | ".join(str(v).ljust(w) for v, w in zip(r, widths)))
    if len(rows) > limit:
        print(f"... {len(rows) - limit} more rows")


def cmd_ask(args: argparse.Namespace) -> int:
    from nlqa.assistant import Assistant
    from nlqa.db import get_backend

    settings = get_settings()
    assistant = Assistant(settings, get_backend(settings))
    a = assistant.ask(args.question)
    if a.confidence.needs_review:
        print(f"⚠  NEEDS REVIEW (confidence {a.confidence.score:.2f}) — review id {a.review_id}")
        for r in a.confidence.reasons:
            print(f"   - {r}")
        print("   Treat this answer as a draft until an analyst approves it.\n")
    else:
        print(f"confidence {a.confidence.score:.2f}\n")
    if a.explanation:
        print(a.explanation, "\n")
    if a.sql:
        print(a.sql, "\n")
    if a.error:
        print(f"error: {a.error}")
        return 1
    if a.result is not None:
        _print_table(a.result.columns, a.result.rows)
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    """Show what retrieval returns for a question (no LLM call) — for debugging."""
    from nlqa.dictionary import build_chunks, load_dictionary
    from nlqa.retriever import BM25Retriever

    settings = get_settings()
    r = BM25Retriever(build_chunks(load_dictionary(settings.dictionary_path)))
    context, hits = r.context_for(args.question, settings.retrieval_k)
    for h in hits:
        print(f"{h.score:6.2f}  {h.chunk.id}")
    print("\n" + context)
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    from nlqa.review import ReviewQueue

    q = ReviewQueue(get_settings().log_dir / "review_queue.jsonl")
    if args.action == "list":
        items = q.pending()
        if not items:
            print("review queue is empty")
        for i in items:
            print(f"[{i.id}] {i.confidence:.2f}  {i.question}")
            for r in i.reasons:
                print(f"         - {r}")
        return 0
    item = q.resolve(args.id, args.action, note=args.note or "", corrected_sql=args.sql or "")
    print(f"{item.id} -> {item.status}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nlqa", description="Plain-language questions over Synthea data")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("ask", help="ask a question")
    a.add_argument("question")
    a.set_defaults(func=cmd_ask)

    c = sub.add_parser("context", help="show retrieved dictionary context for a question")
    c.add_argument("question")
    c.set_defaults(func=cmd_context)

    r = sub.add_parser("review", help="work the human review queue")
    r.add_argument("action", choices=["list", "approved", "corrected", "rejected"])
    r.add_argument("id", nargs="?")
    r.add_argument("--note")
    r.add_argument("--sql", help="corrected SQL (with 'corrected')")
    r.set_defaults(func=cmd_review)

    args = p.parse_args(argv)
    if args.cmd == "review" and args.action != "list" and not args.id:
        p.error("review id required")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
