# Atlas Forge — Data Model Reference

## Document Layer

### Document
The canonical unit of source content. Every file, ticket, or page ingested
becomes a Document before being chunked.

| Field | Type | Description |
|---|---|---|
| id | UUID | Globally unique identifier |
| source | SourceType | wiki / incident / ticket / runbook / policy / product_doc |
| department | DepartmentType | engineering / support / sales / finance / legal / security |
| title | str | Human-readable title |
| content | str | Full text content |
| created_at | datetime | Source creation timestamp |
| version | int | Document version number |
| trust_score | float 0-1 | Source reliability (1.0 = authoritative policy) |
| tags | list[str] | Searchable tags |
| author | str? | Author if known |
| metadata | dict | Flexible additional fields |

### Chunk
A section of a document, ready for embedding and indexing.

| Field | Type | Description |
|---|---|---|
| id | UUID | Chunk identifier (also the Qdrant point ID) |
| doc_id | UUID | Parent document reference |
| content | str | Chunk text |
| chunk_index | int | Position within parent document |
| chunk_strategy | str | fixed / recursive / semantic / agentic |
| embedding | list[float] | Dense vector (1024-dim for bge-large) |
| sparse_vector | dict[int, float] | SPLADE token → weight mapping |
| metadata | dict | Passthrough from Document for filtering |

## Knowledge Graph Layer

### Entity
A named node in the Neo4j knowledge graph.

```cypher
(:Person {id, name, description})
(:Team {id, name})
(:System {id, name})
(:Service {id, name})
(:API {id, name})
(:Customer {id, name})
(:Incident {id, name, severity})
```

### Edge (Relationship)

```cypher
(Person)-[:OWNS]->(Service)
(Incident)-[:CAUSED]->(Incident)
(Incident)-[:AFFECTED]->(Customer)
(Service)-[:DEPENDS_ON]->(Service)
(Team)-[:CREATED]->(Service)
(Incident)-[:RESOLVED]->(Incident)
(Incident)-[:ESCALATED_TO]->(Person)
```

## Retrieval Layer

### RetrievedChunk
Output of any retrieval branch, annotated with provenance.

| Field | Type | Description |
|---|---|---|
| chunk | Chunk | The retrieved chunk |
| score | float | Raw retrieval score |
| source_branch | str | dense / sparse / graph |
| rank | int | Position in the ranked list |

### Citation
A single source reference in the generated answer.

| Field | Type | Description |
|---|---|---|
| doc_id | UUID | Source document |
| chunk_id | UUID | Specific chunk |
| title | str | Document title |
| source | SourceType | Document type |
| department | str | Owning department |
| excerpt | str | Relevant text excerpt |
| score | float | Relevance score |

## Eval Layer

### GoldenQuestion
One entry in the 500-question evaluation dataset.

| Field | Type | Description |
|---|---|---|
| id | UUID | Question identifier |
| question | str | Question text |
| ground_truth | str | Expected answer |
| expected_doc_ids | list[UUID] | Documents that should be retrieved |
| question_type | QueryType | simple / multi_hop / graph_heavy / policy_sensitive / reasoning |
| difficulty | str | easy / medium / hard |

## Score Thresholds (CI Gate)

| Metric | Threshold | Action |
|---|---|---|
| Faithfulness | ≥ 0.85 | Fail CI if below |
| Recall@10 | ≥ 0.80 | Fail CI if below |
| Answer Relevancy | ≥ 0.75 | Warning |
| Context Precision | ≥ 0.70 | Warning |
| P95 Latency | ≤ 3000ms | Fail CI if above |
