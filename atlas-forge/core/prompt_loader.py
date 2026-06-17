"""File-based prompt loader with transparent hot-reload.

System prompts live in the ``prompts/`` directory as plain Markdown files.
Changing a file on disk is immediately reflected on the next agent call —
no restart required.

Directory resolution order:
  1. PROMPTS_DIR environment variable (absolute path)
  2. <project-root>/prompts/   (default, resolved relative to this file)

Usage::

    from core.prompt_loader import load_prompt, load_few_shot_messages

    system_msg = load_prompt("synthesizer")
    # loads  prompts/synthesizer.md

    # Prompts can contain {placeholders} expanded by the caller:
    system_msg = load_prompt("clara_compress").format(target_words=256)

    # Load few-shot examples as (role, content) message pairs:
    few_shot = load_few_shot_messages()
    # Returns e.g. [("human", "Question: ..."), ("ai", "{...}"), ...]
    # Returns [] if few_shot.md is missing or contains no valid examples.
"""

from __future__ import annotations

import os
from pathlib import Path

import structlog

log = structlog.get_logger(__name__)

# Resolve prompts directory: env override → <repo-root>/prompts/
_DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
_PROMPTS_DIR = Path(os.getenv("PROMPTS_DIR", str(_DEFAULT_PROMPTS_DIR)))

# In-memory cache:  name → (mtime_float, content_str)
_cache: dict[str, tuple[float, str]] = {}


def load_prompt(name: str) -> str:
    """Load and return a prompt from ``prompts/<name>.md``.

    Re-reads the file whenever its modification time changes so that
    prompt edits take effect immediately without restarting the server.

    Args:
        name: Prompt file name without extension (e.g. ``"synthesizer"``).

    Returns:
        The full prompt text as a stripped string.

    Raises:
        FileNotFoundError: If the prompt file does not exist.
    """
    path = _PROMPTS_DIR / f"{name}.md"

    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        raise FileNotFoundError(
            f"Prompt file not found: {path}\n"
            f"Expected directory: {_PROMPTS_DIR}\n"
            f"Override with: PROMPTS_DIR=/your/path"
        )

    cached = _cache.get(name)
    if cached is not None and cached[0] == mtime:
        return cached[1]

    content = path.read_text(encoding="utf-8").strip()
    _cache[name] = (mtime, content)
    log.debug("prompt_loader.loaded", name=name, path=str(path))
    return content


def load_few_shot_messages(name: str = "few_shot") -> list[tuple[str, str]]:
    """Parse a few-shot prompt file into ``(role, content)`` message pairs.

    The file must use the format documented in ``prompts/few_shot.md``:
    examples are delimited by ``--- EXAMPLE ---``, each containing a
    ``### User`` block and a ``### Assistant`` block.

    Returns an empty list (never raises) when the file is absent, empty,
    or contains no parseable examples, so callers can always safely unpack
    the result into a ``ChatPromptTemplate`` message list.

    Args:
        name: Prompt file name without extension (default ``"few_shot"``).

    Returns:
        Alternating ``("human", user_text)`` / ``("ai", assistant_text)``
        tuples ready to pass to ``ChatPromptTemplate.from_messages``.
    """
    try:
        raw = load_prompt(name)
    except FileNotFoundError:
        log.warning("prompt_loader.few_shot_missing", name=name)
        return []

    messages: list[tuple[str, str]] = []

    for block in raw.split("--- EXAMPLE ---"):
        block = block.strip()
        if not block or "### User" not in block or "### Assistant" not in block:
            continue

        after_user = block.split("### User", 1)[1]
        user_part, assistant_part = after_user.split("### Assistant", 1)
        user_text = user_part.strip()
        assistant_text = assistant_part.strip()

        if user_text and assistant_text:
            messages.append(("human", user_text))
            messages.append(("ai", assistant_text))

    log.debug("prompt_loader.few_shot_loaded", name=name, examples=len(messages) // 2)
    return messages


def prompts_dir() -> Path:
    """Return the resolved prompts directory path."""
    return _PROMPTS_DIR
