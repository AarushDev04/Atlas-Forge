"""Dense and sparse embedding model wrappers.

All models are open-source and run locally via sentence-transformers.
No OpenAI or proprietary embedding API is used.

Recommended models (configure via EMBEDDING_MODEL in .env):

  jinaai/jina-embeddings-v4          — best general-purpose, multimodal, 2048-dim
  BAAI/bge-m3                         — dense + sparse, multilingual, 1024-dim
  BAAI/bge-large-en-v1.5             — solid English baseline, 1024-dim (default)
  BAAI/bge-base-en-v1.5              — lighter English model, 768-dim
  BAAI/bge-small-en-v1.5             — fast/cheap English model, 384-dim
  intfloat/e5-large-v2               — strong multilingual model, 1024-dim

All produce normalised embeddings compatible with Qdrant cosine similarity.
Set QDRANT_VECTOR_DIM to match the chosen model's output dimension.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import numpy as np
import structlog

from rag.schemas import Chunk

log = structlog.get_logger(__name__)

_MODEL_CACHE: dict[str, Any] = {}

# Default embedding model — override with EMBEDDING_MODEL env var
_DEFAULT_EMBEDDING_MODEL = "BAAI/bge-large-en-v1.5"


def _get_model(model_name: str):
    if model_name not in _MODEL_CACHE:
        from sentence_transformers import SentenceTransformer
        log.info("embedding.loading_model", model=model_name)
        _MODEL_CACHE[model_name] = SentenceTransformer(model_name, trust_remote_code=True)
    return _MODEL_CACHE[model_name]


class EmbeddingModel:
    """Dense embedding model with batch encoding support.

    Model is resolved from the EMBEDDING_MODEL environment variable so it
    can be changed without code modifications.

    Args:
        model_name: HuggingFace model identifier.  Defaults to EMBEDDING_MODEL
                    env var or BAAI/bge-large-en-v1.5 if not set.
        batch_size: Encoding batch size (tune for GPU memory).
        normalize: L2-normalise embeddings for cosine similarity.
    """

    # Short aliases → full HuggingFace IDs
    SUPPORTED = {
        # Current recommendation
        "jina-v4":   "jinaai/jina-embeddings-v4",
        "jina":      "jinaai/jina-embeddings-v4",
        # BGE family
        "bge-m3":    "BAAI/bge-m3",
        "m3":        "BAAI/bge-m3",
        "large":     "BAAI/bge-large-en-v1.5",
        "base":      "BAAI/bge-base-en-v1.5",
        "small":     "BAAI/bge-small-en-v1.5",
        # E5
        "e5":        "intfloat/e5-large-v2",
    }

    def __init__(
        self,
        model_name: str | None = None,
        batch_size: int = 32,
        normalize: bool = True,
    ):
        raw = model_name or os.getenv("EMBEDDING_MODEL", _DEFAULT_EMBEDDING_MODEL)
        # Resolve short alias if used
        self.model_name = self.SUPPORTED.get(raw, raw)
        self.batch_size = batch_size
        self.normalize = normalize

    @property
    def _model(self):
        return _get_model(self.model_name)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Synchronously embed a list of texts."""
        embeddings = self._model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=self.normalize,
            show_progress_bar=len(texts) > 100,
        )
        return embeddings.tolist()

    async def embed_texts_async(self, texts: list[str]) -> list[list[float]]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.embed_texts, texts)

    async def embed_chunks(self, chunks: list[Chunk]) -> list[Chunk]:
        """Embed a list of chunks in place (adds dense embeddings)."""
        texts = [c.content for c in chunks]
        embeddings = await self.embed_texts_async(texts)
        for chunk, emb in zip(chunks, embeddings):
            chunk.embedding = emb
        return chunks

    async def embed_query(self, query: str) -> list[float]:
        """Embed a single query string.

        Applies the appropriate instruction prefix for models that require it
        (BGE, E5).  Jina and BGE-M3 handle this internally.
        """
        model_lower = self.model_name.lower()
        if "bge" in model_lower and "m3" not in model_lower:
            query = f"Represent this sentence for searching relevant passages: {query}"
        elif "e5" in model_lower:
            query = f"query: {query}"
        result = await self.embed_texts_async([query])
        return result[0]

    @property
    def dimension(self) -> int:
        return self._model.get_sentence_embedding_dimension()


class SparseEmbeddingModel:
    """SPLADE sparse embedding model for Qdrant's sparse vector index.

    Produces token_id → weight dictionaries for hybrid search.
    Falls back to simple TF-IDF-style sparse vectors if SPLADE unavailable.

    Sparse model is also configurable via SPARSE_EMBEDDING_MODEL env var.
    Default: naver/splade-v3 (or BAAI/bge-m3 which supports both dense+sparse).
    """

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or os.getenv("SPARSE_EMBEDDING_MODEL", "naver/splade-v3")
        self._tokenizer = None
        self._model = None

    def _ensure_loaded(self):
        if self._model is None:
            try:
                from transformers import AutoTokenizer, AutoModelForMaskedLM
                import torch
                self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                self._model = AutoModelForMaskedLM.from_pretrained(self.model_name)
                self._model.eval()
            except Exception as exc:
                log.warning("sparse.splade_unavailable", error=str(exc))
                self._model = "fallback"

    def encode(self, text: str) -> dict[int, float]:
        """Return {token_id: weight} sparse vector."""
        self._ensure_loaded()

        if self._model == "fallback":
            return self._fallback_sparse(text)

        try:
            import torch
            tokens = self._tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
            with torch.no_grad():
                output = self._model(**tokens)
            logits = output.logits[0]
            relu_log = torch.log(1 + torch.relu(logits))
            sparse = torch.max(relu_log, dim=0).values
            indices = sparse.nonzero(as_tuple=False).squeeze(1).tolist()
            values = sparse[indices].tolist()
            return {int(i): float(v) for i, v in zip(indices, values) if v > 0.01}
        except Exception:
            return self._fallback_sparse(text)

    def _fallback_sparse(self, text: str) -> dict[int, float]:
        """Simple token-frequency sparse vector as SPLADE fallback."""
        from collections import Counter
        import hashlib
        tokens = text.lower().split()
        counts = Counter(tokens)
        total = sum(counts.values())
        return {
            int(hashlib.md5(tok.encode()).hexdigest()[:8], 16) % 30000: cnt / total
            for tok, cnt in counts.most_common(50)
        }
