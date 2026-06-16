# pytest

## Role in this project

pytest is the test runner for a 3-layer test suite that validates the project
at increasing levels of integration — from pure Python data generation (no
external dependencies) to a live LangChain agent running against Neo4j and
OpenAI. `pytest.ini` configures test discovery and registers custom markers
(`neo4j`, `agent`) used to select or skip entire test layers.

---

## Core Concepts Used

### Fixtures — why not just call `generate_products()` in each test?

A fixture is a function pytest calls *for you* and passes the result as a
parameter to any test function that declares it by name. Without fixtures,
every test would call `generate_products()` itself — 47 redundant calls to
the same function, each producing the same result. Fixtures centralize setup
so that:
- If setup logic changes (e.g. `generate_products()` gains a required
  argument), you fix it in one fixture, not in 47 tests.
- Expensive setup (a database connection, an API call) runs once and is
  reused.

```python
# WITHOUT fixture - repeated in every test
def test_total_is_96():
    products = generate_products()   # called 47 times total
    assert len(products) == 96

# WITH fixture - called once, shared automatically
@pytest.fixture(scope="session")
def products():
    return generate_products()       # called exactly once

def test_total_is_96(products):      # pytest injects the result
    assert len(products) == 96
```

---

### `scope="session"` vs `scope="function"`

Scope controls *how often* a fixture is executed:

| Scope | Re-runs when | Use when |
|---|---|---|
| `"function"` (default) | every single test function | setup must be fresh per test (e.g. a mutable object) |
| `"class"` | each test class | shared setup within one class |
| `"module"` | each test file | shared setup within one file |
| `"session"` | once for the whole test run | setup is expensive or the result is read-only |

In this project, `products()`, `products_by_brand()`, `neo4j_driver()`, and
all other shared fixtures are `scope="session"` because:
1. `generate_products()` is deterministic (fixed seed) — the result is
   identical every call.
2. No test *mutates* the returned list — all tests only read it.
3. The Neo4j driver is a connection that should be opened once and shared,
   not opened and closed 35 times.

---

### `@pytest.mark.parametrize` — why better than a loop inside one test

Consider testing that each brand has exactly 24 products:

```python
# AS A LOOP — one test, one result
def test_count_per_brand(products_by_brand):
    for brand in ["HON", "Allsteel", "HNI", "Kimball"]:
        assert len(products_by_brand[brand]) == 24
    # If Kimball fails: you see ONE failure, no info about HON/Allsteel/HNI

# AS PARAMETRIZE — four independent tests
@pytest.mark.parametrize("brand", ["HON", "Allsteel", "HNI", "Kimball"])
def test_count_per_brand(products_by_brand, brand):
    assert len(products_by_brand[brand]) == 24
    # Report shows: test_count_per_brand[HON] PASSED
    #               test_count_per_brand[Allsteel] PASSED
    #               test_count_per_brand[HNI] PASSED
    #               test_count_per_brand[Kimball] FAILED  <- isolated
```

`parametrize` turns one function into N independent test cases — each with
its own name in the report, its own pass/fail status, and its own failure
message. A failure on one does not hide the results of the others.

---

### `conftest.py` — why pytest finds it automatically

`conftest.py` is a reserved filename pytest scans for automatically in the
`tests/` directory (and parent directories, up to the rootdir). Fixtures
defined in `conftest.py` are available to **every test file in that
directory tree** without any `import` statement. It is the shared setup
module for the entire suite.

This is different from a normal Python module — you never write
`from conftest import products`. pytest's plugin system injects fixtures
by name (parameter name matching) at collection time.

---

### Custom markers and the auto-skip pattern

`pytest.ini` registers two custom markers:

```ini
markers =
    neo4j: requires a live Neo4j connection (bolt://localhost:7687)
    agent: requires Neo4j + OpenAI API key
```

The marker alone does nothing — it is the **fixture** that implements the
skip logic:

```python
@pytest.fixture(scope="session")
def neo4j_driver():
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        driver.verify_connectivity()   # actually tries to connect
        yield driver
        driver.close()
    except Exception as exc:
        pytest.skip(f"Neo4j not reachable - {exc}")  # <- skips all dependents
```

When `neo4j_driver` calls `pytest.skip()`, pytest automatically skips every
test that depends on it — directly (tests that request `neo4j_driver`) or
transitively (tests that request `neo4j_session`, which depends on
`neo4j_driver`). No `if not neo4j_available: pytest.skip()` check needed
inside individual tests.

---

### The `cypher()` helper function in `conftest.py`

```python
def cypher(session, query: str, **params) -> list:
    return session.run(query, **params).data()
```

This is not a fixture — it is a plain helper function. It wraps the Neo4j
driver's `session.run(...).data()` pattern (which returns results as a list
of dicts) so test bodies stay short. Without it, every test would repeat:

```python
result = neo4j_session.run("MATCH (p:Product) RETURN count(p) AS total")
rows = result.data()
assert rows[0]["total"] == 96
```

With it:
```python
rows = cypher(neo4j_session, "MATCH (p:Product) RETURN count(p) AS total")
assert rows[0]["total"] == 96
```

---

## Reading pytest Output

### The status words

| Status | Meaning |
|---|---|
| **PASSED** | Every `assert` in the test evaluated `True`. The test does what it claims. |
| **FAILED** | An `assert` evaluated `False`, or the test raised an unexpected exception. Something is broken. The `--tb=short` flag (in `pytest.ini`) shows a compact traceback pointing to the exact failing line. |
| **SKIPPED** | The test (or a fixture it depends on) called `pytest.skip(...)` and never ran its assertions. This is NOT a failure — it means "the preconditions for this test were not met." In this project, skips are expected when Neo4j or OpenAI credentials are absent. |
| **ERROR** | The test *could not be collected or set up* — a syntax error, a missing import, or a fixture that raised (rather than `skip`'d). Errors appear before tests run and always indicate something needs fixing. |
| **XFAIL** | "Expected failure." The test is marked `@pytest.mark.xfail` and *failed as predicted* — used to document known unfixed bugs. Counts as "ok" in the summary. |
| **XPASS** | "Unexpected pass." An `xfail`-marked test passed — often signals that a bug was fixed and the marker should be removed. |

### The summary line: `47 passed, 54 skipped in 6.72s`

In this project's current state (no Neo4j, no OpenAI key):
- **47 passed** — all Layer 1 (`test_data_generator.py`) tests.
- **54 skipped** — 35 from `test_neo4j_data.py` (Neo4j unreachable via
  `neo4j_driver` fixture) + 19 from `test_agent.py` (no `OPENAI_API_KEY`
  found in `agent_ask` fixture).

Once Neo4j and OpenAI are configured:
- All 101 tests should pass.

---

## The Three Test Layers

| Layer | File | Requires | Catches |
|---|---|---|---|
| 1 — Data generator | `test_data_generator.py` | Python only (no network) | Data contract: counts, SKU formats, field ranges, relationship counts, naming conventions |
| 2 — Live graph | `test_neo4j_data.py` | Live Neo4j | Graph load integrity, orphan nodes, Cypher query patterns the agent relies on, data quality |
| 3 — Live agent | `test_agent.py` | Live Neo4j + OpenAI | End-to-end pipeline, Cypher safety (no write ops), vector fallback, edge cases |

### Why Layer 1 catches bugs Layer 3 can't isolate

If the data generator silently produces 95 instead of 96 products (e.g. a
category was accidentally removed from `CATEGORIES`), Layer 3 agent tests
would still "pass" if the agent returns *some* answer for *some* products.
Layer 1 catches the gap immediately, without any external services, in under
1 second.

### A real bug this test suite caught

During development, `test_name_contains_series` (`TestNaming`) failed:

```
AssertionError: assert 'Nucleus' in 'HON Convergence Lounge Side Chair'
```

Root cause: the `name` and `series` fields both called `random.choice(series_pool)` 
independently — two separate random picks, producing different series names
for the same field. Fixed by computing `series_choice = random.choice(series_pool)`
once and reusing it. Without this test, the inconsistency would have silently
loaded into Neo4j — products whose `name` and `PART_OF` series relationship
pointed to different series.

---

## Interview Talking Points

- "How do you test code that depends on an external database without making
  every CI run require that database?" → `pytest.skip()` inside a fixture,
  triggered by a connectivity check — all dependent tests auto-skip, CI
  stays green without Neo4j running.
- "Why split into three test layers instead of one file?" → each layer
  isolates a different failure surface (pure logic / loaded data / LLM
  behavior) so a failure tells you *which system* broke, not just "something
  is wrong."
- "Walk me through a bug your test suite caught." → `test_name_contains_series`
  — two independent `random.choice()` calls produced mismatched `name` and
  `series` fields; fixed by single-source-of-truth variable reuse.
- "What is the difference between SKIPPED and FAILED in pytest?" → SKIPPED
  means the test's *preconditions* weren't met (expected, documented);
  FAILED means the code under test *does not behave correctly* (must be
  fixed).
