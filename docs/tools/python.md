# Python

## Role in this project

Python is the glue for every phase: it generates the synthetic catalog, talks
to Neo4j, talks to OpenAI, runs the agent logic, and runs the test suite.
No web framework is involved - everything is plain scripts + functions.

## Concepts used here

### `random.seed(42)` - reproducibility
Fixing the seed means `generate_products()` produces the **exact same 96
products, in the same order, every run**. This matters because the test
suite asserts exact values (96 total, 24 per brand, specific SKU formats) -
without a fixed seed, those assertions would be flaky.

### Dicts and lists as a "schema before the database exists"
`BRANDS`, `CATEGORIES`, `CERTIFICATIONS`, `FINISHES`, `USE_CASES` in
`hni_seed_generator.py` are plain Python data structures that define *what
kinds of things exist* before any database table or graph node does. This is
the same step as sketching an ER diagram before writing `CREATE TABLE`.

### `random.sample()` vs `random.choice()`
- `random.sample(pool, k=3)` - picks `k` **distinct** items, no repeats.
  Used for "3 different product templates per brand+category" and "2-5
  distinct finishes per product".
- `random.choice(pool)` - picks **one** item, repeats allowed across calls.
  Used for picking a series name.

> **Lesson learned in this project:** calling `random.choice()` twice for two
> fields that should represent the *same fact* (product `name` and `series`)
> produced inconsistent data - fixed by calling it once and reusing the
> result. See [docs/process/01-data-generation.md](../process/01-data-generation.md).

### f-strings with format specs
`f"{1000 + idx:04d}"` formats an integer with leading zeros to always show 4
digits (`5` -> `"0005"`). Used in `make_sku()` to build SKUs like
`HO-SEA-1000`.

### String building vs an ORM
`build_cypher()` returns one giant string of Cypher statements by joining a
list of lines. We deliberately produce a **portable text file**
(`seed_data.cypher`) instead of calling Neo4j directly from Python at this
stage - it can be loaded via Neo4j Browser or `cypher-shell` with no Python
involved.

### `os.getenv()` + `python-dotenv`
`load_dotenv()` reads `.env` into environment variables; `os.getenv("KEY",
"default")` reads them with a fallback. This keeps secrets (API keys, DB
passwords) out of source code.

## Interview talking points

- "How do you make a data generator's output testable?" -> fix the random
  seed, then write assertions against the *exact* expected shape.
- "What's the tradeoff of denormalizing data (e.g., embedding text on a
  node)?" -> faster reads, but the duplicated data must be regenerated if its
  source fields change.
