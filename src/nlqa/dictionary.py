"""Load the data dictionary and split it into retrievable chunks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Chunk:
    id: str          # e.g. "table:ENCOUNTERS", "column:ENCOUNTERS.START", "definition:age"
    kind: str        # table | column | definition | join
    table: str | None
    text: str        # what the retriever indexes and the model sees


def load_dictionary(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def build_chunks(dictionary: dict) -> list[Chunk]:
    chunks: list[Chunk] = []
    for table in dictionary["tables"]:
        name = table["name"]
        col_names = ", ".join(c["name"] for c in table["columns"])
        chunks.append(
            Chunk(
                id=f"table:{name}",
                kind="table",
                table=name,
                text=(
                    f"Table {name}: {table['description']} Grain: {table.get('grain', 'n/a')}. "
                    f"Columns: {col_names}."
                ),
            )
        )
        for col in table["columns"]:
            chunks.append(
                Chunk(
                    id=f"column:{name}.{col['name']}",
                    kind="column",
                    table=name,
                    text=f"{name}.{col['name']} ({col['type']}): {col['description']}",
                )
            )
    for i, join in enumerate(dictionary.get("joins", [])):
        chunks.append(Chunk(id=f"join:{i}", kind="join", table=None, text=f"Join path: {join}"))
    for d in dictionary.get("definitions", []):
        chunks.append(
            Chunk(
                id=f"definition:{d['term']}",
                kind="definition",
                table=None,
                text=f"Definition of '{d['term']}': {d['definition']}",
            )
        )
    return chunks


def table_names(dictionary: dict) -> list[str]:
    return [t["name"] for t in dictionary["tables"]]
