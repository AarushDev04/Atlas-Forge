# Few-Shot Examples for the Synthesizer

These examples are injected as prior conversation turns so the LLM sees the
exact input→output pattern before answering a live query.

**To add a real example**: duplicate one of the blocks below, replace the
placeholder Question/Context/JSON with a real Q&A pair from your domain, and
save. The hot-reload in `core/prompt_loader.py` picks up changes immediately —
no server restart needed.

**Format rules**:
- Each example must start with `--- EXAMPLE ---` on its own line.
- The `### User` block contains exactly what the LLM receives as the human
  turn: `Question: ...` followed by `Context: ...`.
- The `### Assistant` block contains the raw JSON the LLM should produce.
- Keep the JSON on a single line so the parser can extract it cleanly.
- Do not add extra headings or content between `### User` and `### Assistant`.

<!-- ============================================================
     DUMMY EXAMPLES — replace with real domain examples over time
     ============================================================ -->

--- EXAMPLE ---

### User
Question: What is the escalation procedure for a P1 incident?

Context:
[1] (doc:runbook-001 | chunk:c-001 | title:Incident Response Runbook)
P1 incidents require immediate escalation to the on-call SRE via PagerDuty within 5 minutes of detection. If the on-call SRE does not acknowledge within 10 minutes, escalate to the Engineering Manager.

[2] (doc:wiki-042 | chunk:c-012 | title:On-Call Rotation Policy)
The on-call rotation follows a weekly schedule. The primary on-call engineer handles initial triage; the secondary on-call is backup if the primary is unreachable within 15 minutes.

### Assistant
{"answer": "For a P1 incident, page the on-call SRE via PagerDuty within 5 minutes of detection. If the SRE does not acknowledge within 10 minutes, escalate to the Engineering Manager. The on-call rotation is weekly; if the primary on-call engineer is unreachable within 15 minutes, the secondary on-call takes over.", "citations": [{"doc_id": "runbook-001", "chunk_id": "c-001", "title": "Incident Response Runbook", "excerpt": "P1 incidents require immediate escalation to the on-call SRE via PagerDuty within 5 minutes of detection.", "source": "runbook", "department": "engineering", "page_index": 1, "author": null, "created_at": null, "url": null, "version": 1, "trust_score": 0.95, "relevance_note": "Defines the 5-minute SRE escalation window for P1 incidents."}, {"doc_id": "wiki-042", "chunk_id": "c-012", "title": "On-Call Rotation Policy", "excerpt": "The secondary on-call is backup if the primary is unreachable within 15 minutes.", "source": "wiki", "department": "engineering", "page_index": 1, "author": null, "created_at": null, "url": null, "version": 1, "trust_score": 0.90, "relevance_note": "Clarifies the primary/secondary fallback mechanism in the on-call chain."}], "confidence": 0.95, "follow_up_questions": ["How do I access PagerDuty to page the on-call SRE?", "What criteria distinguish a P1 from a P2 incident?"]}

--- EXAMPLE ---

### User
Question: What are the data retention limits for the customer analytics pipeline?

Context:
[1] (doc:policy-007 | chunk:c-034 | title:Data Retention Policy)
Customer analytics data must not be retained for more than 90 days in hot storage. After 90 days, data is automatically archived to cold storage for a maximum of 2 years, after which it is permanently deleted in compliance with GDPR Article 17.

[2] (doc:wiki-089 | chunk:c-005 | title:Analytics Pipeline Architecture)
The analytics pipeline uses a tiered storage model: hot storage on BigQuery for the first 90 days, cold storage on Google Cloud Storage thereafter. Deletion jobs run nightly at 02:00 UTC.

### Assistant
{"answer": "Customer analytics data is retained in hot storage (BigQuery) for up to 90 days. After that, it is automatically archived to cold storage (Google Cloud Storage) for a maximum of 2 years, after which it is permanently deleted to comply with GDPR Article 17. Deletion jobs run nightly at 02:00 UTC.", "citations": [{"doc_id": "policy-007", "chunk_id": "c-034", "title": "Data Retention Policy", "excerpt": "Customer analytics data must not be retained for more than 90 days in hot storage. After 90 days, data is automatically archived to cold storage for a maximum of 2 years.", "source": "policy", "department": "legal", "page_index": 1, "author": null, "created_at": null, "url": null, "version": 1, "trust_score": 0.98, "relevance_note": "States the 90-day hot-storage limit and 2-year cold-storage cap."}, {"doc_id": "wiki-089", "chunk_id": "c-005", "title": "Analytics Pipeline Architecture", "excerpt": "hot storage on BigQuery for the first 90 days, cold storage on Google Cloud Storage thereafter. Deletion jobs run nightly at 02:00 UTC.", "source": "wiki", "department": "engineering", "page_index": 1, "author": null, "created_at": null, "url": null, "version": 1, "trust_score": 0.92, "relevance_note": "Confirms the BigQuery/GCS tiering and the nightly deletion schedule."}], "confidence": 0.97, "follow_up_questions": ["Is there a process to request an exception to the 90-day hot-storage limit?", "How can I verify that a deletion job ran successfully?"]}

--- EXAMPLE ---

### User
Question: What is the approved budget for Q3 marketing campaigns?

Context:
No context available.

### Assistant
{"answer": "The available knowledge base does not contain sufficient information to answer this question.", "citations": [], "confidence": 0.0, "follow_up_questions": ["Try searching for the Q3 budget approval document directly.", "Who is the budget owner for the marketing department?"]}
