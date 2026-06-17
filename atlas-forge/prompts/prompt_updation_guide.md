# Prompt Updation Guide

> This file documents every system prompt in the `prompts/` directory — what it controls, which file loads it, what you can safely change, and what you must never break. Read this before editing any `.md` file in this folder.

---

## How the Prompt System Works

All system prompts are plain `.md` files in this directory. No prompt text is hardcoded in Python. Every agent node calls:

```python
from core.prompt_loader import load_prompt

system_msg = load_prompt("synthesizer")   # loads prompts/synthesizer.md
```

**Hot-reload**: The loader checks the file's modification timestamp on every call. If the file changed on disk since the last read, it re-reads it immediately. **No server restart is required** to pick up prompt edits.

**Custom directory**: Set the `PROMPTS_DIR` environment variable to an absolute path to use a different folder (useful for per-environment or per-tenant prompt variants).

**Placeholders**: Some prompts use `{variable}` placeholders that the calling code fills in via `.format(...)`. These are documented per-file below. Do not remove placeholders — it will cause a `KeyError` at runtime.

---

## Prompt Files — Complete Reference

### 1. `synthesizer.md`

**Loaded by**: `agents/nodes/synthesizer.py`  
**Called at**: Every query (after retrieval and compression)  
**LLM**: `gpt-4o`, temperature 0.1  
**Impact**: Highest. This is the assistant's public-facing voice and the shape of every answer.

**What it controls**:
- The assistant's name/persona (`"You are AtlasForge, an enterprise knowledge retrieval assistant..."`)
- The JSON output schema the frontend depends on
- Citation rules (cite every claim, use the most specific chunk)
- Confidence scoring rules (1.0 = fully answered, < 0.5 = weak evidence)
- Tone and language register
- What to say when context is empty or insufficient
- Whether to reveal internal system details (currently forbidden)

**Safe to change**:
- Persona name and description (line 1)
- Domain framing (change "corporate knowledge management" to your domain)
- Tone instructions (formal, conversational, concise, etc.)
- Output language (add "Respond in French" etc.)
- Follow-up question rules (number of suggestions, when to include them)
- The "no information available" fallback message

**Do NOT change without also updating `agents/nodes/synthesizer.py`**:
- The JSON key names: `answer`, `citations`, `confidence`, `follow_up_questions`
- The citation object keys: `doc_id`, `chunk_id`, `title`, `excerpt`, `source`, `department`
- The confidence range (must stay 0.0–1.0; the guardrails schema validator checks this)

**Example — changing domain from enterprise IT to legal research**:
```
Before: "You are AtlasForge, an enterprise knowledge retrieval assistant for internal corporate knowledge management."
After:  "You are LexForge, a legal research assistant for law firm internal knowledge management."
```

---

### 2. `supervisor_router.md`

**Loaded by**: `agents/supervisor.py`  
**Called at**: Every cache-miss query (classification step)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: High. Controls which retrieval path every query takes.

**What it controls**:
- The 7 query type definitions and their classification criteria
- The system context/domain description

**Safe to change**:
- Category descriptions (the text explaining each type)
- Domain framing in the introduction

**Do NOT change without also updating `agents/supervisor.py` and `agents/state.py`**:
- The 7 category names themselves: `simple`, `multi_hop`, `graph_heavy`, `policy_sensitive`, `tool_required`, `latency_sensitive`, `global_analytic`
- These must match `_VALID_TYPES` in `agents/supervisor.py` and the routing dict in `agents/state.py :: route_by_query_type()`

**If you want to add or remove a query type**:
1. Edit this file to add/remove the category definition
2. Add/remove the name from `_VALID_TYPES` in `agents/supervisor.py`
3. Add/remove the routing entry in `route_by_query_type()` in `agents/state.py`
4. If removing `graph_heavy`, you can also remove the `graph_agent` node from `agents/graph.py`

---

### 3. `critic.md`

**Loaded by**: `agents/critic.py`  
**Called at**: After every synthesis (before guardrails)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Medium. Controls how strict the answer quality bar is and how often retrieval is retried.

**What it controls**:
- The grounding threshold (when `passed=false`)
- Retry trigger conditions (`retry_needed=true`)
- Confidence penalty range (`confidence_adjustment: -0.3 to 0.0`)
- How strict "minor rephrasing" tolerance is

**Safe to change**:
- Domain framing in line 1
- Strictness of evaluation criteria
- The penalty range (e.g. widen to `-0.5 to 0.0` for stricter penalisation)

**Do NOT change without also updating `agents/critic.py`**:
- JSON key names: `passed`, `issues`, `retry_needed`, `confidence_adjustment`, `reasoning`
- The numeric range of `confidence_adjustment` (code clamps it to `>= -0.3` implicitly via state)

**Use case tuning**:
- Medical/legal domain → make criteria stricter: `passed=false if the answer introduces ANY inference not explicitly stated in context`
- Creative advisory domain → loosen: remove the `contradicts context` criterion

---

### 4. `planner.md`

**Loaded by**: `agents/planner.py`  
**Called at**: Queries classified as `multi_hop` or `policy_sensitive`  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Medium. Determines the quality of sub-question decomposition for complex queries.

**What it controls**:
- How many sub-questions are generated (currently 2–5)
- What makes a sub-question valid (self-contained, non-overlapping, concrete)
- Domain framing

**Safe to change**:
- Sub-question count range (e.g. change to "2–3" for tighter decomposition)
- Domain context description
- Guidance on what counts as a "focused" vs "abstract" sub-question

**Do NOT change without also updating `agents/planner.py`**:
- JSON key name: `sub_questions`

---

### 5. `graph_agent_entity.md`

**Loaded by**: `agents/nodes/graph_agent.py`  
**Called at**: Queries classified as `graph_heavy` (entity extraction step)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Medium. Determines which entities get looked up in Neo4j.

**What it controls**:
- The allowed entity types for graph lookup
- How aggressively entities are extracted
- Domain context for entity recognition

**Safe to change**:
- Entity type list: current types are `Person|Team|System|API|Customer|Incident|Service|Policy|Product`
- Add types that exist as labels in your Neo4j graph (e.g. `Contract`, `Regulation`, `Asset`)
- Domain framing

**Do NOT change without also updating `agents/nodes/graph_agent.py`**:
- JSON key names: `entities`, `name`, `type`

**Important**: Entity types listed here must correspond to actual node labels in your Neo4j database. Adding a type here that has no nodes in Neo4j will produce empty graph results, not an error.

---

### 6. `hoprag_bridge.md`

**Loaded by**: `rag/retrieval/hoprag.py`  
**Called at**: Inside `hoprag_search()`, between hop 1 and hop 2 (only for `multi_hop` queries)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Low–Medium. Shapes the quality of the second retrieval hop.

**What it controls**:
- How the bridge question is generated (what gap to target)
- Constraints on the follow-up question format (single question, no explanation)

**Safe to change**:
- Domain framing
- Instructions on what makes a good bridge question for your domain

**Do NOT change**:
- The output format must remain a **single plain-text question** with no extra formatting — `hoprag.py` uses the raw LLM output as the second-hop search query

---

### 7. `sgrag_decompose.md`

**Loaded by**: `rag/retrieval/sgrag.py`  
**Called at**: Inside `sgrag_search()` (only for `global_analytic` queries)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Low–Medium. Controls sub-question quality for global analytic queries.

**What it controls**:
- Max sub-question count (currently 3)
- Output format (one per line, no bullets or numbers)

**Safe to change**:
- Sub-question count limit
- Domain framing

**Do NOT change**:
- The output format must remain **one question per line, plain text** — `sgrag.py` splits on newlines to get sub-questions

---

### 8. `clara_compress.md`

**Loaded by**: `rag/compression/clara.py` (query-time compression)  
**Called at**: `compress_node`, when retrieved context word count >= `COMPRESSION_MIN_WORDS` (default 200)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Placeholder**: `{target_words}` — filled by the compression code as `word_count // 4`  
**Impact**: Medium. Controls how aggressively context is compressed before synthesis.

**What it controls**:
- What information is mandatory to preserve (chunk IDs, named entities, causal relationships)
- What can be removed (filler text, repetition, irrelevant content)
- Output format (plain text only, no headings or commentary)

**Safe to change**:
- The preservation rules (add your domain-specific must-keep items, e.g. "Preserve all case numbers and statutory references")
- Removal instructions

**Do NOT change**:
- The `{target_words}` placeholder — it must remain in the file
- The instruction to preserve chunk ID format `[N] chunk:<id> doc:<id>` — these IDs are used by the synthesizer for citation attribution

---

### 9. `clara_encode_memory.md`

**Loaded by**: `rag/compression/clara.py` (ingestion-time memory encoding)  
**Called at**: During ingestion pipeline Phase 5 (offline, not at query time)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Low at query time (affects memory quality for `clara_memory_search`, top_k=2 augmentation only)

**What it controls**:
- How document chunks are compressed into the CLaRa memory index
- What properties of the source chunk must be preserved in the memory representation

**Safe to change**:
- Domain-specific preservation instructions
- Output structure preference (e.g. bullet points vs prose)

**Note**: Changes here only take effect for chunks ingested **after** the edit. Re-run the ingestion pipeline to regenerate the CLaRa memory index with the new encoding style.

---

### 10. `hallucination_check.md`

**Loaded by**: `guardrails/output/hallucination.py`  
**Called at**: Output guardrail layer (after synthesis, before responder)  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Medium. Controls how strictly the output guardrail blocks answers.

**What it controls**:
- The grounding threshold (when `grounded=false`)
- What counts as acceptable inference vs unacceptable hallucination
- The scoring scale

**Safe to change**:
- Domain framing
- Strictness of "acceptable inference" definition

**Do NOT change without also updating `guardrails/output/hallucination.py`**:
- JSON key names: `grounded`, `score`, `issue`

**Use case tuning**:
- High-stakes domain (medical, legal, financial) → remove the "Acceptable: minor rephrasing" line to enforce strict verbatim grounding
- Advisory domain → expand acceptable inference to include "domain-standard conclusions directly implied by context"

---

### 11. `few_shot.md`

**Loaded by**: `agents/nodes/synthesizer.py` (via `core.prompt_loader.load_few_shot_messages`)  
**Called at**: Every query — examples are injected as prior conversation turns before the live query  
**LLM**: Same as synthesizer (`gpt-4o`, temperature 0.1)  
**Impact**: Medium–High. Well-chosen examples sharpen JSON formatting, citation style, and tone. Poor examples can degrade output quality.

**What it controls**:
- The few-shot examples the LLM sees immediately before each live answer
- Each example demonstrates: the question + context input format → the expected JSON output
- The zero-context fallback pattern (the "no information available" example)

**Format**:
Each example block must be delimited by `--- EXAMPLE ---` on its own line and contain exactly one `### User` section and one `### Assistant` section:
```
--- EXAMPLE ---

### User
Question: <question text>

Context:
[1] (doc:<id> | chunk:<id> | title:<title>)
<content>

### Assistant
{"answer": "...", "citations": [...], "confidence": 0.9, "follow_up_questions": [...]}
```
The `### Assistant` block must be a single-line JSON object — no line breaks inside it.

**Safe to change**:
- All example content: questions, context passages, answers, citations
- Number of examples (0–N; more examples cost more tokens per query)
- Order of examples (put the most representative example last — it's closest to the live query)

**Do NOT change**:
- The `--- EXAMPLE ---` delimiter syntax — the parser splits on this exact string
- The `### User` and `### Assistant` heading text — the parser splits on these strings
- The JSON key names inside the `### Assistant` block — must match `synthesizer.md` output schema

**Graceful degradation**: If `few_shot.md` is deleted or all examples are removed, `load_few_shot_messages()` returns `[]` and the synthesizer runs without few-shot examples. No crash.

**Hot-reload**: Like all prompt files, changes take effect on the next request with no server restart.

---

### 12. `agentic_chunker.md`

**Loaded by**: `rag/ingestion/chunkers.py` (`AgenticChunker` class)  
**Called at**: Ingestion pipeline Phase 2, only when `chunk_strategy="agentic"` is selected  
**LLM**: `gpt-4o-mini`, temperature 0  
**Impact**: Offline only. Affects chunk boundary quality for documents ingested with the agentic strategy.

**What it controls**:
- Chunk size target (currently 100–600 words)
- Boundary rules (split at topic/section boundaries, not mid-sentence)
- Structural preservation (code blocks, tables, lists stay in one chunk)

**Safe to change**:
- Chunk size range (reduce minimum for documents with many short facts, increase maximum for long narrative sections)
- Domain-specific boundary hints (e.g. "Split at each new legal clause" or "Split at each patient encounter")

**Do NOT change**:
- JSON key name: `chunks`
- The "no content loss" rule — all text must appear in exactly one chunk; dropping content corrupts the knowledge base

---

## Quick Reference — Which File to Edit for Common Goals

| Goal | File(s) to Edit |
|---|---|
| Add or replace few-shot Q&A examples | `few_shot.md` |
| Change the assistant's name or persona | `synthesizer.md` (line 1) |
| Change domain (e.g. IT → legal → medical) | `synthesizer.md`, and update all "AtlasForge" references in other prompts |
| Change output language (e.g. respond in Spanish) | `synthesizer.md` (add language instruction to Rules) |
| Make answers stricter / less likely to hallucinate | `synthesizer.md` (confidence rules) + `critic.md` (evaluation criteria) + `hallucination_check.md` |
| Make the system retry harder on bad answers | `critic.md` (widen `retry_needed=true` conditions) |
| Add a new query routing category | `supervisor_router.md` + `agents/supervisor.py` + `agents/state.py` |
| Remove graph/Neo4j entirely | `supervisor_router.md` (remove `graph_heavy`) + `agents/supervisor.py` + `agents/state.py` + `agents/graph.py` |
| Add new entity types to graph lookup | `graph_agent_entity.md` (add type to the pipe-separated list) |
| Change how multi-hop questions are broken down | `planner.md` |
| Change what gets preserved during compression | `clara_compress.md` |
| Change chunk sizes at ingestion | `agentic_chunker.md` (only affects `chunk_strategy="agentic"`) |
| Tighten output safety for high-stakes domains | `hallucination_check.md` + `critic.md` |

---

## Rules for Safe Prompt Editing

1. **Never rename a JSON key** in a prompt without updating the corresponding Python parsing code. The nodes use `.get("key_name")` — a renamed key silently returns `None` and breaks scoring or routing.

2. **Never remove a `{placeholder}`**. Prompts with placeholders (currently only `clara_compress.md` with `{target_words}`) are formatted by Python at call time. Removing a placeholder causes a `KeyError`.

3. **Keep output format instructions explicit**. LLMs are sensitive to "respond with ONLY..." instructions — removing these can cause the model to add prose around JSON, breaking the `JsonOutputParser`.

4. **Test after editing `synthesizer.md`**. It is the only prompt whose output shape the frontend consumes directly. A broken JSON schema will cause the UI to show empty answers.

5. **Ingestion prompts (`agentic_chunker.md`, `clara_encode_memory.md`) require a re-ingest to take effect**. They are called at document load time, not query time. Editing them does not retroactively change already-indexed chunks.

6. **Hot-reload is process-local**. If you run multiple API worker processes, each worker reloads independently on its next call. There is no broadcast mechanism.
