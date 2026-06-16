# LangChain

## Role in this project

LangChain orchestrates the multi-step "ask an LLM, use its output, ask the
LLM again" pipeline that turns a natural-language question into a Cypher
query, runs it against Neo4j, and turns the results back into a
natural-language answer. It's the core of `agent.py`.

## Why not just call the OpenAI API directly?

Without LangChain you'd hand-write the glue: build a prompt asking GPT to
write Cypher -> call OpenAI -> extract the Cypher text -> run it against
Neo4j -> build a second prompt with the results -> call OpenAI again ->
return the final text. `GraphCypherQAChain` packages that entire pattern
into one configurable object.

## What is a "chain"?

A chain is a pipeline: the output of step 1 becomes the input of step 2,
and so on. Think of it like a SQL view built on top of another view - each
layer transforms the previous layer's output, and you can swap one layer
(e.g. the LLM, or the prompt) without rewriting the others.

## `GraphCypherQAChain`, step by step

1. Take the user's question + the graph's schema (node labels, relationship
   types - obtained via `graph.refresh_schema()`).
2. Send both to the LLM with `CYPHER_PROMPT`: "write a Cypher query that
   answers this question."
3. Run the generated Cypher against Neo4j.
4. Send the raw result rows + the original question to the LLM again with
   `QA_PROMPT`: "phrase a helpful answer from this data."
5. Return the final answer (plus, with `return_intermediate_steps=True`, the
   generated Cypher and raw rows).

## `PromptTemplate` - why customize it?

The default prompt doesn't know *this* schema's quirks. Our `CYPHER_PROMPT`
encodes domain rules the LLM would otherwise get wrong:

- Brand/category names are case-sensitive and must match exactly
  (`'HON'`, `'Seating'`, ...).
- Always `RETURN p.name, p.sku, p.price_usd` at minimum.
- Default to `LIMIT 10` and `ORDER BY p.price_usd ASC`.
- **Never** generate `CREATE`/`MERGE`/`SET`/`DELETE` - read-only only.

This is the "business logic" layer for an AI agent - the same role
validation rules play in a normal application.

## `temperature=0`

Temperature controls randomness in the LLM's output. `0` means "always pick
the most likely token" - as deterministic as possible. For *generating
queries* (which must be syntactically valid Cypher), we want the same
question to reliably produce the same query every time - creativity here is
a liability, not a feature.

## `allow_dangerous_requests=True`

Required by LangChain 0.3+ for `GraphCypherQAChain` because it lets an LLM
execute LLM-generated queries against your database. "Dangerous" = if the
LLM were tricked into generating a write/delete query, it would actually
run. The mitigations are the `CYPHER_PROMPT` rules (no write keywords) and
ideally a read-only Neo4j user; this flag is an explicit
"I understand the risk" acknowledgement, not a safety mechanism itself.

## Vector store fallback (`Neo4jVector`)

If `GraphCypherQAChain` raises an exception (invalid Cypher, etc.), `ask()`
falls back to embedding the *question* and finding the nearest product
vectors via `vector_store.similarity_search()`. No schema or Cypher involved
- pure "meaning nearness" search, useful for vague/descriptive questions like
"something comfortable for long work sessions".

## Interview talking points

- "How do you prevent an LLM-powered agent from running destructive
  queries?" -> prompt-level rules forbidding write keywords, a test
  (`test_cypher_no_write_operations`) that scans generated Cypher for
  `CREATE`/`MERGE`/`SET`/`DELETE`/`REMOVE`, and ideally a read-only DB user.
- "What happens when the LLM generates bad Cypher?" -> the chain raises, and
  `ask()` catches it and falls back to vector similarity search.
