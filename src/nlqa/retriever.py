"""Retrieval over the data dictionary.

The corpus is small (a few hundred chunks), so a dependency-free BM25 is enough and
keeps results deterministic, which matters for regression testing. A light synonym
map bridges plain-language words ("visits", "ER", "sex") to schema vocabulary.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from nlqa.dictionary import Chunk

_TOKEN = re.compile(r"[a-z0-9]+")

STOPWORDS = {
    "the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "is", "are", "was",
    "were", "by", "with", "what", "which", "how", "many", "much", "per", "each", "do",
    "does", "did", "have", "has", "that", "this", "these", "those", "from", "at", "as",
    "be", "it", "their", "there", "show", "me", "list", "give", "find", "number",
}

# plain-language word -> extra schema terms appended to the query
SYNONYMS = {
    "visit": ["encounters", "encounter"],
    "visits": ["encounters", "encounter"],
    "er": ["emergency", "encounterclass"],
    "hospitalization": ["inpatient", "encounterclass"],
    "hospitalizations": ["inpatient", "encounterclass"],
    "admissions": ["inpatient", "encounterclass"],
    "sex": ["gender"],
    "men": ["gender"],
    "women": ["gender"],
    "male": ["gender"],
    "female": ["gender"],
    "diagnosed": ["conditions", "condition"],
    "diagnosis": ["conditions", "condition"],
    "diabetes": ["conditions", "44054006", "diabetic"],
    "diabetic": ["conditions", "44054006", "diabetes"],
    "hypertension": ["conditions", "59621000", "hypertensive"],
    "drug": ["medications"],
    "drugs": ["medications"],
    "prescription": ["medications"],
    "prescriptions": ["medications"],
    "prescribed": ["medications"],
    "vaccine": ["immunizations"],
    "vaccines": ["immunizations"],
    "vaccinated": ["immunizations"],
    "flu": ["immunizations", "influenza", "140"],
    "doctor": ["providers", "provider"],
    "doctors": ["providers", "provider"],
    "clinician": ["providers"],
    "hospital": ["organizations", "organization"],
    "facility": ["organizations", "organization"],
    "facilities": ["organizations"],
    "lab": ["observations", "laboratory"],
    "labs": ["observations", "laboratory"],
    "bmi": ["observations", "39156", "obese"],
    "obese": ["bmi", "observations", "39156"],
    "a1c": ["observations", "4548", "hemoglobin"],
    "blood": ["observations"],
    "pressure": ["observations", "systolic", "diastolic"],
    "cost": ["total_claim_cost", "totalcost", "spend"],
    "costs": ["total_claim_cost", "totalcost", "spend"],
    "spend": ["cost", "totalcost"],
    "alive": ["living", "deathdate"],
    "living": ["alive", "deathdate"],
    "deceased": ["deathdate"],
    "died": ["deathdate"],
    "age": ["birthdate", "age"],
    "old": ["birthdate", "age"],
    "older": ["birthdate", "age"],
    "stay": ["length", "inpatient"],
    "readmitted": ["readmission"],
    "readmissions": ["readmission"],
    "active": ["stop", "active"],
    "current": ["stop", "active", "latest"],
    "latest": ["recent", "latest"],
    "recent": ["latest", "recent"],
}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


_YEAR = re.compile(r"(19|20)\d\d")


def expand_query(tokens: list[str]) -> list[str]:
    out = list(tokens)
    for t in tokens:
        out.extend(SYNONYMS.get(t, []))
        if _YEAR.fullmatch(t):  # a year in the question means a date-range filter
            out.extend(["period", "calendar", "year", "range"])
    return out


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class BM25Retriever:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize(c.text) for c in chunks]
        self.doc_len = [len(d) for d in self.docs]
        self.avgdl = sum(self.doc_len) / max(len(self.docs), 1)
        self.tf = [Counter(d) for d in self.docs]
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def _score(self, query: list[str], i: int) -> float:
        tf, dl = self.tf[i], self.doc_len[i]
        s = 0.0
        for t in query:
            f = tf.get(t)
            if not f:
                continue
            s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return s

    def search(self, question: str, k: int = 8) -> list[Hit]:
        query = expand_query(tokenize(question))
        scored = [Hit(c, self._score(query, i)) for i, c in enumerate(self.chunks)]
        scored = [h for h in scored if h.score > 0]
        scored.sort(key=lambda h: (-h.score, h.chunk.id))
        return scored[:k]

    def context_for(self, question: str, k: int = 8) -> tuple[str, list[Hit]]:
        """Build the grounding context: top-k hits, plus the table summary for every
        table those hits touch (so the model always sees the full column list of a
        table it is likely to query), plus all join paths."""
        hits = self.search(question, k)
        tables = {h.chunk.table for h in hits if h.chunk.table}
        extra = [c for c in self.chunks if c.kind == "table" and c.table in tables]
        joins = [c for c in self.chunks if c.kind == "join"]
        seen: set[str] = set()
        lines: list[str] = []
        for c in [*extra, *(h.chunk for h in hits), *joins]:
            if c.id not in seen:
                seen.add(c.id)
                lines.append(f"- {c.text}")
        return "\n".join(lines), hits
