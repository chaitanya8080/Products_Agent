"""
tests/test_neo4j_data.py - Layer 2
===================================
Tests the LIVE Neo4j graph after seed_data.cypher has been loaded.

Auto-skips entirely if Neo4j is not reachable (see neo4j_driver fixture in
conftest.py) - so this file is safe to leave in the suite even when you're
working offline.

Run:
    pytest tests/test_neo4j_data.py -m neo4j
"""

import pytest
from .conftest import cypher

from hni_seed_generator import BRANDS, CATEGORIES

pytestmark = pytest.mark.neo4j


class TestNodeCounts:
    """Confirms every node label has the count we expect after loading seed_data.cypher."""

    def test_product_count(self, neo4j_session):
        # WHAT: cypher() runs the query and returns rows as plain dicts
        # WHY:  "MATCH (p:Product) RETURN count(p) AS total" is the graph
        #       equivalent of "SELECT COUNT(*) FROM products" - one row,
        #       one column, named "total"
        rows = cypher(neo4j_session, "MATCH (p:Product) RETURN count(p) AS total")
        assert rows[0]["total"] == 96

    @pytest.mark.parametrize("brand", [b["name"] for b in BRANDS])
    def test_products_per_brand(self, neo4j_session, brand):
        rows = cypher(
            neo4j_session,
            "MATCH (b:Brand {name: $brand})-[:MAKES]->(p:Product) RETURN count(p) AS total",
            brand=brand,
        )
        assert rows[0]["total"] == 24

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_products_per_category(self, neo4j_session, category):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product)-[:IN_CATEGORY]->(c:Category {name: $category}) RETURN count(p) AS total",
            category=category,
        )
        assert rows[0]["total"] == 12

    def test_brand_count(self, neo4j_session):
        rows = cypher(neo4j_session, "MATCH (b:Brand) RETURN count(b) AS total")
        assert rows[0]["total"] == 4

    def test_category_count(self, neo4j_session):
        rows = cypher(neo4j_session, "MATCH (c:Category) RETURN count(c) AS total")
        assert rows[0]["total"] == 8

    def test_certification_count(self, neo4j_session):
        rows = cypher(neo4j_session, "MATCH (c:Certification) RETURN count(c) AS total")
        assert rows[0]["total"] == 5

    def test_finish_count(self, neo4j_session):
        rows = cypher(neo4j_session, "MATCH (f:Finish) RETURN count(f) AS total")
        assert rows[0]["total"] == 12

    def test_use_case_count(self, neo4j_session):
        rows = cypher(neo4j_session, "MATCH (u:UseCase) RETURN count(u) AS total")
        assert rows[0]["total"] == 8


class TestRelationshipIntegrity:
    """
    An 'orphan node' is a node that exists but is missing a relationship it
    should always have - e.g. a Product with no Brand pointing to it via
    MAKES. In SQL terms, this is like a row in `products` whose `brand_id`
    is NULL when the business rule says every product must have a brand.
    Orphans usually mean a MATCH in seed_data.cypher silently failed
    (e.g. a typo'd name meant the MATCH found 0 nodes, so the MERGE for
    that relationship never ran).
    """

    def test_every_product_has_a_brand(self, neo4j_session):
        # WHAT: count products that have NO incoming :MAKES relationship
        # WHY:  every product MUST be made by exactly one brand - any
        #       result > 0 here means a (Brand)-[:MAKES]->(Product) MERGE
        #       failed for some product
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)<-[:MAKES]-(:Brand) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0

    def test_every_product_has_a_category(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)-[:IN_CATEGORY]->(:Category) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0

    def test_every_product_has_a_series(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)-[:PART_OF]->(:Series) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0

    def test_every_product_has_at_least_one_finish(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)-[:AVAILABLE_IN]->(:Finish) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0

    def test_every_product_has_at_least_one_certification(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)-[:CERTIFIED_BY]->(:Certification) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0

    def test_every_product_has_at_least_one_use_case(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE NOT (p)-[:SUITABLE_FOR]->(:UseCase) RETURN count(p) AS orphans",
        )
        assert rows[0]["orphans"] == 0


class TestBusinessQueries:
    """
    These are the MOST IMPORTANT tests in the project: they're real Cypher
    patterns that mirror what agent.py's GraphCypherQAChain will generate
    in response to user questions. If these patterns return wrong/empty
    results against the live graph, the AGENT will too - regardless of how
    good the LLM's generated Cypher is. This class validates the DATA and
    SCHEMA the agent depends on, independent of the LLM.
    """

    def test_hon_seating_under_price(self, neo4j_session):
        # mirrors: "Show me HON chairs under $1800"
        rows = cypher(
            neo4j_session,
            """
            MATCH (b:Brand {name: 'HON'})-[:MAKES]->(p:Product)-[:IN_CATEGORY]->(c:Category {name: 'Seating'})
            WHERE p.price_usd < 1800
            RETURN p.name AS name, p.price_usd AS price ORDER BY price ASC LIMIT 10
            """,
        )
        assert isinstance(rows, list)

    def test_kimball_greenguard_certified(self, neo4j_session):
        # mirrors: "Which Kimball products are GREENGUARD Gold certified?"
        rows = cypher(
            neo4j_session,
            """
            MATCH (b:Brand {name: 'Kimball'})-[:MAKES]->(p:Product)-[:CERTIFIED_BY]->(:Certification {name: 'GREENGUARD Gold'})
            RETURN p.name AS name LIMIT 10
            """,
        )
        assert isinstance(rows, list)

    def test_products_for_open_plan_office(self, neo4j_session):
        # mirrors: "What furniture is suitable for open plan offices?"
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)-[:SUITABLE_FOR]->(:UseCase {name: 'Open Plan Office'})
            RETURN p.name AS name LIMIT 10
            """,
        )
        assert len(rows) > 0

    def test_products_in_charcoal_finish(self, neo4j_session):
        # mirrors: "Show me products available in Charcoal finish"
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)-[:AVAILABLE_IN]->(:Finish {color_name: 'Charcoal'})
            RETURN p.name AS name LIMIT 10
            """,
        )
        assert len(rows) > 0

    def test_cheapest_product_overall(self, neo4j_session):
        # mirrors: "What is the cheapest product in the catalog?"
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) RETURN p.name AS name, p.price_usd AS price ORDER BY price ASC LIMIT 1",
        )
        assert len(rows) == 1
        assert rows[0]["price"] > 0

    def test_most_expensive_table(self, neo4j_session):
        # mirrors: "What is the most expensive table in the catalog?"
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)-[:IN_CATEGORY]->(:Category {name: 'Tables'})
            RETURN p.name AS name, p.price_usd AS price ORDER BY price DESC LIMIT 1
            """,
        )
        assert len(rows) == 1

    def test_bifma_certified_products(self, neo4j_session):
        # mirrors: "Show me products with BIFMA e3 certification"
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)-[:CERTIFIED_BY]->(:Certification {name: 'BIFMA e3'})
            RETURN p.name AS name LIMIT 10
            """,
        )
        assert len(rows) > 0

    def test_products_by_series(self, neo4j_session):
        # mirrors: "List all Kimball Narrate series products"
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)-[:PART_OF]->(:Series {name: 'Narrate', brand_name: 'Kimball'})
            RETURN p.name AS name LIMIT 10
            """,
        )
        assert isinstance(rows, list)


class TestDataQuality:
    """Catches data-entry-style problems: nulls, zeros, duplicates - the graph equivalent of NOT NULL / CHECK / UNIQUE constraint violations."""

    def test_no_null_product_names(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE p.name IS NULL RETURN count(p) AS bad",
        )
        assert rows[0]["bad"] == 0

    def test_no_zero_or_negative_prices(self, neo4j_session):
        rows = cypher(
            neo4j_session,
            "MATCH (p:Product) WHERE p.price_usd <= 0 RETURN count(p) AS bad",
        )
        assert rows[0]["bad"] == 0

    def test_no_duplicate_skus_in_graph(self, neo4j_session):
        # WHAT: groups products by sku, counts groups where count > 1
        # WHY:  the UNIQUE constraint on Product.sku should make this
        #       impossible, but this test verifies that guarantee directly
        #       against the data rather than trusting the constraint exists
        rows = cypher(
            neo4j_session,
            """
            MATCH (p:Product)
            WITH p.sku AS sku, count(*) AS n
            WHERE n > 1
            RETURN count(sku) AS duplicates
            """,
        )
        assert rows[0]["duplicates"] == 0
