# Neo4j (Graph Database)

## Role in this project

Neo4j stores the product catalog as a **knowledge graph**: products,
brands, categories, series, certifications, finishes, and use cases as
nodes, connected by typed relationships. It also hosts a **vector index**
for semantic similarity search over product embeddings.

## Graph DB vs relational DB (SQL bridge)

In SQL, "a HON chair certified BIFMA e3" means rows in `PRODUCTS`,
`BRANDS`, `CERTIFICATIONS` joined via foreign keys
(`PRODUCTS.brand_id = BRANDS.id`). Every multi-hop question becomes more
`JOIN`s.

In Neo4j, that same fact is **physically connected**: `(Brand)-[:MAKES]->
(Product)-[:CERTIFIED_BY]->(Certification)`. Traversing relationships is a
pointer-chase, not an index join - so multi-hop queries stay fast as the
graph grows.

| SQL concept | Neo4j equivalent |
|---|---|
| Row | Node (with labels + properties) |
| Foreign key | Relationship (typed, directional, first-class) |
| `JOIN` | Pattern match / traversal (`-[:REL]->`) |
| `PRIMARY KEY` | `CREATE CONSTRAINT ... IS UNIQUE` |
| `INSERT` | `CREATE` (always adds a new row/node) |
| `INSERT ... ON CONFLICT DO NOTHING` (upsert) | `MERGE` (idempotent - create if missing, else match) |
| `CREATE INDEX` | `CREATE VECTOR INDEX` (for embeddings) |
| `SELECT COUNT(*) FROM products` | `MATCH (p:Product) RETURN count(p)` |

## This project's schema

```
(:Brand {name, headquarters, segment})
  -[:MAKES]->
(:Product {sku, name, description, price_usd, width_in, depth_in,
           height_in, weight_lbs, max_weight_lbs, warranty_years,
           embedding, embed_text})
  -[:IN_CATEGORY]->  (:Category {name})
  -[:PART_OF]->      (:Series   {name, brand_name})
  -[:CERTIFIED_BY]-> (:Certification {name, standard, year})
  -[:AVAILABLE_IN]-> (:Finish   {color_name, material, hex_code})
  -[:SUITABLE_FOR]-> (:UseCase  {name, space_type})
```

96 Product nodes (4 brands x 8 categories x 3 products), each connected to
1 Brand, 1 Category, 1 Series, 1-3 Certifications, 2-5 Finishes, and 1-3
UseCases.

## Key Cypher patterns used

```cypher
// constraint = like PRIMARY KEY, idempotent thanks to IF NOT EXISTS
CREATE CONSTRAINT product_sku IF NOT EXISTS
FOR (p:Product) REQUIRE p.sku IS UNIQUE;

// MERGE = upsert: create if missing, otherwise match the existing node
MERGE (p:Product {sku: 'HO-SEA-1000'}) SET p.name = '...', p.price_usd = 1738;

// relationship creation: MATCH both ends, MERGE the edge between them
MATCH (b:Brand {name:'HON'}), (p:Product {sku:'HO-SEA-1000'})
MERGE (b)-[:MAKES]->(p);

// vector index for similarity search (created by embed_products.py)
CREATE VECTOR INDEX product_embeddings IF NOT EXISTS
FOR (p:Product) ON (p.embedding)
OPTIONS { indexConfig: {
  `vector.dimensions`: 1536,
  `vector.similarity_function`: 'cosine'
}};
```

## "Orphan node" - a graph data-quality concept

An orphan node exists but is missing a relationship it should always have -
e.g. a `Product` with no `(:Brand)-[:MAKES]->` pointing to it. This is the
graph equivalent of a row with a `NULL` foreign key when the business rule
says that column is required. `tests/test_neo4j_data.py::TestRelationshipIntegrity`
checks for these directly.

## Interview talking points

- "When would you reach for a graph DB over a relational DB?" -> when the
  *relationships themselves* are central to the queries you run (multi-hop
  "find X connected to Y connected to Z" patterns), not just storage of
  tabular facts.
- "What does `MERGE` give you that `CREATE` doesn't?" -> idempotency - safe
  to re-run a load script without creating duplicates.
