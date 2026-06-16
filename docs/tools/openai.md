# OpenAI (LLM + Embeddings)

## Role in this project

Two different OpenAI capabilities are used:

1. **GPT-4o** (chat model) - generates Cypher queries from natural language,
   and phrases natural-language answers from query results (`agent.py`).
2. **`text-embedding-3-small`** (embedding model) - converts product text
   into 1536-number vectors for semantic search (`embed_products.py`,
   `agent.py`'s vector fallback).

## What is a vector embedding, in plain English?

An embedding is a list of numbers that represents the *meaning* of a piece
of text. The model reads "Breathable mesh back task chair with
synchro-tilt mechanism" and outputs something like
`[0.012, -0.034, 0.501, ...]` (1536 numbers). Texts with similar meaning
produce similar number-lists - "comfortable ergonomic office chair" lands
*near* that vector even though it shares almost no exact words.

## What does "1536 dimensions" mean?

Each embedding is a list of 1536 floating-point numbers - 1536 coordinates
in an abstract space. Every product becomes one point in that space.
Products that "mean" similar things end up as nearby points. You can't
visualize 1536 axes, but the math (distance/angle between points) works the
same as 2D/3D geometry.

## Cosine similarity

Cosine similarity measures the *angle* between two vectors, ignoring their
length - "do these two things point in the same direction in meaning-space?"
It's the standard choice for text embeddings because the *direction* of the
vector carries the meaning, not its magnitude. This is the
`vector.similarity_function: 'cosine'` setting on the Neo4j vector index.

## How is this different from SQL `LIKE '%chair%'`?

`LIKE '%chair%'` is literal substring matching - "Mesh Task Seat" wouldn't
match `%chair%` even though it *is* a chair. Vector similarity search finds
things that are *conceptually* related regardless of exact wording -
"something comfortable for long work sessions" can match a "Mesh Task
Chair" with zero word overlap.

## `build_embed_text()` - why combine all fields into one string?

The embedding model only sees the string you give it. If price, finishes,
and use cases aren't in that string, a search for "Charcoal mesh chair under
$600" has nothing to match against in the vector. This is "feature
engineering for text" - the same instinct as deciding which columns to
concatenate into a single full-text search index in SQL.

## `temperature=0` (chat model)

See [docs/tools/langchain.md](langchain.md) - `0` makes Cypher generation as
deterministic as possible.

## Rate limiting (`time.sleep(0.05)`)

APIs (including OpenAI's) cap how many requests per second you can make.
`embed_products.py` sleeps 50ms between its 96 embedding calls to stay
comfortably under that cap and avoid HTTP 429 "Too Many Requests" errors.

## Interview talking points

- "Why two different models (GPT-4o and text-embedding-3-small)?" -> chat
  models generate/understand language; embedding models are specialized,
  cheaper, and faster for producing comparable numeric representations of
  text - using a chat model for embeddings would be slower and more
  expensive for no benefit.
- "What would break if you embedded with one model and queried with
  another?" -> vectors from different models live in different "spaces" and
  aren't comparable - similarity search would return meaningless results.
