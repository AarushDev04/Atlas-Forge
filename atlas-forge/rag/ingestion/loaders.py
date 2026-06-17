"""Document loaders for the Atlas Forge corpus.

Handles the real dataset layout:
  datasets/docs/wiki/*.md          → source="wiki",        department="engineering"
  datasets/docs/policies/*.md      → source="policy",      department="legal"
  datasets/docs/runbooks/*.md      → source="runbook",     department="engineering"
  datasets/docs/product/*.md       → source="product_doc", department="engineering"
  datasets/docs/architecture/*.md  → source="wiki",        department="engineering"
  datasets/incidents/inc-*.md      → source="incident",    department="engineering"
  datasets/tickets/sup-*.json      → source="ticket",      department="support"

Also supports the synthetic generator's flat corpus.json output as a fallback.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Iterator

import structlog

from rag.schemas import Document

log = structlog.get_logger(__name__)

# Relative sub-path (using forward slashes) → (source_type, department)
_DIR_MAP: dict[str, tuple[str, str]] = {
    "docs/wiki":          ("wiki",        "engineering"),
    "docs/policies":      ("policy",      "legal"),
    "docs/runbooks":      ("runbook",     "engineering"),
    "docs/product":       ("product_doc", "engineering"),
    "docs/architecture":  ("wiki",        "engineering"),
    "incidents":          ("incident",    "engineering"),
    "tickets":            ("ticket",      "support"),
}


def _rel(path: Path, base: Path) -> str:
    """Return the path relative to base using forward slashes."""
    return path.relative_to(base).as_posix()


def _mtime(path: Path) -> datetime:
    return datetime.utcfromtimestamp(path.stat().st_mtime)


def _title_from_stem(stem: str) -> str:
    return stem.replace("_", " ").replace("-", " ").title()


# ── Markdown loader ────────────────────────────────────────────────────────────

def load_markdown_file(
    path: Path,
    source: str = "wiki",
    department: str = "engineering",
) -> Document:
    """Load a single Markdown file as a Document."""
    content = path.read_text(encoding="utf-8")
    return Document(
        source=source,
        department=department,
        title=_title_from_stem(path.stem),
        content=content,
        created_at=_mtime(path),
        url=path.as_posix(),
    )


# ── Per-file JSON ticket loader ────────────────────────────────────────────────

def _ticket_to_content(data: dict) -> str:
    """Serialize a single-ticket JSON dict to a readable text block."""
    lines = []
    field_labels = {
        "ticket_id": "Ticket ID",
        "customer": "Customer",
        "service": "Service",
        "issue": "Issue",
        "priority": "Priority",
        "status": "Status",
        "assigned_team": "Assigned Team",
        "resolution_hint": "Resolution Hint",
    }
    for key, label in field_labels.items():
        if key in data:
            lines.append(f"{label}: {data[key]}")
    # Append any extra fields not in the known set
    for key, value in data.items():
        if key not in field_labels:
            lines.append(f"{key}: {value}")
    return "\n".join(lines)


def load_ticket_file(path: Path) -> Document | None:
    """Load a single ticket JSON file (one dict, not an array)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("loaders.ticket_load_failed", path=str(path), error=str(exc))
        return None

    if not isinstance(data, dict):
        return None

    ticket_id = data.get("ticket_id", path.stem)
    customer = data.get("customer", "")
    service = data.get("service", "")
    title = f"Support Ticket {ticket_id}"
    if customer:
        title += f" — {customer}"
    if service:
        title += f" / {service}"

    return Document(
        source="ticket",
        department="support",
        title=title,
        content=_ticket_to_content(data),
        created_at=_mtime(path),
        url=path.as_posix(),
        metadata={"ticket_id": ticket_id, "customer": customer, "service": service},
    )


# ── JSON corpus array loader (synthetic generator output) ─────────────────────

def load_json_corpus(path: Path) -> Iterator[Document]:
    """Load documents from a JSON array file (output of generate_corpus.py)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for raw in data:
        try:
            # Normalise department to lowercase to match DepartmentType Literal
            if "department" in raw:
                raw["department"] = raw["department"].lower()
            yield Document(**raw)
        except Exception as exc:
            log.warning("loaders.doc_parse_failed", error=str(exc))


# ── Main entry point ───────────────────────────────────────────────────────────

def load_all_sources(datasets_dir: Path) -> Iterator[Document]:
    """Walk the real Atlas Forge dataset tree and yield every text document.

    Handles the nested docs/ Markdown tree, per-file incident Markdown files,
    per-file JSON tickets, and falls back to the synthetic corpus.json arrays
    if the real data is not present.
    """
    datasets_dir = Path(datasets_dir)
    found_any = False

    for rel_prefix, (source_type, department) in _DIR_MAP.items():
        folder = datasets_dir / Path(rel_prefix)
        if not folder.exists():
            continue

        if source_type == "ticket":
            # Per-file JSON tickets
            for json_path in sorted(folder.glob("*.json")):
                # Skip index files like tickets.json (array) — only load single-ticket files
                try:
                    with open(json_path, encoding="utf-8") as f:
                        peek = json.load(f)
                    if isinstance(peek, list):
                        continue   # skip array index files
                except Exception:
                    continue
                doc = load_ticket_file(json_path)
                if doc:
                    found_any = True
                    yield doc

        else:
            # Markdown files
            for md_path in sorted(folder.glob("*.md")):
                found_any = True
                yield load_markdown_file(md_path, source=source_type, department=department)

    if not found_any:
        # Fallback: synthetic generator output
        for source in ["wiki", "incident", "ticket", "runbook", "policy", "product_doc"]:
            corpus_path = datasets_dir / source / "corpus.json"
            if corpus_path.exists():
                found_any = True
                yield from load_json_corpus(corpus_path)

        flat = datasets_dir / "all_documents.json"
        if flat.exists() and not found_any:
            yield from load_json_corpus(flat)
