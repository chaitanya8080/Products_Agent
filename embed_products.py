"""
embed_products.py
=================
Generates OpenAI embeddings for every product and stores them in Neo4j.
Creates a vector index named 'product_embeddings' for similarity search.

Run AFTER seed_data.cypher has been loaded:
    python embed_products.py

Cost: ~96 API calls to text-embedding-3-small (fractions of a cent total)
"""

import json
import os
import time
from dotenv import load_dotenv
from neo4j import GraphDatabase
from openai import OpenAI

# WHAT: reads key=value pairs from .env into environment variables
# WHY:  lets os.getenv() below find NEO4J_PASSWORD / OPENAI_API_KEY without
#       hardcoding them in this file
# LEARN: load_dotenv() does nothing (no error) if .env is missing - that's
#        why os.getenv() always has a fallback default value too
load_dotenv()

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# WHAT: the embedding model and the size of vector it produces
# WHY:  text-embedding-3-small is cheap and fast, and 1536 is its fixed
#       output size - the Neo4j vector index must be created with this
#       exact dimension or similarity queries will fail
EMBED_MODEL    = "text-embedding-3-small"
VECTOR_DIM     = 1536
INDEX_NAME     = "product_embeddings"


def build_embed_text(product: dict) -> str:
    """
    Combine all meaningful fields into a single string for embedding.
    Richer text = better vector quality = more accurate similarity search.
    """
    # WHAT: concatenates every useful product field into one descriptive paragraph
    # WHY:  the embedding model only sees this string - if price/finishes/use
    #       cases aren't in here, a search for "Charcoal mesh chair under $600"
    #       would have nothing to match against in the vector
    # LEARN: this is "feature engineering for text" - same instinct as deciding
    #        which columns to concatenate into a single search index in SQL
    #        full-text search (e.g. CONCAT_WS for a tsvector)
    return (
        f"{product['name']}. "
        f"{product['description']}. "
        f"Brand: {product['brand']}. "
        f"Category: {product['category']}. "
        f"Series: {product['series']}. "
        f"Price: ${product['price_usd']}. "
        f"Dimensions: {product['width_in']}W x {product['depth_in']}D x {product['height_in']}H inches. "
        f"Finishes available: {', '.join(product['finishes'])}. "
        f"Certifications: {', '.join(product['certifications'])}. "
        f"Suitable for: {', '.join(product['use_cases'])}."
    )


def create_vector_index(session) -> None:
    """
    Create Neo4j vector index on Product.embedding property.
    Safe to call multiple times (IF NOT EXISTS).
    """
    # WHAT: tells Neo4j "build a searchable index over the .embedding property
    #       of every :Product node, expecting 1536-dim vectors, compared by
    #       cosine similarity"
    # WHY:  without this index, similarity_search() would have to compute
    #       distance against every product one by one (a full scan) - the
    #       index makes nearest-neighbor lookups fast
    # LEARN: this is the vector-search equivalent of CREATE INDEX in SQL -
    #        "IF NOT EXISTS" makes it idempotent, same as the constraints
    #        in seed_data.cypher
    session.run(f"""
        CREATE VECTOR INDEX {INDEX_NAME} IF NOT EXISTS
        FOR (p:Product) ON (p.embedding)
        OPTIONS {{
            indexConfig: {{
                `vector.dimensions`: {VECTOR_DIM},
                `vector.similarity_function`: 'cosine'
            }}
        }}
    """)
    print(f"  Vector index '{INDEX_NAME}' ready (dim={VECTOR_DIM}, cosine similarity)")


def embed_all_products() -> None:
    client  = OpenAI(api_key=OPENAI_API_KEY)
    driver  = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    products = json.load(open("products.json", encoding="utf-8"))

    print(f"Embedding {len(products)} products using {EMBED_MODEL}...")

    with driver.session() as session:
        create_vector_index(session)

        for i, product in enumerate(products, 1):
            embed_text = build_embed_text(product)

            # WHAT: sends the text to OpenAI's API and gets back a 1536-float vector
            # WHY:  this is the actual "translate meaning into numbers" step -
            #       everything else in this file is plumbing around this one call
            # LEARN: response.data[0] because the API supports batching multiple
            #        inputs per call - we send 1 string, so we take the first result
            response = client.embeddings.create(
                model=EMBED_MODEL,
                input=embed_text,
            )
            embedding = response.data[0].embedding  # list of 1536 floats

            # WHAT: writes the embedding (and the text it was built from) back
            #       onto the existing Product node, matched by its unique sku
            # WHY:  storing the vector ON the node (not in a separate table)
            #       means one MATCH gets you both the product's regular
            #       properties AND its embedding in a single read
            # LEARN: this is denormalization - deliberately duplicating data
            #        (embed_text overlaps with name/description/etc.) onto one
            #        node for read performance, a tradeoff you'd also weigh in SQL
            session.run(
                """
                MATCH (p:Product {sku: $sku})
                SET p.embedding  = $embedding,
                    p.embed_text = $embed_text
                """,
                sku=product["sku"],
                embedding=embedding,
                embed_text=embed_text,
            )

            print(f"  [{i:>3}/{len(products)}] {product['sku']}  {product['name'][:45]}")

            # WHAT: pauses 50ms between API calls
            # WHY:  OpenAI (and most APIs) enforce rate limits - too many
            #       requests per second triggers HTTP 429 "Too Many Requests"
            # LEARN: "rate limiting" = a server-imposed cap on requests/time;
            #       this small sleep keeps us comfortably under that cap for 96 calls
            time.sleep(0.05)

    driver.close()
    print(f"\nDone. All {len(products)} products now have vector embeddings in Neo4j.")
    print(f"Index '{INDEX_NAME}' is ready for similarity queries.")


if __name__ == "__main__":
    embed_all_products()
