"""CLaRa-style context compression for Atlas Forge.

Provides:
  ClaraCompressor.compress()       — compress context before generation (4× ratio)
  ClaraCompressor.encode_memory()  — produce dense memory representations
                                     for CLaRa memory index ingestion
"""

from rag.compression.clara import ClaraCompressor, get_compressor

__all__ = ["ClaraCompressor", "get_compressor"]
