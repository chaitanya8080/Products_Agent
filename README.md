# HNI GBSC Product Knowledge Graph Agent

An AI agent that answers natural-language questions about an office furniture
catalog (96 synthetic products, 4 brands: HON, Allsteel, HNI, Kimball) by
translating questions into Cypher queries against a Neo4j knowledge graph,
with a vector-similarity fallback for fuzzy questions.

```
"Show me HON ergonomic chairs under $600"
        |
        v
  LangChain (GraphCypherQAChain)
        |
        v
  GPT-4o writes Cypher  --->  Neo4j graph  --->  rows
        |                                          |
        +------------------ GPT-4o ---------------+
                              |
                              v
                     natural-language answer
```

If Cypher generation fails, the agent falls back to embedding the question
and finding the closest products by cosine similarity (Neo4j vector index).

## Tech stack

| Layer | Tool |
|---|---|
| Graph DB | Neo4j (AuraDB free tier or local) |
| Vector index | Neo4j Vector |
| Orchestration | LangChain (`GraphCypherQAChain`) |
| LLM | OpenAI GPT-4o |
| Embeddings | OpenAI `text-embedding-3-small` |
| Testing | pytest (3-layer suite) |

## Project status

| Piece | Status |
|---|---|
| `hni_seed_generator.py` -> `seed_data.cypher` + `products.json` | done, 47/47 unit tests pass |
| `embed_products.py` | written, needs live Neo4j + `OPENAI_API_KEY` to run |
| `agent.py` (LangChain agent) | written, needs live Neo4j + `OPENAI_API_KEY` to run |
| `cli.py` (interactive CLI) | written, depends on `agent.py` |
| `tests/` (pytest, 3 layers) | 47 pass (Layer 1), 54 skip until Neo4j/OpenAI configured |

## Folder structure

```
hni-product-agent/
|-- .env.example              template for secrets (copy to .env)
|-- .gitignore
|-- requirements.txt
|-- pytest.ini
|-- hni_seed_generator.py     Phase 1: synthetic data -> seed_data.cypher + products.json
|-- embed_products.py         Phase 3: generates + stores OpenAI embeddings in Neo4j
|-- agent.py                  Phase 4: LangChain agent (ask() function)
|-- cli.py                    Phase 5: interactive CLI
|-- tests/
|   |-- conftest.py           shared fixtures
|   |-- test_data_generator.py  Layer 1: pure Python, no DB
|   |-- test_neo4j_data.py      Layer 2: live graph checks (auto-skip)
|   |-- test_agent.py           Layer 3: agent response checks (auto-skip)
|-- docs/
    |-- tools/                 one file per technology used
    |-- process/               one file per pipeline phase
```

## How to run (once Neo4j + OpenAI are configured)

```bash
# 1. install deps
pip install -r requirements.txt

# 2. configure secrets
cp .env.example .env
# fill in NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD / OPENAI_API_KEY

# 3. generate synthetic data (already done, re-run anytime)
python hni_seed_generator.py

# 4. load seed_data.cypher into Neo4j (Browser or cypher-shell)
cypher-shell -u neo4j -p <password> -f seed_data.cypher

# 5. generate + store embeddings
python embed_products.py

# 6. run the test suite
pytest                      # Layer 1 always runs
pytest -m neo4j             # Layer 2, needs Neo4j
pytest -m agent             # Layer 3, needs Neo4j + OpenAI

# 7. talk to the agent
python cli.py
```

## Documentation

- [docs/tools/](docs/tools/) - what each technology is and why it's used, with SQL analogies
- [docs/process/](docs/process/) - what happens in each phase of the pipeline, in order
