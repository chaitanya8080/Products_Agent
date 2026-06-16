# HNI GBSC Product Agent — Complete Project Flow

This document traces the full data and execution flow of the project from
raw code to a working AI agent answering furniture questions. It covers
every phase in order, showing what goes in, what transformation happens,
and what comes out.

---

## High-Level Overview

```
Phase 1             Phase 2             Phase 3
Python script  -->  Cypher file   -->   Neo4j graph
(generator)         (seed data)         (structured)
                                             |
                                        Phase 3b
                                        OpenAI API
                                        (embeddings)
                                             |
                                        Neo4j graph
                                        (structured +
                                         vector index)
                                             |
                    Phase 4 - agent (LangChain)
                    User question --> GPT-4o --> Cypher
                                  --> Neo4j --> rows
                                  --> GPT-4o --> answer
                                             |
                    Phase 5 - CLI
                    User types --> agent.ask() --> printed answer
```

---

## Phase 1: Synthetic Data Generation

**File:** `hni_seed_generator.py`
**Command:** `python hni_seed_generator.py`

### What goes in

Python data structures defined in the script itself:
- `BRANDS` — 4 brand dicts (name, headquarters, segment)
- `CATEGORIES` — 8 category names
- `SERIES_BY_BRAND` — 4-7 series names per brand
- `TEMPLATES` — 6 product name/description pairs per category
- `CERTIFICATIONS`, `FINISHES`, `USE_CASES` — shared reference lists
- `CONFIG` — price/dimension ranges per category
- `random.seed(42)` — fixes the random sequence for reproducibility

### What happens inside

```
for each BRAND (4):
  for each CATEGORY (8):
    pick 3 templates using random.sample (no duplicates)
    for each template (3):
      pick one series_choice = random.choice(series_pool)
      generate price within CONFIG[category] range
        (+35% if brand.segment == "design" [Kimball])
      build product dict with 16 fields:
        sku, name, brand, category, series, description,
        price_usd, width_in, depth_in, height_in,
        weight_lbs, max_weight_lbs, warranty_years,
        finishes (2-5 picks), certifications (1-3 picks),
        use_cases (1-3 picks)
      append to products list
      idx += 1

Total: 4 x 8 x 3 = 96 product dicts
```

### What comes out

**`products.json`** — 96 product records in JSON, finishes/certs/use_cases
flattened to lists of name strings. Used by `embed_products.py` (Phase 3).

**`seed_data.cypher`** — ~1360-line Cypher script containing:
1. 7 `CREATE CONSTRAINT` statements (unique keys per node label).
2. `MERGE` statements for all Brand, Category, Series, Certification,
   Finish, UseCase nodes.
3. For each of the 96 products:
   - `MERGE` to create/update the `Product` node with all 13 scalar properties.
   - `MATCH + MERGE` to link it to its Brand, Category, Series.
   - `MATCH + MERGE` for each Certification, Finish, UseCase relationship.

---

## Phase 2: Graph Loading

**File:** `seed_data.cypher`
**Command:** `cypher-shell -u neo4j -p <password> -f seed_data.cypher`
(or paste into Neo4j Browser)

### What goes in

`seed_data.cypher` — the Cypher script from Phase 1.

### What happens inside Neo4j

```
1. Constraints created (7 unique key indexes)
2. Lookup nodes created:
   - 4 Brand nodes
   - 8 Category nodes
   - ~27 Series nodes (across all brands)
   - 5 Certification nodes
   - 12 Finish nodes
   - 8 UseCase nodes
3. For each of 96 products:
   - 1 Product node (13 properties)
   - 1 :MAKES relationship (Brand -> Product)
   - 1 :IN_CATEGORY relationship (Product -> Category)
   - 1 :PART_OF relationship (Product -> Series)
   - 1-3 :CERTIFIED_BY relationships (Product -> Certification)
   - 2-5 :AVAILABLE_IN relationships (Product -> Finish)
   - 1-3 :SUITABLE_FOR relationships (Product -> UseCase)
```

### What comes out

A populated Neo4j graph with 7 node labels, 6 relationship types, and
roughly 500-700 individual relationship edges across 96 product nodes.

### Verification queries

```cypher
MATCH (p:Product) RETURN count(p);           -- expect 96
MATCH (b:Brand)-[:MAKES]->(p)
RETURN b.name, count(p) ORDER BY b.name;     -- expect 24 each

MATCH (p:Product)-[:IN_CATEGORY]->(c)
RETURN c.name, count(p) ORDER BY c.name;     -- expect 12 each
```

---

## Phase 3: Embedding Generation

**File:** `embed_products.py`
**Command:** `python embed_products.py`
**Requires:** populated Neo4j (Phase 2) + `OPENAI_API_KEY` in `.env`

### What goes in

`products.json` (from Phase 1) + a running Neo4j instance.

### What happens inside

```
1. Create vector index "product_embeddings" in Neo4j
   (IF NOT EXISTS - idempotent)
   - 1536 dimensions
   - cosine similarity function

2. For each of 96 products:
   a. build_embed_text():
      Concatenate name + description + brand + category + series +
      price + dimensions + finishes + certifications + use_cases
      into one descriptive paragraph string.

   b. Call OpenAI embeddings API:
      Input:  embed_text string
      Model:  text-embedding-3-small
      Output: list of 1536 floating-point numbers (the embedding vector)

   c. Write back to Neo4j:
      MATCH (p:Product {sku: $sku})
      SET p.embedding  = [1536 floats]
          p.embed_text = "HON Convergence Lounge Side Chair. ..."

   d. sleep(0.05) -- rate limiting
```

### What comes out

Every `:Product` node in Neo4j gains two new properties:
- `embedding` — list of 1536 floats, pointing to a location in
  "meaning-space" based on the product's combined text.
- `embed_text` — the string that was embedded (for display and debugging).

The vector index `product_embeddings` is now queryable for similarity
search: given any query vector, Neo4j can find the k nearest product
vectors by cosine angle.

---

## Phase 4: Agent Query Flow

**File:** `agent.py`
**Used from:** `cli.py` (`ask(question)`) or directly in Python.
**Requires:** populated + embedded Neo4j + `OPENAI_API_KEY` in `.env`.

Two separate query paths exist. The `ask()` function tries the Cypher path
first, and falls back to the vector path only on an exception.

---

### Path A: Cypher (structured)

Used for: precise questions with filters — brand, category, price, certification.

```
User question: "Show me HON ergonomic chairs under $600"
        |
        v
graph.refresh_schema()
  returns text description of all node labels,
  relationship types, and property names in the graph
        |
        v
CYPHER_PROMPT
  fills {schema} with the schema text
  fills {question} with the user question
  adds rules: read-only, LIMIT 10, case-sensitive names, etc.
        |
        v
GPT-4o (temperature=0)
  reads prompt, writes a Cypher query:

  MATCH (b:Brand {name: 'HON'})-[:MAKES]->(p:Product)
        -[:IN_CATEGORY]->(c:Category {name: 'Seating'})
  WHERE p.price_usd < 600
    AND toLower(p.description) CONTAINS 'ergonomic'
  RETURN p.name, p.sku, p.price_usd, p.description
  ORDER BY p.price_usd ASC LIMIT 10
        |
        v
Neo4j executes the Cypher
  returns rows: [{name: "...", sku: "...", price_usd: 499, ...}, ...]
        |
        v
QA_PROMPT
  fills {context} with the raw rows (formatted as text)
  fills {question} with the original user question
  instruction: "use ONLY this data, be specific about names/SKUs/prices"
        |
        v
GPT-4o (temperature=0)
  reads rows + question, writes a natural-language answer:

  "Here are HON seating products under $600:
   1. HON Mod Mesh Task Chair (HO-SEA-1015) — $543
      Breathable mesh back with synchro-tilt mechanism..."
        |
        v
ask() returns:
  {
    "answer":      "Here are HON seating products under $600: ...",
    "cypher":      "MATCH (b:Brand {name: 'HON'}) ...",
    "raw_results": [{...}, {...}],
    "mode_used":   "cypher"
  }
```

---

### Path B: Vector (semantic fallback)

Used for: fuzzy questions with no clear schema mapping, or when Path A raises.

```
User question: "Something comfortable for long work sessions"
        |
        v
OpenAI embeddings API
  Input: question text
  Model: text-embedding-3-small (SAME model used in Phase 3)
  Output: [1536 floats] — a vector representing the question's meaning
        |
        v
Neo4j vector index "product_embeddings"
  Input: query vector + k=5
  Operation: find the 5 Product nodes whose .embedding is nearest
             to the query vector by cosine similarity
  Output: 5 Product nodes with their embed_text
        |
        v
ask() formats results as a numbered list and returns:
  {
    "answer":      "Here are the most relevant products I found:\n1. ...",
    "cypher":      None,
    "raw_results": ["HON Convergence Lounge Side Chair. Upholstered...", ...],
    "mode_used":   "vector"
  }
```

---

## Phase 5: CLI Interaction

**File:** `cli.py`
**Command:** `python cli.py [--mode auto|cypher|vector]`

```
python cli.py starts
        |
        v
argparse validates --mode flag (default: "auto")
        |
        v
print BANNER
        |
        v
loop:
    input("You: ")  <-- blocks, waiting for user
        |
     "exit" / "quit" / "q"  --> print "Goodbye", sys.exit(0)
     "help"                  --> print HELP_TEXT, continue
     empty string            --> continue
     any other string        --> agent.ask(question, mode=mode)
                                        |
                                        v
                               print result["answer"]
                               print result["cypher"]  (if not None)
                                        |
                               loop back to input()
```

The CLI is a thin wrapper. All intelligence lives in `agent.py`.

---

## Phase 6: Test Execution Flow

**Command:** `pytest` (Layer 1 only) or `pytest -m neo4j` / `pytest -m agent`

```
pytest starts
  reads pytest.ini -> testpaths = tests
  discovers: test_data_generator.py, test_neo4j_data.py, test_agent.py
  reads conftest.py -> registers fixtures (products, neo4j_driver, etc.)
        |
        v
LAYER 1 — test_data_generator.py (47 tests)
  fixtures used: products, products_by_brand, products_by_category,
                 valid_finish_names, valid_cert_names, valid_use_case_names
  all fixtures: scope="session", pure Python, no external calls
  ALL 47 RUN AND PASS

        |
        v
LAYER 2 — test_neo4j_data.py (35 tests)
  fixtures used: neo4j_driver -> neo4j_session
  neo4j_driver:
    if Neo4j reachable   -> yield driver -> all 35 tests run
    if not reachable     -> pytest.skip() -> all 35 tests SKIP

        |
        v
LAYER 3 — test_agent.py (19 tests)
  fixtures used: agent_ask (session-scoped)
  agent_ask:
    if no OPENAI_API_KEY -> pytest.skip() -> all 19 tests SKIP
    if import agent fails -> pytest.skip() -> all 19 tests SKIP
    if both available    -> imports agent.ask -> all 19 tests RUN

        |
        v
Summary line:
  (no DB)   "47 passed, 54 skipped"
  (with DB + OpenAI) "101 passed"
```

---

## Data Transformation Summary

```
Python dicts (in-memory)
  BRANDS, CATEGORIES, TEMPLATES, CONFIG
        |  [generate_products()]
        v
96 product dicts (in-memory)
  {sku, name, brand, category, series, description,
   price_usd, width_in, ..., finishes:[], certs:[], use_cases:[]}
        |
        +-- [build_cypher()]   -->  seed_data.cypher (text file)
        |                                 |
        |                          [cypher-shell / Neo4j Browser]
        |                                 |
        +-- [json.dump()]      -->  products.json   --> Neo4j graph nodes+edges
                                         |                    |
                                   [build_embed_text()]        |
                                         |               [vector index created]
                                   descriptive string          |
                                         |             [embed stored on node]
                                   [OpenAI API]                |
                                         |                     v
                                   1536-float vector    Neo4j graph
                                                        (structured + vectors)
                                                               |
                                                        [agent.ask()]
                                                               |
                                                   User question (string)
                                                               |
                                              Path A: GPT-4o -> Cypher -> rows -> GPT-4o
                                              Path B: embed question -> vector search
                                                               |
                                                    Natural-language answer (string)
```

---

## Key Decision Points in the Flow

| Decision point | What was chosen | What triggers the alternative |
|---|---|---|
| Cypher vs vector search | Cypher (Path A) tried first | Exception in `cypher_chain.invoke()` |
| Structured vs fuzzy query | Depends on user's question wording | No explicit check — LLM handles it |
| Skip vs error (in tests) | `pytest.skip()` when Neo4j/OpenAI absent | `pytest.skip()` never raises a hard failure |
| Embedding at load time vs query time | At load time (`embed_products.py`) | Query time embedding would be too slow |
| One DB vs two (graph + vector) | One Neo4j (graph + vector index built-in) | A separate Pinecone/Weaviate instance |
