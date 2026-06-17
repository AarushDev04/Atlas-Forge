"""Four chunking strategies for comparative ablation studies.

All chunkers accept a Document and return a list of Chunk objects
(without embeddings — those are added by the embedding layer).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Iterator
from uuid import uuid4

from rag.schemas import Chunk, Document


class BaseChunker(ABC):
    @abstractmethod
    def chunk(self, doc: Document) -> list[Chunk]:
        ...

    def _make_chunk(
        self,
        doc: Document,
        content: str,
        index: int,
        strategy: str,
    ) -> Chunk:
        # Build base metadata from all Document fields
        meta: dict = {
            "source": doc.source,
            "department": doc.department,
            "title": doc.title,
            "version": doc.version,
            "trust_score": doc.trust_score,
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
            "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
            "tags": doc.tags or [],
            "author": doc.author,
            "url": doc.url,
            # chunk_index is also on the Chunk model but duplicated here so it
            # survives round-trips through Qdrant payload without special-casing.
            "chunk_index": index,
            "chunk_strategy": strategy,
        }

        # Merge any document-level free-form metadata (ticket_id, customer,
        # service, incident severity, etc.) so they are filterable/citable.
        # Document metadata keys take lower priority than the explicit fields
        # above — we do not let them overwrite them.
        for k, v in (doc.metadata or {}).items():
            if k not in meta:
                meta[k] = v

        return Chunk(
            id=str(uuid4()),
            doc_id=doc.id,
            content=content.strip(),
            chunk_index=index,
            chunk_strategy=strategy,
            metadata=meta,
        )


# ─── 1. Fixed-Size Chunking ───────────────────────────────────────────────────

class FixedChunker(BaseChunker):
    """Splits text every N characters with M characters of overlap.

    Simple baseline — poor at preserving semantic boundaries.
    """

    def __init__(self, chunk_size: int = 512, overlap: int = 64):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk(self, doc: Document) -> list[Chunk]:
        text = doc.content
        chunks = []
        start = 0
        idx = 0
        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            content = text[start:end]
            if content.strip():
                chunks.append(self._make_chunk(doc, content, idx, "fixed"))
                idx += 1
            start += self.chunk_size - self.overlap
        return chunks


# ─── 2. Recursive Character Chunking ─────────────────────────────────────────

class RecursiveChunker(BaseChunker):
    """Splits on progressively smaller separators.

    Prefers paragraph → sentence → word boundaries over hard character counts.
    This is the default production chunker.
    """

    SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", " ", ""]

    def __init__(self, chunk_size: int = 512, overlap: int = 64):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def _split(self, text: str, separators: list[str]) -> list[str]:
        if not separators:
            return [text[i : i + self.chunk_size] for i in range(0, len(text), self.chunk_size)]

        sep = separators[0]
        if sep not in text:
            return self._split(text, separators[1:])

        parts = text.split(sep)
        result = []
        current = ""
        for part in parts:
            candidate = (current + sep + part) if current else part
            if len(candidate) <= self.chunk_size:
                current = candidate
            else:
                if current:
                    result.append(current)
                if len(part) > self.chunk_size:
                    result.extend(self._split(part, separators[1:]))
                    current = ""
                else:
                    current = part
        if current:
            result.append(current)
        return result

    def chunk(self, doc: Document) -> list[Chunk]:
        parts = self._split(doc.content, self.SEPARATORS)
        chunks = []
        for i, part in enumerate(parts):
            if part.strip():
                chunks.append(self._make_chunk(doc, part, i, "recursive"))
        return chunks


# ─── 3. Semantic Chunking ─────────────────────────────────────────────────────

class SemanticChunker(BaseChunker):
    """Groups sentences by embedding similarity.

    Splits when cosine distance between consecutive sentence embeddings
    exceeds a configurable threshold.  Requires an embedding model.
    """

    def __init__(self, threshold: float = 0.3, min_sentences: int = 3):
        self.threshold = threshold
        self.min_sentences = min_sentences

    def _sentences(self, text: str) -> list[str]:
        return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    def chunk(self, doc: Document) -> list[Chunk]:
        try:
            from sentence_transformers import SentenceTransformer
            import numpy as np

            model = SentenceTransformer("BAAI/bge-small-en-v1.5")
            sentences = self._sentences(doc.content)
            if len(sentences) <= self.min_sentences:
                return [self._make_chunk(doc, doc.content, 0, "semantic")]

            embeddings = model.encode(sentences, normalize_embeddings=True)
            breaks = [0]
            for i in range(1, len(sentences)):
                sim = float(np.dot(embeddings[i - 1], embeddings[i]))
                if (1 - sim) > self.threshold:
                    breaks.append(i)
            breaks.append(len(sentences))

            chunks = []
            for j in range(len(breaks) - 1):
                text = " ".join(sentences[breaks[j] : breaks[j + 1]])
                if text.strip():
                    chunks.append(self._make_chunk(doc, text, j, "semantic"))
            return chunks

        except ImportError:
            # Fallback to recursive if sentence-transformers not available
            return RecursiveChunker().chunk(doc)


# ─── 4. Agentic Chunking ──────────────────────────────────────────────────────

class AgenticChunker(BaseChunker):
    """Uses an LLM to determine semantically coherent chunk boundaries.

    Most expensive but produces the highest-quality chunks for complex
    multi-topic documents.  LLM is resolved via get_llm() so no model
    names are hardcoded.  System prompt is loaded from
    prompts/agentic_chunker.md and hot-reloads on file change.
    """

    def chunk(self, doc: Document) -> list[Chunk]:
        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import JsonOutputParser
            from core.llm_factory import get_llm
            from core.prompt_loader import load_prompt
            import asyncio

            prompt = ChatPromptTemplate.from_messages([
                ("system", load_prompt("agentic_chunker")),
                ("human", "{content}"),
            ])

            llm = get_llm(temperature=0, fast=True)
            chain = prompt | llm | JsonOutputParser()

            async def _run():
                result = await chain.ainvoke({"content": doc.content[:4000]})
                return result.get("chunks", [doc.content])

            raw_chunks = asyncio.run(_run())
            return [
                self._make_chunk(doc, text, i, "agentic")
                for i, text in enumerate(raw_chunks)
                if text.strip()
            ]

        except Exception:
            return RecursiveChunker().chunk(doc)


# ─── Factory ──────────────────────────────────────────────────────────────────

def get_chunker(strategy: str = "recursive", **kwargs) -> BaseChunker:
    mapping = {
        "fixed": FixedChunker,
        "recursive": RecursiveChunker,
        "semantic": SemanticChunker,
        "agentic": AgenticChunker,
    }
    cls = mapping.get(strategy, RecursiveChunker)
    return cls(**kwargs)
