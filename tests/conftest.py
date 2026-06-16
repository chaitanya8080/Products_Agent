"""
conftest.py - shared pytest fixtures
"""
import sys, os, pytest
from collections import defaultdict

# WHAT: adds the project root (one level up from tests/) to Python's import path
# WHY:  lets "from hni_seed_generator import ..." work even though conftest.py
#       lives inside tests/, not the project root
# LEARN: sys.path is the list of folders Python searches for modules - this
#        is the same fix as setting PYTHONPATH, done in code so it's automatic
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from hni_seed_generator import (
    generate_products, BRANDS, CATEGORIES, SERIES_BY_BRAND,
    CERTIFICATIONS, FINISHES, USE_CASES,
)

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")


@pytest.fixture(scope="session")
def products():
    # WHAT: generates the full 96-product list ONCE for the whole test run
    # WHY:  generate_products() is deterministic (random.seed(42)) and no
    #       test mutates this list, so 80+ tests can safely share one copy
    # LEARN: scope="session" = "run this fixture once, reuse the result
    #        everywhere" - the opposite is scope="function" (default),
    #        which re-runs per test
    return generate_products()


@pytest.fixture(scope="session")
def products_by_brand(products):
    # WHAT: groups the 96 products into a dict keyed by brand name
    # WHY:  tests like "HON has exactly 24 products" need to filter by brand
    #       repeatedly - precomputing this grouping once is cheaper and
    #       clearer than filtering products in every test
    # LEARN: defaultdict(list) avoids a KeyError/if-check when appending to
    #        a key that hasn't been seen yet - same idea as a GROUP BY in SQL
    r = defaultdict(list)
    for p in products: r[p["brand"]].append(p)
    return dict(r)


@pytest.fixture(scope="session")
def products_by_category(products):
    # WHAT: groups the 96 products into a dict keyed by category name
    # WHY:  mirrors products_by_brand - used by tests checking "12 per category"
    r = defaultdict(list)
    for p in products: r[p["category"]].append(p)
    return dict(r)


@pytest.fixture(scope="session")
def valid_finish_names():
    # WHAT: the set of all legal finish color names from hni_seed_generator
    # WHY:  tests can check "every product's finishes are a SUBSET of this
    #       set" - catches typos/new finishes added in one place but not the other
    # LEARN: a set (not list) because membership checks (`x in valid_names`)
    #        are O(1) on a set vs O(n) on a list
    return {f["color_name"] for f in FINISHES}


@pytest.fixture(scope="session")
def valid_cert_names():
    return {c["name"] for c in CERTIFICATIONS}


@pytest.fixture(scope="session")
def valid_use_case_names():
    return {u["name"] for u in USE_CASES}


@pytest.fixture(scope="session")
def neo4j_driver():
    # WHAT: tries to open a real connection to Neo4j and verify it's reachable
    # WHY:  any test needing live data depends on this fixture - if Neo4j
    #       isn't running, we want those tests to SKIP, not ERROR with a
    #       confusing connection traceback
    # LEARN: pytest.skip() inside a fixture automatically skips every test
    #        that depends on it (directly or transitively) - this is how the
    #        "neo4j" marker's auto-skip behavior actually works under the hood
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        driver.verify_connectivity()
        yield driver
        driver.close()
    except Exception as exc:
        pytest.skip(f"Neo4j not reachable - {exc}")


@pytest.fixture(scope="session")
def neo4j_session(neo4j_driver):
    # WHAT: opens a Neo4j "session" (a unit of work) from the shared driver
    # WHY:  depends on neo4j_driver, so it inherits the auto-skip if Neo4j
    #       is offline - tests just ask for neo4j_session and don't need to
    #       know about the driver at all
    with neo4j_driver.session() as session:
        yield session


def cypher(session, query: str, **params) -> list:
    # WHAT: runs a Cypher query and returns the results as a list of plain dicts
    # WHY:  session.run(...).data() is the boilerplate every test would
    #       otherwise repeat - this one-line helper keeps test bodies short
    # LEARN: **params forwards named arguments straight through to
    #        session.run(), so cypher(session, "... WHERE x = $name", name="HON")
    #        works exactly like a parameterized SQL query
    return session.run(query, **params).data()
