"""
agent.py
========
HNI GBSC Product Agent - LangChain + Neo4j + OpenAI

Two query paths:
  1. GraphCypherQAChain  -> LLM generates Cypher -> Neo4j returns results -> LLM formats answer
  2. Neo4jVector search  -> semantic similarity fallback for open-ended queries

Usage:
    from agent import ask
    print(ask("Show me HON ergonomic chairs under $600"))
"""

import os
from dotenv import load_dotenv
from langchain_community.graphs import Neo4jGraph
from langchain.chains import GraphCypherQAChain
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_community.vectorstores import Neo4jVector
from langchain_core.prompts import PromptTemplate

load_dotenv()

# -- Connection config --------------------------------------------------------
NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# -- LLM ------------------------------------------------------------------------
# WHAT: the chat model used for both Cypher generation and answer phrasing
# WHY:  temperature=0 -> "always pick the most likely token" -> the SAME
#       question reliably produces the SAME Cypher query every time
# LEARN: temperature is a creativity dial: 0 = deterministic/predictable,
#        higher values = more varied/creative wording. For generating
#        *queries* (which must be syntactically valid), low/zero is correct.
#
# To use Ollama instead of OpenAI, replace with:
#   from langchain_ollama import ChatOllama
#   llm = ChatOllama(model=os.getenv("OLLAMA_MODEL", "llama3"), temperature=0)
llm = ChatOpenAI(
    model="gpt-4o",
    temperature=0,
    api_key=OPENAI_API_KEY,
)

# -- Neo4j graph connection ------------------------------------------------------
# WHAT: a LangChain wrapper around the Neo4j driver that also knows how to
#       describe the graph's shape (node labels, relationship types, properties)
# WHY:  the LLM has never seen our database - it needs the schema as context
#       to write valid Cypher (e.g. it must know (:Brand)-[:MAKES]->(:Product)
#       exists, and what properties Product has)
graph = Neo4jGraph(
    url=NEO4J_URI,
    username=NEO4J_USER,
    password=NEO4J_PASSWORD,
)

# WHAT: runs `CALL db.schema.visualization()`-style introspection and caches
#       the result as a text description of the graph
# WHY:  this text gets inserted into {schema} in CYPHER_PROMPT below - it's
#       how the LLM "discovers" our node labels and relationships without us
#       hardcoding them in the prompt
# LEARN: same idea as querying INFORMATION_SCHEMA.COLUMNS in SQL to let a
#        tool generate queries against tables it has never seen before
graph.refresh_schema()

# -- Custom Cypher generation prompt ----------------------------------------------
# WHAT: the instructions sent to the LLM when asking it to write a Cypher query
# WHY:  each "Rule" below encodes a domain constraint the LLM would otherwise
#       get wrong - e.g. it might invent a property name, forget LIMIT, or
#       (worst case) generate a query that modifies data
# LEARN: prompt engineering = writing instructions precise enough that an LLM
#        produces consistent, safe output - this is the "business logic" layer
#        for an AI agent, the same way validation rules are business logic in
#        a normal app
CYPHER_PROMPT = PromptTemplate(
    input_variables=["schema", "question"],
    template="""
You are an expert Neo4j Cypher query writer for the HNI GBSC office furniture product database.

Graph Schema:
{schema}

Node labels and key properties:
  - Product  : sku, name, description, price_usd, width_in, depth_in, height_in, weight_lbs, warranty_years
  - Brand    : name (HON | Allsteel | HNI | Kimball), segment
  - Category : name (Seating | Desks | Tables | Storage | Workstations | Casegoods | Acoustics | Collaboration)
  - Series   : name, brand_name
  - Finish   : color_name, material
  - Certification : name (BIFMA e3 | GREENGUARD Gold | FSC Certified | Level 2 | ANSI/BIFMA X5.1)
  - UseCase  : name (Open Plan Office | Private Office | Conference Room | Home Office | Classroom | Healthcare | Breakout Space | Reception)

Relationships:
  (Brand)-[:MAKES]->(Product)
  (Product)-[:IN_CATEGORY]->(Category)
  (Product)-[:PART_OF]->(Series)
  (Product)-[:CERTIFIED_BY]->(Certification)
  (Product)-[:AVAILABLE_IN]->(Finish)
  (Product)-[:SUITABLE_FOR]->(UseCase)

Rules:
  - ALWAYS return p.name, p.sku, p.price_usd at minimum
  - Use LIMIT 10 unless the user asks for more or fewer
  - For price filters, use p.price_usd (integer USD)
  - Match brand/category names exactly as listed above (case-sensitive)
  - Use CONTAINS for partial text search: WHERE toLower(p.name) CONTAINS 'mesh'
  - Never use CREATE, MERGE, SET, DELETE - read-only queries only
  - Return results ordered by price ASC by default unless asked otherwise

Question: {question}

Cypher query (no explanation, just the query):
""",
)

# -- QA answer prompt ----------------------------------------------------------------
# WHAT: the instructions sent to the LLM AFTER Cypher has run, to turn raw
#       rows into a natural-language answer
# WHY:  "using ONLY the product data provided" stops the LLM from inventing
#       products that aren't in our 96-item catalog (hallucination guard)
QA_PROMPT = PromptTemplate(
    input_variables=["context", "question"],
    template="""
You are a helpful HNI GBSC product advisor. Answer the user's question using ONLY
the product data provided below. Be specific about product names, SKUs, prices,
and specifications. If no products match, say so clearly and suggest refining the query.

Product data from database:
{context}

User question: {question}

Answer:
""",
)

# -- GraphCypherQAChain -----------------------------------------------------------------
# WHAT: wires together llm + graph + the two prompts above into one callable chain
# WHY:  this single object encapsulates the full NL -> Cypher -> results -> answer
#       pipeline described in the Phase 4 concept notes
# LEARN: allow_dangerous_requests=True is REQUIRED by LangChain 0.3+ because
#        this chain lets an LLM execute arbitrary-ish queries against your DB -
#        "dangerous" = if the LLM were tricked into generating a write/delete
#        query, it would actually run. Our CYPHER_PROMPT rules + read-only Neo4j
#        credentials are the mitigations; this flag is just an explicit
#        "I understand the risk" acknowledgement.
cypher_chain = GraphCypherQAChain.from_llm(
    llm=llm,
    graph=graph,
    cypher_prompt=CYPHER_PROMPT,
    qa_prompt=QA_PROMPT,
    verbose=True,
    return_intermediate_steps=True,
    allow_dangerous_requests=True,
    top_k=10,
)

# -- Vector store (semantic fallback) ----------------------------------------------------
# WHAT: the embedding model used to turn a USER QUESTION into a vector, so it
#       can be compared against the product vectors stored in Phase 3
# WHY:  must be the SAME model (text-embedding-3-small) used in embed_products.py -
#       vectors from different models live in different "spaces" and aren't comparable
embeddings = OpenAIEmbeddings(
    model="text-embedding-3-small",
    api_key=OPENAI_API_KEY,
)

# WHAT: connects to the existing 'product_embeddings' vector index created in Phase 3
# WHY:  from_existing_index() means we don't re-embed anything here - we just
#       point LangChain at the index + node label/properties already populated
vector_store = Neo4jVector.from_existing_index(
    embedding=embeddings,
    url=NEO4J_URI,
    username=NEO4J_USER,
    password=NEO4J_PASSWORD,
    index_name="product_embeddings",
    node_label="Product",
    text_node_property="embed_text",
    embedding_node_property="embedding",
)


# -- Public API ------------------------------------------------------------------------

def ask(question: str, mode: str = "auto") -> dict:
    """
    Query the HNI product knowledge graph.

    Args:
        question: Natural language product question
        mode: "cypher"  -> force GraphCypherQAChain
              "vector"  -> force semantic similarity search
              "auto"    -> try Cypher first, fall back to vector on error

    Returns:
        dict with keys:
            answer      : str - the final answer
            cypher      : str | None - generated Cypher query (if used)
            raw_results : list | None - raw graph results (if used)
            mode_used   : str - "cypher" or "vector"
    """
    if mode == "vector":
        return _vector_search(question)

    # WHAT: try the structured Cypher path first, and only fall back if it raises
    # WHY:  Cypher gives precise, filterable answers (price ranges, brand
    #       matches) - vector search is the "best effort" path for queries
    #       too vague to express as a graph pattern
    # LEARN: this try/except is a "graceful degradation" pattern - the user
    #        gets SOME answer either way, never a raw stack trace
    try:
        result = cypher_chain.invoke({"query": question})
        steps  = result.get("intermediate_steps", [])
        cypher_query = steps[0].get("query", "") if steps else ""
        raw          = steps[1].get("context", []) if len(steps) > 1 else []
        return {
            "answer":      result["result"],
            "cypher":      cypher_query,
            "raw_results": raw,
            "mode_used":   "cypher",
        }
    except Exception as e:
        if mode == "auto":
            print(f"[agent] Cypher chain failed ({e}), falling back to vector search")
            return _vector_search(question)
        raise


def _vector_search(question: str) -> dict:
    """Semantic similarity fallback using Neo4j vector index."""
    # WHAT: embeds the question, finds the 5 nearest product vectors by
    #       cosine similarity, and formats them as a numbered list
    # WHY:  no Cypher/schema involved at all - this is pure "meaning nearness"
    #       search, useful for fuzzy/descriptive questions
    # LEARN: this is the SAME embedding model + same vector index used in
    #        Phase 3, just queried instead of written to
    docs = vector_store.similarity_search(question, k=5)
    answer_lines = ["Here are the most relevant products I found:\n"]
    for i, doc in enumerate(docs, 1):
        answer_lines.append(f"{i}. {doc.page_content[:200]}...")
    return {
        "answer":      "\n".join(answer_lines),
        "cypher":      None,
        "raw_results": [d.page_content for d in docs],
        "mode_used":   "vector",
    }
