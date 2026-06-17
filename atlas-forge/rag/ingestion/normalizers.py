"""Text normalisation utilities applied before chunking."""

from __future__ import annotations

import re
import unicodedata


def normalize_whitespace(text: str) -> str:
    """Collapse multiple blank lines and strip trailing spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def remove_markdown_syntax(text: str) -> str:
    """Strip Markdown formatting while preserving content."""
    # Remove code blocks
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"`[^`]+`", "", text)
    # Remove headers
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    # Remove bold/italic
    text = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", text)
    text = re.sub(r"_{1,3}([^_]+)_{1,3}", r"\1", text)
    # Remove HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    # Remove links but keep text
    text = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", text)
    return text


def normalize_unicode(text: str) -> str:
    """Normalise to NFC and remove non-printable control characters."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch in "\n\t")
    return text


def deduplicate_whitespace_lines(text: str) -> str:
    """Remove duplicate adjacent lines (e.g. repeated headers in templates)."""
    lines = text.split("\n")
    seen: set[str] = set()
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped and stripped in seen and len(stripped) > 20:
            continue
        seen.add(stripped)
        result.append(line)
    return "\n".join(result)


def normalize_document_text(text: str, strip_markdown: bool = False) -> str:
    """Full normalisation pipeline."""
    text = normalize_unicode(text)
    if strip_markdown:
        text = remove_markdown_syntax(text)
    text = normalize_whitespace(text)
    text = deduplicate_whitespace_lines(text)
    return text
