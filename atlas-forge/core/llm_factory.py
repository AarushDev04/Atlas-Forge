"""LLM factory — open-source models only, zero commercial API dependencies.

Provider auto-detection priority (first configured key wins):
  1. OLLAMA_BASE_URL is set              → Ollama         (fully local, recommended)
  2. OPENAI_BASE_URL is set              → vLLM / TGI /   (self-hosted OpenAI-compat)
                                           LM Studio
  3. HF_INFERENCE_ENDPOINT is set        → HuggingFace    (dedicated TGI endpoint)

NO commercial providers (OpenAI, Anthropic, Groq, AWS Bedrock) are used,
imported, or checked.  Every hardcoded model name in this file is an
open-source checkpoint available on HuggingFace Hub or as an Ollama tag.

Model names are read from environment variables so swapping models never
requires a code change:
  LLM_MODEL       — primary model (synthesis, long-form reasoning)
  LLM_FAST_MODEL  — lightweight model for routing, extraction, bridging
                    (falls back to LLM_MODEL when not set)

Quick-start .env examples:

  # ── Option 1: Ollama (fully local, recommended) ────────────────────────────
  OLLAMA_BASE_URL=http://localhost:11434
  LLM_MODEL=qwen2.5:14b
  LLM_FAST_MODEL=qwen2.5:7b

  # ── Option 2: Self-hosted vLLM / TGI / LM Studio ──────────────────────────
  OPENAI_BASE_URL=http://your-vllm-host:8000/v1
  LLM_MODEL=Qwen/Qwen2.5-14B-Instruct
  LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct

  # ── Option 3: HuggingFace TGI dedicated endpoint ───────────────────────────
  HF_INFERENCE_ENDPOINT=https://your-endpoint.endpoints.huggingface.cloud
  HF_TOKEN=hf_...
  LLM_MODEL=Qwen/Qwen2.5-14B-Instruct
  LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct
"""

from __future__ import annotations

import os
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# Open-source fallback model names when LLM_MODEL / LLM_FAST_MODEL are not set.
# These are used as last-resort defaults — always set them explicitly in .env.
_DEFAULT_PRIMARY = "Qwen/Qwen2.5-14B-Instruct"   # vLLM / TGI / HF format
_DEFAULT_FAST = "Qwen/Qwen2.5-7B-Instruct"

_DEFAULT_PRIMARY_OLLAMA = "qwen2.5:14b"           # Ollama tag format
_DEFAULT_FAST_OLLAMA = "qwen2.5:7b"


def _model_name(fast: bool = False) -> str:
    """Return the configured model name for the requested tier."""
    if fast:
        return os.getenv("LLM_FAST_MODEL") or os.getenv("LLM_MODEL", "")
    return os.getenv("LLM_MODEL", "")


def get_llm(temperature: float = 0.0, fast: bool = False) -> Any:
    """Return a LangChain chat model backed by an open-source model.

    Args:
        temperature: Sampling temperature (0.0 = deterministic).
        fast: When True, uses LLM_FAST_MODEL for lower-latency steps
              like routing and entity extraction.

    Returns:
        A LangChain BaseChatModel instance.

    Raises:
        RuntimeError: When no open-source provider is configured in the
                      environment.
    """
    model = _model_name(fast=fast)

    # ── 1. Ollama — fully local, no network required ──────────────────────────
    # Ollama runs open-source models (Llama, Qwen, Mistral, Phi, Gemma, …)
    # locally via a REST API.  Install: https://ollama.com
    ollama_url = os.getenv("OLLAMA_BASE_URL")
    if ollama_url:
        resolved = model or (_DEFAULT_FAST_OLLAMA if fast else _DEFAULT_PRIMARY_OLLAMA)
        log.debug("llm_factory.ollama", model=resolved, fast=fast)
        try:
            from langchain_ollama import ChatOllama  # type: ignore
            return ChatOllama(
                model=resolved,
                base_url=ollama_url,
                temperature=temperature,
            )
        except ImportError:
            pass
        # Fallback to langchain_community when langchain_ollama is not installed.
        try:
            from langchain_community.chat_models import ChatOllama as _CommOllama  # type: ignore
            log.debug("llm_factory.ollama_community", model=resolved)
            return _CommOllama(
                model=resolved,
                base_url=ollama_url,
                temperature=temperature,
            )
        except ImportError:
            log.warning(
                "llm_factory.ollama_import_failed",
                hint="pip install langchain-ollama",
            )

    # ── 2. Self-hosted vLLM / TGI / LM Studio (OpenAI-compatible API) ─────────
    # Any server that speaks the OpenAI chat completions protocol works here.
    # vLLM: https://github.com/vllm-project/vllm
    # TGI:  https://github.com/huggingface/text-generation-inference
    # LM Studio: https://lmstudio.ai
    vllm_url = os.getenv("OPENAI_BASE_URL")
    if vllm_url:
        resolved = model or (_DEFAULT_FAST if fast else _DEFAULT_PRIMARY)
        # vLLM and TGI accept any non-empty string as the API key.
        api_key = os.getenv("OPENAI_API_KEY", "not-needed")
        log.debug("llm_factory.vllm_compat", model=resolved, base_url=vllm_url, fast=fast)
        try:
            from langchain_openai import ChatOpenAI  # type: ignore
            return ChatOpenAI(
                model=resolved,
                base_url=vllm_url,
                api_key=api_key,
                temperature=temperature,
            )
        except ImportError:
            log.warning(
                "llm_factory.vllm_import_failed",
                hint="pip install langchain-openai",
            )

    # ── 3. HuggingFace TGI dedicated endpoint ─────────────────────────────────
    # For teams that self-host models on HuggingFace Inference Endpoints
    # (TGI under the hood) or any other HF-compatible inference server.
    hf_endpoint = os.getenv("HF_INFERENCE_ENDPOINT")
    if hf_endpoint:
        resolved = model or (_DEFAULT_FAST if fast else _DEFAULT_PRIMARY)
        hf_token = os.getenv("HF_TOKEN", "")
        log.debug("llm_factory.hf_tgi", model=resolved, fast=fast)
        try:
            from langchain_huggingface import HuggingFaceEndpoint, ChatHuggingFace  # type: ignore
            endpoint = HuggingFaceEndpoint(
                endpoint_url=hf_endpoint,
                huggingfacehub_api_token=hf_token,
                task="text-generation",
                max_new_tokens=2048,
                temperature=max(temperature, 0.01),  # HF endpoint requires > 0
            )
            return ChatHuggingFace(llm=endpoint)
        except ImportError:
            log.warning(
                "llm_factory.hf_import_failed",
                hint="pip install langchain-huggingface",
            )

    raise RuntimeError(
        "No open-source LLM provider configured. Add ONE of the following "
        "to your .env file:\n\n"
        "  Option 1 — Ollama (fully local, recommended):\n"
        "    OLLAMA_BASE_URL=http://localhost:11434\n"
        "    LLM_MODEL=qwen2.5:14b\n"
        "    LLM_FAST_MODEL=qwen2.5:7b\n\n"
        "  Option 2 — Self-hosted vLLM / TGI / LM Studio:\n"
        "    OPENAI_BASE_URL=http://your-vllm-host:8000/v1\n"
        "    LLM_MODEL=Qwen/Qwen2.5-14B-Instruct\n"
        "    LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct\n\n"
        "  Option 3 — HuggingFace TGI dedicated endpoint:\n"
        "    HF_INFERENCE_ENDPOINT=https://your-endpoint.endpoints.huggingface.cloud\n"
        "    HF_TOKEN=hf_...\n"
        "    LLM_MODEL=Qwen/Qwen2.5-14B-Instruct\n"
        "    LLM_FAST_MODEL=Qwen/Qwen2.5-7B-Instruct\n"
    )
