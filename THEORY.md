# HNI GBSC Product Agent — Technology & Architecture Theory

This document explains every major technology choice in this project: what
it is conceptually, why it was chosen over the alternatives, and what would
break or suffer if it were replaced. It is written as a reference for
technical interviews and learning, not as a setup guide.

---

## 1. The Core Problem

A user types a natural-language question about office furniture:

> "Show me HON ergonomic chairs under $600 suitable for an open-plan office"

The system must:
1. Understand the *intent* behind that sentence.
2. Retrieve *exactly the right products* from a structured data store.
3. Return a coherent *natural-language answer*, not raw rows.

This requires three distinct capabilities working together: **natural
language understanding**, **structured data retrieval**, and **answer
synthesis**. No single traditional technology covers all three. The
architecture of this project combines one tool for each.

---

## 2. Why a Graph Database (not SQL)?

### The relational model's weakness here

In a relational database, "products related to brands, certifications,
finishes, and use cases" becomes many-to-many junction tables:

```
PRODUCTS          BRANDS         PRODUCT_CERTIFICATIONS   CERTIFICATIONS
product_id  ----> brand_id       product_id               cert_id
brand_id           ...           cert_id                   ...
...
```

A query like "find all HON products certified BIFMA e3 and available in
Charcoal finish for open-plan offices" requires four or five `JOIN` clauses.
Performance and readability both degrade as you add more relationship hops.

### Why graphs fit this domain naturally

Office furniture products are **inherently relational data** — they belong to
brands, fall into categories, participate in series, carry certifications,
come in finishes, and suit use cases. These are not incidental columns; the
*connections* between entities are the primary facts you want to query.

A graph database stores these connections as first-class objects
("relationships") that are physically linked rather than computed via joins
at query time. Traversing from `Brand → Product → Certification` follows
a pointer, not an index lookup. This makes multi-hop queries faster and
the schema match the domain more naturally.

### The SQL analogy table

| SQL | Neo4j / Cypher |
|---|---|
| Table row | Node |
| Column | Property on a node |
| Primary key | `CREATE CONSTRAINT ... IS UNIQUE` |
| Foreign key | Relationship (typed, directional) |
| `JOIN` | Pattern traversal (`-[:REL]->`) |
| `INSERT` | `CREATE` |
| `INSERT ... ON CONFLICT DO UPDATE` | `MERGE` (idempotent upsert) |
| `CREATE INDEX` | `CREATE VECTOR INDEX` |
| `SELECT COUNT(*) FROM products` | `MATCH (p:Product) RETURN count(p)` |

### Why Neo4j specifically

Neo4j is the most mature production graph database with:
- Built-in **vector indexing** (so embeddings and graph queries live in the
  same database — no second data store needed).
- `GraphCypherQAChain` LangChain integration built and maintained by the
  Neo4j team.
- A free cloud tier (AuraDB) usable without any local installation.

---

## 3. Why Synthetic Data?

Real HNI GBSC product data is proprietary, confidential, and unavailable for
a portfolio project. But the *shape* of the data — brands, categories,
SKUs, certifications, finishes, use cases — is exactly what exists in the
real-world indirect procurement domain.

**Synthetic data generated with a fixed seed (`random.seed(42)`)** gives:
- A realistic catalog that exercises every feature of the schema.
- Fully deterministic output — the same 96 products on every run.
- A safe foundation for a test suite that asserts exact values (counts, SKU
  formats, field ranges) without those assertions becoming flaky.

The fixed seed is the critical detail: without it, tests that assert "there
are exactly 96 products" would be correct *by coincidence* on some runs.

---

## 4. Why Vector Embeddings?

### The limitation of keyword search

SQL `LIKE '%ergonomic%'` is literal substring matching. A product described
as "high-back task chair with lumbar zone support" would not match the
search term "ergonomic" even though it describes the same concept. Keyword
search cannot understand *meaning* — only the exact characters present.

### What embeddings do

An embedding model (here: `text-embedding-3-small`) reads a piece of text
and converts it into a dense vector of 1536 floating-point numbers. The
critical property is **geometric**: texts with similar meanings produce
vectors that point in similar directions in that 1536-dimensional space.
"Comfortable ergonomic chair for long work sessions" and "high-back task
chair with lumbar support" will have high cosine similarity even with zero
shared words.

### Cosine similarity — why this metric?

Cosine similarity measures the angle between two vectors, ignoring their
magnitude. For text embeddings, the *direction* of the vector encodes
meaning while the *length* is an artifact of text length, not content.
Cosine similarity corrects for length, making it the appropriate metric
for comparing embedded texts.

### Why embeddings on the Neo4j nodes (not a separate vector store)?

Storing the `embedding` property directly on each `:Product` node keeps the
vector index and the structured graph in the **same database**. This avoids
running and synchronizing two separate data stores (e.g., Neo4j + Pinecone),
which would require dual writes on any product update and dual reads for
queries that mix graph traversal with semantic search.

---

## 5. Why OpenAI (GPT-4o + text-embedding-3-small)?

### Two different models for two different jobs

**GPT-4o** (chat/language model): Given a natural-language question and a
graph schema, it reasons about the schema and writes a syntactically valid
Cypher query. Given raw query result rows, it synthesizes a coherent
natural-language answer. This requires general language understanding and
reasoning — a capability of large language models.

**`text-embedding-3-small`** (embedding model): Converts text to vectors
for semantic similarity search. It does not generate language; it transforms
text into a numeric representation. Using GPT-4o for embeddings would be
100× more expensive and slower for no additional quality in this task.

### Why `temperature=0` for Cypher generation?

Temperature controls the randomness of an LLM's token selection. At `0`,
the model always picks the highest-probability next token — maximum
determinism. For generating *code* (Cypher is code), we want the same
question to reliably produce the same valid query every time. Randomness is
a bug, not a feature, in this role.

### The two-call architecture

The agent makes **two LLM calls per user question** (on the Cypher path):

1. `(schema + question)` → GPT-4o → `Cypher query`
2. `(raw rows + question)` → GPT-4o → `natural-language answer`

This separation is intentional. Asking the model to produce both Cypher and
a user-facing answer in one step makes the prompt more complex and the
outputs harder to validate. Splitting the task makes each step simpler and
individually testable.

---

## 6. Why LangChain?

### What it replaces

Without LangChain, a developer must hand-write:
- The prompt that asks the LLM to generate Cypher.
- The code that extracts the Cypher text from the LLM's response.
- The code that runs that Cypher against Neo4j.
- The second prompt that asks the LLM to synthesize an answer.
- The error handling for invalid Cypher.
- The fallback to vector search on failure.

### What it provides

`GraphCypherQAChain.from_llm(...)` packages the entire NL → Cypher → DB →
NL pipeline into one configurable object. LangChain also provides:

- **`PromptTemplate`**: structured prompt construction with named variables
  (`{schema}`, `{question}`) — the schema is injected automatically from
  `graph.refresh_schema()`.
- **`Neo4jGraph`**: a wrapper that both manages the Neo4j driver and
  introspects the schema, providing it to the LLM automatically.
- **`Neo4jVector`**: an integration that wraps the Neo4j vector index in
  LangChain's `similarity_search()` interface.

### The custom prompt as "business logic"

The default `GraphCypherQAChain` prompt does not know this schema's
constraints: case-sensitive node labels, read-only requirement, minimum
return fields, `LIMIT` requirement. `CYPHER_PROMPT` in `agent.py` encodes
these as rules given to the LLM. This is where domain knowledge becomes
prompt engineering — the same design role that validation rules play in a
traditional application.

### `allow_dangerous_requests=True` — what the risk actually is

This flag is required because `GraphCypherQAChain` executes
LLM-generated Cypher against a live database. The concern is
prompt injection: a malicious user question could try to trick the LLM into
generating `DELETE` or `SET` statements. The mitigations in this project are
(1) the `CYPHER_PROMPT` rule forbidding write operations and (2) the test
`test_cypher_no_write_operations` that scans generated Cypher for forbidden
keywords. The flag is an "I understand the risk" acknowledgement, not itself
a protection mechanism.

---

## 7. Why Pytest? Why Three Layers?

### Why not just test "at the end" with the full agent?

Testing the full agent (Layer 3) requires Neo4j running, OpenAI API access,
and takes multiple seconds per test. If every test required all three, a
broken `random.seed` call in the data generator would only surface after a
30-second agent test. The three-layer design catches each failure at the
*lowest* layer where it is visible.

| Layer | Tests | Requires | Catches |
|---|---|---|---|
| 1 - Generator | `test_data_generator.py` | Python only | data contract: counts, formats, field ranges |
| 2 - Graph | `test_neo4j_data.py` | Neo4j | schema load integrity, orphan nodes, Cypher patterns |
| 3 - Agent | `test_agent.py` | Neo4j + OpenAI | end-to-end pipeline, Cypher safety, edge cases |

### Why fixtures instead of setup/teardown?

pytest fixtures are composable and scoped. `neo4j_session` depends on
`neo4j_driver`, which calls `pytest.skip()` if Neo4j is unreachable —
automatically propagating the skip to all dependents without any additional
code. Traditional `setUp()/tearDown()` methods don't compose this way.

### `scope="session"` — the key performance decision

`generate_products()` is called once per test session and shared across all
47 Layer 1 tests. Without `scope="session"`, pytest would call it 47 times
redundantly. For a slow fixture (a DB query, an API call), the difference
would be dramatic.

### `@pytest.mark.parametrize` — why it matters for test reporting

Four brand tests written as `parametrize("brand", [...])` appear in the
report as four independent entries: `test_count_per_brand[HON]`,
`[Allsteel]`, `[HNI]`, `[Kimball]`. A failure on `[Kimball]` does not hide
the other three. A loop inside one test function gives one pass/fail for all
four iterations combined.

---

## 8. Why This Schema Design?

### 7 node types instead of one big `products` table

A flat `products` table with `brand`, `category`, `certification1`,
`certification2` columns has several problems: certifications are
multivalued (a product can have 1-3), finishes are multivalued (2-5), and
queries like "all products sharing a certification" require scanning every
row. Representing certifications, finishes, and use cases as separate nodes
connected by typed relationships makes these queries first-class traversals
rather than JSON-field hacks.

### Relationship direction — why it matters

`(Brand)-[:MAKES]->(Product)` vs `(Product)-[:MADE_BY]->(Brand)` are
logically equivalent but physically different traversal directions.
Convention here: the *agent* of the action points to the *receiver*.
The Cypher queries the agent generates match this direction:
`MATCH (b:Brand)-[:MAKES]->(p:Product)`.

### Why no `User` node?

This project models a **product catalog**, not a user-product recommendation
graph. Adding users, sessions, or purchase history would require a different
schema and is outside the scope of demonstrating LangChain + Neo4j +
vector search together.

---

## 9. The Fallback Pattern — Graceful Degradation

The `ask()` function in `agent.py` implements a two-path design:

```
User question
    |
    +--> GraphCypherQAChain (structured Cypher path)
    |         |
    |    success?  --> natural-language answer (via 2 LLM calls)
    |         |
    |    exception? --> vector similarity search (1 embedding call)
    |                       |
    |                       --> nearest 5 products by meaning
```

This is the "graceful degradation" pattern: the user gets *some useful
response* regardless of whether the LLM generates valid Cypher or not.
The alternative (letting exceptions bubble up) would mean the CLI crashes
on any ambiguous or poorly-worded question.

Note: the fallback triggers only on *exceptions*, not on *empty results*.
A question with no matching products returns "I found no matching products"
via the QA prompt, not a fallback to vector search.

---

## 10. What This Project Demonstrates

| Skill | Where it appears |
|---|---|
| Knowledge graph design | 7 node types, 6 relationship types, vector index |
| AI agent engineering | `GraphCypherQAChain` with custom prompts, dual retrieval |
| Prompt engineering | `CYPHER_PROMPT` encodes domain rules and safety constraints |
| Data pipeline design | generator → Cypher → Neo4j → embeddings → agent |
| QA / testing theory | 3-layer pytest suite, fixtures, parametrize, auto-skip |
| Python engineering | reproducible synthetic data, modular design, dotenv config |
| Domain knowledge | HNI GBSC office furniture ontology mapped to a real graph schema |
