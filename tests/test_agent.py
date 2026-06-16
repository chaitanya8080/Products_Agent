"""
tests/test_agent.py - Layer 3
==============================
Tests the LangChain agent's query responses against live Neo4j + OpenAI.
Auto-skips if Neo4j or OPENAI_API_KEY is not available.

WHY THESE TESTS ARE LOOSE (mostly "assert result['answer']" rather than
checking exact text): the LLM's WORDING can vary even at temperature=0
across model versions. These tests check that the PIPELINE works end-to-end
(question in -> non-empty answer out, correct mode used, no write-Cypher
generated) - not that the LLM phrases things identically every run. Exact
correctness of the underlying DATA is covered by test_neo4j_data.py.

Run:
    pytest tests/test_agent.py -m agent -v
"""

import os
import pytest

pytestmark = pytest.mark.agent


@pytest.fixture(scope="session")
def agent_ask():
    """Import agent.ask - skip if dependencies are missing."""
    # WHAT: only import agent.py (which connects to Neo4j + OpenAI at module
    #       load time) if OPENAI_API_KEY is set
    # WHY:  agent.py calls graph.refresh_schema() and Neo4jVector.from_existing_index()
    #       at import time - importing it with no Neo4j/key would raise an
    #       exception during test COLLECTION, which pytest reports as ERROR
    #       (not SKIPPED) for every test in the file. Wrapping the import in
    #       a fixture lets us turn that into a clean SKIP instead.
    if not os.getenv("OPENAI_API_KEY"):
        pytest.skip("OPENAI_API_KEY not set")
    try:
        from agent import ask
        return ask
    except Exception as exc:
        pytest.skip(f"Agent failed to initialise: {exc}")


class TestAgentDiscovery:
    """Agent can discover products by brand and category."""

    def test_hon_seating_query(self, agent_ask):
        result = agent_ask("Show me HON seating products")
        assert result["answer"]
        assert result["mode_used"] in ("cypher", "vector")
        assert "HON" in result["answer"] or len(result["answer"]) > 20

    def test_kimball_desks_query(self, agent_ask):
        result = agent_ask("What Kimball desk products are available?")
        assert result["answer"]

    def test_allsteel_workstations_query(self, agent_ask):
        result = agent_ask("Show me Allsteel workstation products")
        assert result["answer"]


class TestAgentPriceFilter:
    """Agent correctly applies price ceiling and floor filters."""

    def test_chairs_under_500(self, agent_ask):
        result = agent_ask("Show me chairs under $500")
        assert result["answer"]

    def test_tables_over_2000(self, agent_ask):
        result = agent_ask("Show me conference tables over $2000")
        assert result["answer"]

    def test_price_range_filter(self, agent_ask):
        result = agent_ask("Show me storage products between $200 and $800")
        assert result["answer"]


class TestAgentCertification:
    """Agent retrieves certification-filtered results."""

    def test_bifma_certified(self, agent_ask):
        result = agent_ask("Which products have BIFMA e3 certification?")
        assert result["answer"]
        assert "BIFMA" in result["answer"] or len(result["answer"]) > 20

    def test_greenguard_certified(self, agent_ask):
        result = agent_ask("Show me GREENGUARD Gold certified furniture")
        assert result["answer"]


class TestAgentUseCase:
    """Agent matches products to space types."""

    def test_open_plan_office(self, agent_ask):
        result = agent_ask("What furniture is suitable for open plan offices?")
        assert result["answer"]

    def test_conference_room(self, agent_ask):
        result = agent_ask("I need furniture for a conference room")
        assert result["answer"]

    def test_home_office(self, agent_ask):
        result = agent_ask("Show me home office furniture")
        assert result["answer"]


class TestAgentFinish:
    """Agent filters by color and material finish."""

    def test_charcoal_finish(self, agent_ask):
        result = agent_ask("Show me products available in Charcoal finish")
        assert result["answer"]

    def test_black_leather(self, agent_ask):
        result = agent_ask("Do you have any products in Onyx Leather?")
        assert result["answer"]


class TestAgentCypherQuality:
    """Validate the Cypher query the agent generates is correct and safe."""

    def test_cypher_is_generated(self, agent_ask):
        result = agent_ask("Show me HON chairs", mode="cypher")
        assert result["cypher"] is not None
        assert "MATCH" in result["cypher"].upper()
        assert "Product" in result["cypher"]

    def test_cypher_no_write_operations(self, agent_ask):
        # WHAT: scans the generated Cypher text for write-operation keywords
        # WHY:  this is the test-suite enforcement of the CYPHER_PROMPT rule
        #       "Never use CREATE, MERGE, SET, DELETE - read-only queries only" -
        #       a prompt is an INSTRUCTION, not a GUARANTEE; this test catches
        #       the LLM ignoring that instruction
        result = agent_ask("What are the cheapest Allsteel products?", mode="cypher")
        cypher = (result.get("cypher") or "").upper()
        for forbidden in ("CREATE", "MERGE", "SET", "DELETE", "REMOVE"):
            assert forbidden not in cypher, f"Agent generated write operation: {forbidden}"

    def test_cypher_contains_limit(self, agent_ask):
        result = agent_ask("Show me all Kimball products", mode="cypher")
        cypher = (result.get("cypher") or "").upper()
        assert "LIMIT" in cypher, "Agent should always include LIMIT in Cypher"


class TestAgentEdgeCases:
    """Agent handles edge cases gracefully."""

    def test_unknown_brand_handled(self, agent_ask):
        result = agent_ask("Show me Steelcase products")
        # Agent should respond (not crash) even though Steelcase isn't in the catalog
        assert result["answer"]
        assert len(result["answer"]) > 10

    def test_empty_result_handled(self, agent_ask):
        result = agent_ask("Show me chairs costing over $50,000")
        assert result["answer"]
        assert len(result["answer"]) > 10

    def test_vector_fallback_mode(self, agent_ask):
        result = agent_ask("Something comfortable for long work sessions", mode="vector")
        assert result["mode_used"] == "vector"
        assert result["answer"]
