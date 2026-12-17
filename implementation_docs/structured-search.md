# Structured search: finding documents and entities by pattern 🚧

A planning document. **Steps 1 to 5 of the plan are done** (see [step 1](#step-1-built), [2](#step-2-built), [3](#step-3-built), [4](#step-4-built) and [step 5](#step-5-measured)); the interface (6) is the search form of a list, [search-form.md](search-form.md) (built 2026-11-02). It is a design for one endpoint that finds **documents and entities** by a pattern written as JSON: "a `Letter` whose `sender` is this person and whose `date` is after 1500, and which mentions a `Place` somewhere". The decisions made so far are at the end; the rest is a recommendation.

What exists today: `list` (by class, label text, and `deep_search`, which regex-searches the text index and resolves hits to head documents) and [autocomplete](autocomplete.md) (entities by label). Neither can say "where *this field* has *that value*".

## What it has to express

From the requirements, for a **document**:

1. a field contains an entity (`sender` is Smith);
2. *any* field contains an entity;
3. a literal field compares to a value (`==`, and `>`/`<` for numbers and dates);
4. a field holds a sub-document that itself matches a pattern (the explicit relation);
5. a sub-document of some type occurs *somewhere* inside the document (not under a named field), and itself matches a pattern.

For an **entity** the same, plus **reverse relations**: the documents (or other entities) that point at it, and relations to other entities, in either direction.

The common shape is a pattern of nodes and edges, each node with a type and conditions: graph pattern matching, written as a JSON tree. Your reading ("like creating a document, with the pinned fields filled in, then queried") is right, and I think it is the best basis. The query for a sub-document *is* the shape of its `Create` model, with each value replaced by a condition.

## Recommendation in short

- **One endpoint**, `POST /api/search` (a body, since a pattern can be large; `GET /api/autocomplete` stays as it is for typing). `search` becomes a reserved model name.
- **The pattern mirrors the document**: a node is `{"type": ..., "where": {field: condition, ...}}`, and a relation field's condition is itself a node pattern, nested as deep as needed. This is what lets the interface reuse the create form (each field gets an operator beside it), and what keeps the JSON readable.
- **One generic, recursive `Match` model**, validated against the models' metadata when the query is compiled (does the field exist on that type; does the operator fit the field's type; is the type an entity or document). Not a generated `Query` model per class: it would double the generated models (five already), and the checks that matter (field and operator against type) need the metadata anyway. The interface gets the fields and operators from `export_models()`, as it does for forms. Revisit if OpenAPI-level typing of queries is wanted.
- **The result is a list of head documents or entities** (best match first, paged, with a total, like `list`), not the matched sub-node. The unit someone opens is the head document. Which sub-node matched can be returned later ("why did this match", for highlighting).
- **Compiled to one parameterised Cypher query** in `pangloss-memgraph`, as `list` and autocomplete are. Field names and types are taken from the models' metadata (never from the request string), and every value is a parameter.

## The JSON

```json
{
  "type": "Letter",
  "where": {
    "sender":   {"is": "0194…"},
    "date":     {"gt": "1500-01-01"},
    "title":    {"contains": "plague"},
    "addressee": {"type": "Person", "where": {"label": {"contains": "smith"}}},
    "$any":     {"is": "0195…"},
    "$somewhere": [
      {"type": "Place", "where": {"label": {"contains": "venice"}}}
    ],
    "$not": {"status": {"eq": "draft"}}
  },
  "page": 1, "page_size": 25
}
```

In Python a pattern can also be written with the `Where` that each model has (`Letter.Where(title=Text(contains=
"plague"), sender=Rel(is_=smith))`; see [Typed search patterns](search-where-implementation.md) and the
[guide](../guide/search/README.md)). It is made into this JSON, and checked by the same `check_match`. The
interface has the same types in TypeScript, made from the models with the rest of its generated module:
`SearchOf<"Letter">`, whose `where` is a `LetterWhere`.

### Conditions on a field

| Field is | Condition | Meaning |
|----------|-----------|---------|
| literal (`str`) | `eq`, `ne`, `contains`, `starts_with`, `in: [...]`, `exists: bool` | text is compared case-insensitively for `contains` and `starts_with` |
| literal (`int`, `float`, `date`, `datetime`) | `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `between: [a, b]`, `in`, `exists` | |
| `bool`, `Enum` | `eq`, `ne`, `in`, `exists` | an enum is stored as its value, so it is compared as that |
| `Decimal` | as for numbers | stored as a string, which Cypher cannot compare numerically ([relations](relations.md#literal-fields)), so both sides are converted in the query (decided, see the end) |
| literal list | `contains: value`, `contains_any`, `contains_all`, `exists` | |
| annotated value | the conditions of its value type, applied to `.value`; `certainty` can be named | |
| relation to an entity | `{"is": id}`, `{"is_any": [ids]}`, or a node pattern (`{"type": "Person", "where": {...}}`) | an `id` that is a URL is resolved as elsewhere |
| relation to a document | a node pattern, or `{"exists": true}` | |
| `Cites` field (a citation of a document) | `{"is": id}`, `{"is_any": [ids]}` | the id of the **document cited** (the citation is a node of the citing document, `PGCitation` or `PGUnprotectedCitation`, whose `target_id` is the id), through wrappers and in `$any` and `$mentions` too; the citation node's own id still finds it. ✅ 2026-12-10, `conformance/test_search_citations_live.py`. A node pattern whose `type` is a class the field cites (`{"type": "Statement", "where": {...}}`) is of **the document cited** (✅ 2026-12-15); one with no `type`, or of a citation class (`{"type": "PGCitation", "where": {"target_id": {"eq": id}}}`), is of the citation node. A cited basis (`PGCitedBasis`) is found by what was chosen, its `via_id`, as a citation by its `target_id`. **Only what can be seen is found through a citation** (✅ 2026-12-15): a citation of a deleted document never matches (undeleted, it does again), and one of a document that is not published (or of a part of one) only for a reader who may see unpublished items (`$see_unpublished`); for `is`/`is_any` and patterns alike, in both compilers, and criteria agree. The query: on Memgraph the test of the node reached is `id IN $ids OR (type = $c AND target_id IN $ids AND EXISTS { MATCH (d:PGIndexableNode {id: t.target_id}) WHERE [pattern] AND head_shown(d) })` for each citation class, `head_shown` being "d is a head that is shown, or the head whose id is its `head_node_id` is" (a seek by id: walking up the edges to the head, Memgraph planned a scan of every head node); on Neo4j the subquery before the `MATCH` is a `UNION` of the seek by id and a seek of each citation class's `target_id` index, with the same test of what it names (`NodeIndexSeek` on the citation, then seeks by id; a pattern of the document cited starts from a label scan of the citation class). Seen by `EXPLAIN`/`PROFILE` on the test databases; not measured at size. `conformance/test_search_citations_live.py` |
| relation, to match the empty list | `{"exists": false}` | |

Several keys in one `where` are all required (AND). `$all` and `$any_of` (a list of `where` maps) combine; `$not` negates one. Several values for one field are `in`/`is_any`, or `$any_of`.

### Whole-node conditions

| Key | Meaning |
|-----|---------|
| `$any` | The condition applies to **any field of this node**: for a relation condition (`is`), any relation field of the node points at it; for text (`contains`), any text field contains it. Not a recursive search of the document |
| `$somewhere` | A list of node patterns, each of which must occur **anywhere in this document's tree** (below the node it is written on). Uses `head_node_id`, which every non-head node carries, so no variable-length path is needed |
| `$incoming` | Reverse relations (below) |
| `$spaces` | The node sits inside all of these semantic spaces (`["Negative"]`): `meta.semantic_spaces` is already on every node inside a space |
| `$id`, `label`, `$created_by`, … | The properties every node has, as ordinary fields (`label` is a field already) |

In Python the keys are also `SearchKey` (`pangloss_models.search`), a `StrEnum`: `{SearchKey.ANY_OF: [...]}` is
`{"$any_of": [...]}`. The interface has them as the TypeScript type `SearchKey` (`interface-core/src/api/types.ts`),
and a test checks that the two have the same keys.

The difference between `$any` ("a field of this node") and `$somewhere` ("a node of this type below this one") matters and should stay explicit. A third thing people mean by "any field contains Smith" is "Smith appears anywhere in the document", which is `$somewhere` with a pattern of `{"is": id}`; this is worth a short form (`$mentions: id`).

### Reverse relations

An entity (or a document) is matched by what points at it:

```json
{
  "type": "Person",
  "where": {"label": {"contains": "smith"}},
  "$incoming": [
    {"field": "sender", "from": {"type": "Letter", "where": {"date": {"lt": "1600-01-01"}}}}
  ]
}
```

`field` is the relation's name on the source (the model knows its reverse name, `ModelFields.incoming_fields`); it may be left out to mean "any field". The edge pair stored for each relation (`reverse: true` on the second) means a reverse match is an ordinary match on the reverse edge. An entity can be reached from documents through a path (a `Letter` mentions a `Statement` that is about the person); the first version matches **direct** relations only, and "any depth" is `$somewhere` from the document's side.

Edges with properties (`ViaEdge`) can be given conditions the same way, under `"via": {...}` on the relation condition.
(As built: the values of an edge are asked by `edge`, and `via` is something else, the places of a relation's way in
order: [below](#the-way-in-order-via-built-2026-11-20).)

### Wrappers

Semantic spaces, conjunctions and reified relations sit between a field and its target as nodes of their own. A relation condition should see **through** them by default (`has_statement` matches a statement inside `Negative[...]`), with `$spaces` to ask about the wrapper and an option to match them exactly. The queries need to know the wrapper types from the field's annotation; this is the part of the compiler I expect to be fiddliest, and it has not been looked into in the code yet.

## Where the work is done

| Layer | Module | Role |
|-------|--------|------|
| Models | `pangloss_models/search/` | The `Match` model (`type`, `where`, `$` keys); `check_match(model, match)`, which walks the pattern against `_meta.fields` and `incoming_fields` and raises a `PanglossSearchError` naming the field and what is wrong; reuses `resolve_entity_types` and `smallest_types` from autocomplete |
| Memgraph (since 2026-11-01 the kit's, for both backends) | `pangloss_cypher/search_query.py`, `read_functions.search` | Compile a checked `Match` to Cypher and run it (`read_transaction`), returning the same page shape as `list` |
| API | `routes/search.py` | `POST /api/search`, validation errors as 422, the limits below |
| SDK | `protocol.search`, both flavours | One request; bound as `Document.search(match)` / `Entity.search(match)` (the class gives the root `type`) |
| Interface | `SearchPanel`, `schema/searchForm.ts` | The search form of a list: each field with an operator; serialises to this JSON ([search-form.md](search-form.md)) |

### How a pattern becomes Cypher

Each node pattern becomes a `MATCH` on labels (the class, so subclasses come with it; reduced as autocomplete does), then conditions in `WHERE`. A relation to a pattern becomes a `MATCH (a)-[:field]->(b)` with `b`'s conditions; `exists`/`not` use pattern predicates or `EXISTS { ... }` subqueries (check what Memgraph supports before relying on it). `$somewhere` is `MATCH (n {head_node_id: a.id})` with the sub-pattern; `$any` is `(a)-[r]->(b) WHERE NOT r.reverse` over the relation names the model has. Results are `DISTINCT` head ids, then ordered, counted and paged as in the existing list query (and, as in autocomplete, **collected as maps**, not as nodes).

Order: a search has no text rank to speak of, so default to the same order as `list` (by `label`), with an optional `order_by` on a literal field of the root type. If the pattern has a `label` text condition, the text index score could be used.

## Limits and safety

- It is a read, open to everyone like `list` (to be reconsidered with permissions: documents may later be hidden).
- Nothing from the request reaches Cypher as text: types, fields, reverse names and operators are checked against the models and come from the metadata; values are parameters. That includes the text of `contains` (no regular expression is built from it: use `CONTAINS`/`STARTS WITH` on lower-cased values, or the text index's word search).
- The cost of a pattern is bounded: a maximum depth of nesting, a maximum number of node patterns, a maximum page size, a query timeout. `$somewhere` and `$any` are the expensive ones, and each is only allowed with a type on the root so that the search starts from a label. Exact numbers should come from measuring.
- Speed: `label` text is on the text index; **no other literal is indexed**. A search on `Letter.date` scans the `Letter` nodes, which is fine for thousands and has to be measured on the 600,000-node data ([large data](large-data.md)). The likely help is label+property indexes on chosen fields (set in the model, created by `initialise_database`), and, for "any text field contains", the text index over all text fields that [autocomplete](autocomplete.md#to-do-later) also wants. Each index costs a commit, so these are chosen, not blanket.

## What this does not do (on purpose, for now)

- **Variables across branches** ("a person who is both the sender and a witness"). A tree cannot say the same node appears twice; this needs named nodes (`"as": "p"`, and `{"same_as": "p"}`). It can be added without changing the tree form.
- **Paths of unknown length** between entities (family trees, "within three steps"). Not a document-search problem; separate.
- **Aggregates and group-by** (counts per year).
- **Full text over every field**: waits for the text index.
- **Saved searches**, and a text syntax for the pattern.
- **Oxygen XML**: as for autocomplete, a different answer for the same function, later.
- **Derived data and "descriptions"** ([notes](../notes/descriptions-and-assertions.md)): a stored description is a structured pattern, so this format may well be what is stored. Keep the `Match` model free of anything tied to one request (paging, ordering are around it, not in it) so it can be.

## Plan, in steps that each work alone

1. **One class, literals and entity references.** `Match` model and `check_match`; compile `type` + `where` of literal conditions and `is`/`is_any` on entity relations; the route, `Document.search`/`Entity.search` over Memgraph and the SDK. Tests per operator and per literal type; one live HTTP test.
2. **Nested patterns and combinators.** A relation to a node pattern (entity or document), `$all`, `$any_of`, `$not`, `exists`.
3. **`$any`, `$somewhere`, `$mentions`, `$spaces`, and seeing through wrappers.**
4. **Reverse relations**, so entities can be searched by what refers to them; `via` conditions on edges.
5. **Measure on 600,000 nodes**; add the chosen indexes and the limits.
6. **The interface**: the form in search mode, and the translation of its operators.

## Decisions

Made by the user, 2026-10-27:

1. **Result unit: head documents only.** The matched sub-node is not returned (a "why it matched" could be added later). As built (2026-11-07): a search for a document class that can never be a document of its own (`create_directly=False` for it and every class below it) is refused with a 422 that names the fields that hold it and shows the `$somewhere` search to make instead (`resolve_search_type`, `can_be_a_head`, `holders_of` in `pangloss_models/search.py`); before, it answered `count: 0` with no word of why. The interface's list page does not offer the search form for such a class. As built (2026-11-10): the refusal is only for the class **searched**: a pattern inside a search (what a relation points at, `$somewhere`, the source of `$incoming`) may be of such a class, which is how one is found (it was refused with the same message, the search form's nested forms with it). The type of a nested pattern may also be a class above the relation's types (an abstract `Statement`, of which the relation names the concrete classes), and `$incoming` from an abstract class uses the relations of the classes below it.

**What a relation points at, by type** (2026-11-10): `POST /api/search/types` `{"type", "field", "where", "parts"}` answers `{"types": {"Transfer": 12, ...}}`, the concrete types that the relation of the nodes that fit `where` points at (through wrappers), each with how many of the nodes point at one; `parts: true` is of every node of the class the reader sees, parts of documents too. It is `operations.field_types` (not bound to the models, as `get_incoming` is not), and the search form uses it to offer only the types there are. What the reader may not see is not counted: an unpublished document, and what is inside one, for someone not logged in (conformance `test_unpublished_documents_are_seen_only_by_those_who_may`). Not measured on a large database: it looks at every node of the class that fits, as a search does.
2. **A generic `Match` model**, validated against the metadata. A generated `Query` model per class is not made; revisit only if typing of queries in OpenAPI is wanted.
3. **`Decimal` comparisons are converted in the query**: `gt`, `gte`, `lt`, `lte`, `between` are allowed on a `Decimal`, and the stored string and the given value are both converted (`toFloat`) for the comparison only. Nothing stored changes. A float has about 15 significant digits, so two values that differ beyond that compare as equal; that is acceptable for a search and is to be stated in the user docs. `eq`, `ne` and `in` are compared the same way (not on the string, which would make `1.1` differ from a stored `1.10`).
4. **`$any` over relations and `label` first.** Text in every other field waits for the all-text-fields index. A condition such as `Person.label contains "smith"` stays available as a nested pattern, but the **normal path is that the form's entity field has an autocomplete** ([autocomplete](autocomplete.md)), so the user picks the actual entity and the query is `{"is": id}`. That is the case to make cheap and fast; the label pattern is the fallback for when no particular entity is meant ("any Smith").
5. **Variables across branches: later** (`"as"`/`same_as` can be added without changing the tree).
6. **The `$` prefix** for the special keys is kept.

Next: step 1 of the plan.

## Step 1: built

`POST /api/search` with `{"type", "where", "page", "page_size"}`; `Document.search(Match)` and `Entity.search(Match)` (database and SDK); the answer is a page of reference views, as for `list`. Code: `pangloss_models/search.py` (`Match`, `Condition`, `SearchRequest`, `check_match`), `build_search_query.py` and `search` in the Memgraph `exposed_functions`, `routes/search.py`, `protocol.search`.

- **Fields:** `str`, `int`, `float`, `bool`, `Decimal`, `date`, `datetime`, enums, lists of these, and `label` (which every node has), with the operators in the table above. `TypedDict` and annotated-value fields are refused ("cannot be searched yet"), as are `$` keys and relations through a semantic space, a conjunction or a reified relation.
- **Relations:** `is` and `is_any` take entity (or document) **ids**, on the direct edge. A URL in place of an id is not resolved yet.
- **Root:** documents are matched on their head node; entities by their class and subclasses. What is deleted is not found. Order: by label, then id.
- **`ne` also finds the nodes that have no value** ("not draft" includes those without a status).
- **`exists`** is for a literal or a list being present or absent (not yet for a relation); text operators are case-insensitive for `contains` and `starts_with`, not for `eq` and `in`.
- **A field of a subclass** cannot be named when the search is of the parent class (the field is checked against the class searched).
- **Limits so far:** at most 20 fields in a pattern, 100 values in a list, a page of at most 100 (25 by default). No timeout yet.
- **Not measured** on the 600,000-node data. Nothing but `label` is indexed.

## Step 2: built

Nested patterns, the combinators, and `exists` on relations.

- **A relation's condition may be a pattern** for what it points at: `{"type": "Person", "where": {...}}`, **nested as deep as the data goes** (a document can be nested without limit, and an entity is reached through many relations); what is limited is the size of the search: at most 50 such patterns and 500 conditions in all, and the JSON read to 50 levels (so that a hostile body cannot make the reading recurse without end). A pattern nine sections down is one pattern for each. `type` may be a subclass of what the relation allows (`Poet` for a `Person` field); left out, it is the class the relation allows if that is only one (the options are reduced to the classes none of the others is a parent of), otherwise it is needed. A pattern can be given together with `is`/`is_any`/`exists`; all have to hold. The target can be an entity or a document; a deleted entity is not matched by a pattern.
- **One pattern is about one thing.** `{"attachments": {"where": {"size": {"gt": 10}, "name": {"eq": "map"}}}}` needs an attachment that is both. To need two different things, use `$all` with two conditions on the field.
- **`$all`** (a list of `where`s, all of which hold), **`$any_of`** (a list of `where`s, at least one of which holds) and **`$not`** (a `where`, which does not hold as a whole) can be used anywhere a `where` can, and inside one another. `$all` is what allows two conditions on the *same* field (a JSON object cannot have a key twice).
- **`$not` includes what has no value**, as `ne` does: `{"$not": {"pages": {"gt": 4}}}` finds nodes with fewer than 5 pages and nodes without pages.
- **`exists`** now works on a relation (has any / has none).
- **Compiled** with an `EXISTS { MATCH ... }` subquery per relation (checked to work in Memgraph, nested, under `NOT` and `OR`), replacing the `MATCH` + `DISTINCT` of step 1.
- Any other `$` key is refused when the pattern is read (a validation error / 422). Using the model in Python, that is a `ValidationError`; everything else is a `PanglossSearchError`.
- Error messages for a nested pattern name the whole path (`sender.born.gt: ...`).
- **Not measured** for speed; a pattern that begins at a relation's end (`EXISTS` per candidate node) may be slow on the big data. See the plan, step 5.

## Step 3: built

`$any`, `$somewhere`, `$mentions`, `$spaces`, and relations that see through semantic spaces, conjunctions and reified relations.

**How wrappers are stored** (looked at in the graph): a field typed `list[Person | Negative[Person]]` has an edge to a `Negative` node (labels: its name and `SemanticSpace`; no `label`), which has a `contents` edge to the person. A conjunction has its slots (`cause`, `result`) as edges, a reified relation its `target`, and wrappers can be inside one another. The labels `SemanticSpace`, `Conjunction`, `ReifiedRelation` and `ReifiedRelationDocument` are on all such nodes.

- **A relation sees through wrappers, to any depth.** `about: {"is": id}` finds the id whether the field points at it directly or through any number of wrappers; `type` for a pattern is one of the classes at the end (`Person` for the field above), and `exists` is just the edge. A field with no wrapper in its type is compiled as before (one `EXISTS`), so it costs nothing extra.
- **`through: ["Negative", ...]`** on a relation condition: the path to what it points at must pass through *all* of these wrappers (any semantic space, conjunction or reified relation, by its class name). Alone, it means "has a relation, and through these". It is refused for a relation that has no wrapper in its type.
- **`$spaces: ["Negative", "Hypothetical"]`** is of the node: it is inside all of these spaces. Only for a pattern for a *document* that a relation points at (a head document is never inside a space; an entity is not part of a document). It uses `meta.semantic_spaces`. For the *entity* in a space, use `through` on the relation that reaches it.
- **`$somewhere: [pattern, ...]`** (a list of `{"type": ..., "where": ...}`, each of which must occur): a document of that type anywhere in the document searched, at any depth (the nodes of a document all carry the id of their head). Only on the root of a search of documents; the type must be a document type.
- **`$mentions: condition`**: the condition (`is`, `is_any`, a pattern, `through`) holds for a relation of the document's head or of any node in it. This is "Smith appears anywhere in the document". Only on the root of a search of documents.
- **`$any: condition`**: the same, for a relation of this node only (not the rest of the document); usable at any level (`type` is needed for a pattern, as there is no field to say it). `contains` and `starts_with` are of this node's `label` (the text of the other fields is not indexed).
- **The edges followed** for `$any` and `$mentions` are all the outgoing relation edges to nodes of the model (not the reverse edges, nor the URL nodes). Only the field the condition names is followed for a named field.

**A Memgraph fault found on the way:** inside an `EXISTS`, a node found only by `WHERE m.head_node_id = n.id` (a test of one node against another's property) stops the query with "Expected to generate all filters". Putting the id in the pattern, `(m:Label {head_node_id: n.id})`, worked, but is not what the compiler does now (see step 5: it scanned every node). (Memgraph 3.15.0, 2026-12-17: the smallest case of it, `MATCH (n:H) WHERE EXISTS { MATCH (m:M)-[:x]->(:Y) WHERE m.head_node_id = n.id } RETURN count(n)`, gives the right count with no error; the query it was found with was not kept, so whether 3.15.0 mends that one is not known. The compiler no longer writes it either way.)

**Speed:** this compilation of `$somewhere` and `$mentions` (and of `$incoming`) was too slow, and was changed in step 5: see [step 5](#step-5-measured).

**Not done:** a condition on the *kind* of wrapper that a pattern's own node is (only `through` and `$spaces`); `$somewhere` inside a nested pattern. (Wrappers by their own fields, which was here: done as a step of `through`, [below](#the-way-of-a-relation-edge-models-and-what-is-asked-of-a-wrapper-built-2026-11-17).)

### The way of a relation: edge models, and what is asked of a wrapper (built 2026-11-17)

Built for the rules of `pangloss-derived` ([derived-edges-and-documents.md](derived-edges-and-documents.md), D8: "through an identification only when its probability is at least 60 per cent"), but part of search, for anyone.

```json
{"type": "Transfer", "where": {"given_by": {
  "is": "0194…",
  "through": [{"type": "WeightedAlternative", "edge": {"type": "Likelihood", "where": {"percent": {"gte": 60}}}}]
}}}
```

- **`edge`** on a relation condition: what the edge that **reaches** what the relation points at has to be, as `{"type": <an edge model>, "where": {...}}`, the `where` of the fields of that edge model (`ViaEdge[Person, Certainty]`). It is the last edge of the relation whichever node it leaves: the field's own edge for a direct relation, the edge out of the last wrapper otherwise (the `percent` of a `WeightedAlternative`), never the edge into a wrapper inside another (fixed 2026-11-19: `exists` with an edge counted it). Alone, it means "has a relation by such an edge"; with `exists: false`, "has none". The edge model must be one the relation can have: its own, or one of a relation of a wrapper on the way.
  Since 2026-11-20 that is the edge models of the relation's own type only: an edge model that another field's use of
  the same generic wrapper has (`EdgeA[ViaEdge[Person, Certainty]]` beside `EdgeA[EdgeB[Person]]`) is refused ("an
  edge of this relation is never a Certainty"), where it was accepted and found nothing.
- **A step of `through`** is the name of a wrapper, as before, or `{"type": <the wrapper>, "where": {...}, "edge": {...}}`: a wrapper of that class is on the way, **its own values** fit `where` (the `identified_by` of an `Identification`), and **the edge that leaves it** towards what the relation points at fits `edge`. Several steps each have to be met by a wrapper of the path (not in order). The edge model of a step must be one of a relation of that wrapper class.
- **Values, and a wrapper's own relations by which they are**: a `where` of an edge or of a wrapper takes the fields of one value and lists of them, with the operators of their kinds, and `$all`, `$any_of`, `$not`. A wrapper's `where` also takes **its own relations** (2026-11-20: `InRole.role: RoleType`, "in the role of baker") by `is`, `is_any` and `exists`: not by a pattern, `through`, `edge` or `via` ("a relation of a wrapper is tested here by 'is', 'is_any' and 'exists' only"). What a wrapper **holds** (`target`, `contents`, a conjunction's slots: a field typed by a type variable, `held_field_names`) is not tested here: what the relation points at is the condition's own business.

  ```json
  {"role": {"is": "0194…", "through": [{"type": "InRole", "where": {"role": {"is": "0195…"}}}]}}
  ```
- **An edge says which edge model it is of** (✅ 2026-11-20: `pg_edge_model`, the name of the class, on both edges of a relation that has one; [models.md](models.md), "Edge models"). A condition by an edge model is of the edges of that edge model, or of one below it (`class Strong(Certainty)`), and of no other: two edge models with fields of the same names are told apart (`who: list[ViaEdge[Person, Certainty] | ViaEdge[Place, Likelihood]]`: `Certainty` with `value >= 8` does not find the edge to a place), and "has no `note`" (`exists: false`, `ne`, `$not`) holds only of edges of that edge model, not of an edge of another, or of none. `{"type": "Certainty", "where": {}}` asks only that the edge is a `Certainty`. Before, the conditions were tested on the properties alone. A database written before needs `pangloss migrate` (the backends ship `RecordEdgeModels`): until then its edges are of no edge model, and such a condition finds nothing.
- **A wrapper named is that class or one below it** (✅ 2026-11-20). A node of a wrapper has the label of its own class, not of the wrapper its class is a kind of (`class Reading[T](Identification[T])`), so a name in `through`, a step and an item of `via` are looked for by the names of the class and of those below it (`search.wrapper_labels`), as `exclude_wrappers` always did. Before, `through: ["Identification"]` did not find a `Reading`.
- `$any` and `$mentions` take both (`edge` of any edge model). `$incoming` takes names in `through` only (and `via`, [below](#the-way-in-order-via-built-2026-11-20), which asks what a step or an edge would).
- **In Cypher**: a step is `any(i IN range(1, size(nodes(p)) - 2) WHERE …)` over the wrappers of the path, the node and its edge onwards each named by a list of one (`any(nd IN [nodes(p)[i]] WHERE …)`), so that the compiler tests them as it tests any node. Neo4j's paths are written from the target, so its edge onwards is `relationships(p)[i - 1]` (`Compiler.step_at(..., backwards=True)`). A step that asks a wrapper's own relation is named by `UNWIND` in a subquery instead (`Compiler.step_with_relations`), because of a Memgraph fault ([Memgraph](memgraph.md#known-rough-edges)): `EXISTS { UNWIND range(1, size(nodes(p)) - 2) AS i WITH nodes(p)[i] AS nd, relationships(p)[i] AS ed WHERE … RETURN 1 AS found }`. Every other step keeps the list predicate.
- **A fault of the wrapper paths found by its tests, and fixed:** the path through wrappers followed any edge to a wrapper, the *reverse* edges too. From a wrapper inside another (an `Identification` in an alternative) it went back up to the outer one, and on to what is beside it: "Jane, through an `Identification`" found a document where only Kate was identified and Jane was the other alternative. `through_wrappers` now follows forward edges only, on both backends.
- In the body of a rule, a field of either `where` can be a variable (`{"$var": "p"}`): see [derived.md](derived.md). A wrapper's own relation in a step is refused there ("a relation of a wrapper is not tested in the body of a rule yet": a rule's compiler names the wrapper in a list predicate, the form Memgraph gets wrong).
- Conformance: `test_search_edges_live.py` (both backends, the API and the SDK); a wrapper's own relations in `test_relation_steps_live.py`. Not measured on a large database: a step is tested on each path the relation finds, so it should cost what `through` by name costs, but that is a guess. (The `via` that says the same was measured: [below](#the-way-in-order-via-built-2026-11-20).)
- **Not done:** the search form does not offer `edge` or a step with conditions (it offers the same of an edge by `via`, 2026-12-16: [the search form](search-form.md)); steps with a `where` or an `edge` in `$incoming`'s `through` (use `via`); a wrapper's own relation by a pattern (what it points at is given only by id).

### The way in order: `via` (built 2026-11-20)

✅ One condition on any place of a relation's way, whether its values are stored on an edge (an edge model) or on a
node (a wrapper), in the order the annotation nests them. Plan and measurements:
[relation-steps-plan.md](relation-steps-plan.md); the worked examples are the conformance tests,
`test_relation_steps_live.py` (both backends, the API and the SDK).

```json
{"type": "Doc", "where": {"person_involved": {"is": "0194…", "via": [
  {"type": "Certainty", "where": {"value": {"gte": 8}}},
  {"type": "InRole", "where": {"role": {"is": "0195…"}}}
]}}}
```

for `person_involved: list[ViaEdge[InRole[Person], Certainty]]`: John, by a field edge with a certainty of 8 or more,
into an `InRole` whose role is the baker.

- **The way** of a relation is `node -e0-> w1 -e1-> … wk -ek-> target`: the field's own edge, the wrappers, and the
  edge out of each. A relation with no wrapper is the one edge `e0`.
- **An item** is `{"type", "where"}`. An **edge model** is met by an edge of the way whose properties fit `where`;
  `where` may be left out: the item is then met by any edge of that edge model (an edge says which it is of). A **wrapper** (reified relation, semantic space, conjunction) is met by a wrapper of the way of that
  class or one below it that fits `where`; `where` may be left out (a place in the order), and takes what a `through`
  step's does: its own values, and its own relations by `is`, `is_any`, `exists`, not what it holds.
- **In order.** Each item is met by a different place of the way, in the order given; other places may lie between.
  Edges and wrappers are one sequence: on `edge_in: list[ViaEdge[EdgeA[Person], Certainty]]`, `[Certainty…, EdgeA…]`
  finds the document and `[EdgeA…, Certainty…]` does not (the certainty is on the edge *into* the wrapper); on
  `both: list[ViaEdge[EdgeA[ViaEdge[Person, Certainty]], Certainty]]`, `[{"type": "Certainty", "where": {"value":
  {"eq": 9}}}, {"type": "EdgeA"}]` is the edge into the `EdgeA`, and `[{"type": "EdgeA"}, Certainty 9]` the edge out
  of it. On `twice: list[EdgeA[EdgeA[Person]]]`, `[EdgeA a=1, EdgeA a=2]` is the outer with 1 and the inner with 2; one
  item alone is met by either. `through` stays unordered.
- **With the rest of the condition**: `is`, `is_any`, a pattern, `exists`, `through` and `edge` all hold of the
  **same way**. In a document with two chains, one to John with `a = 7` and one to Jane with `a = 1`,
  `{"is": john, "via": [EdgeA a=1]}` does not find it. Alone, `via` means "has a relation by such a way"; with
  `exists: false`, "has none" (which includes having no relation at all; on a relation field only, since `exists` is
  not an operator of `$any` and `$mentions`).
- **A relation with no wrapper** is one edge: it is met by one edge-model item and by nothing longer
  (`plain: list[ViaEdge[Person, Certainty]]`: `[Certainty…]` finds, `[Certainty…, Certainty…]` does not).
- **Where:** a relation field, `$any` and `$mentions` (any edge model and any wrapper: there is no field to check
  against), and an item of **`$incoming`**. There the way is read from the node that refers to the entity, in the
  order of that node's field, so `via` reads the same in `{"chain": {"via": […]}}` of a document and in `$incoming` of
  a person:

  ```json
  {"type": "Person", "where": {"$incoming": [
    {"type": "Doc", "field": "edge_in", "via": [{"type": "Certainty", "where": {"value": {"gte": 8}}}, {"type": "EdgeA", "where": {"a": {"eq": 1}}}]}
  ]}}
  ```

  With no `field`, an item is refused only if no relation of the class that can point at the entity could meet it.
- **Refused** (a `PanglossSearchError`, a 422 over the API, at `<field>.via.<n>`): a class that is not an edge model,
  semantic space, conjunction or reified relation; an edge model no edge of the relation can have (the check of
  `edge`); a wrapper on a relation with no wrapper in its type, or of a class the
  relation never passes through (one its type names, or one above or below such a one, is accepted); a wrapper the
  search leaves out (`exclude_wrappers`, with the classes below each named; a class *above* one left out is allowed);
  what a wrapper holds (`target`), and a wrapper's own relation by anything but `is`, `is_any`, `exists`; `via: []`;
  more than 100 items (`MAX_VALUES`); a key of an item other than `type` and `where` (no camelCase names, as in the
  rest of a pattern). Each item counts as a pattern against the 50 of a search (`MAX_PATTERNS`), a wrapper with no
  `where` too. In the body of a `pangloss-derived` rule, `via` is refused ("`via` is not for the body of a rule yet
  (use `through` and `edge`)").
- **Typed** in Python: `Rel(via=[Certainty.Where(value=Compare[int](gte=8)), InRole.Where(role=baker)])`, also on
  `AnyRel` and `IncomingFrom`: [typed search patterns](search-where-implementation.md).
- **Stored patterns:** criteria take a `via` ([matches criteria](matches-criteria.md)), and the migrations rewrite its
  items as they do `through` steps (`migrations/patterns.py`).
- **In Cypher** (`Compiler.way_test`, called by `path_tests`, so every path of a relation takes it, Neo4j's own
  `related_to_targets` and `mentioned_in_document` too): list predicates inside one another, one for each item, each
  starting after the place the one before it met. The places are counted by their own numbers: edge `j` is
  `relationships(p)[j]`, wrapper `i` is `nodes(p)[i]`; `backwards` (Neo4j's paths, `$incoming`) reads them from the
  other end of the path. Where an item asks a wrapper's own relation, the places are named by `UNWIND` in one
  subquery instead (`UNWIND range(…) AS i1 UNWIND range(i1 + 1, …) AS i2 WITH nodes(p)[i1] AS nd, … WHERE … RETURN 1
  AS found`), for the Memgraph fault under [Known rough edges](memgraph.md#known-rough-edges). The direct branch of
  a relation (one edge, no wrapper) stands only for one edge-model item (`Compiler.never_direct`, `way_of_one_edge`).
- **Measured** (2026-11-20, the shortest of 5; a search of factoids that gives ids). `via` costs what the `through` or
  `edge` that says the same costs, and finds the same number, on both backends:

  | Search | Memgraph, 75,556 factoids: `via` | `through` / `edge` | Neo4j, 6,006: `via` | `through` / `edge` |
  |---|---|---|---|---|
  | `source` at a page (`AtPage.page`) | 125 ms | 144 ms | 28 ms | 24 ms |
  | `source` is one, at a page | 67 ms | 66 ms | 2.9 ms | 3.2 ms |
  | no `source` at the page (`exists: false`) | 133 ms | 151 ms | 26 ms | 27 ms |
  | `$mentions` a person in a role | 334 ms | 332 ms | 2.9 ms | 2.7 ms |
  | `$mentions` by a sure edge (`edge`) | 494 ms | 487 ms | 2.8 ms | 2.6 ms |
  | `$mentions`, two items in order | 334 ms | | 2.3 ms | |

  With every item named by `UNWIND`, the same searches took about the same. The demo has no wrapper with a relation of
  its own, so such a relation was not measured on large data; nor a long way (the nested predicates are the product
  of the positions).
- **The search form** (✅ 2026-12-16) offers the edge-model items of a relation's `via` (the field's `edges`, the
  edge models' fields `edgePatterns`, `export_edge_patterns`), and `whereToForm` reads such a `via` back, so a stored
  pattern with one is edited in the criteria form: [the search form](search-form.md). Wrapper items are not offered
  (Through names wrappers), and a pattern with one still opens read-only there.
- **Not done:** `via` with variables in the body of a derived rule.

### A search that leaves wrappers out (built 2026-11-19)

A relation sees through every wrapper, and `through` asks that it pass through some. The third thing is to ask that
it pass through **none of** some: `exclude_wrappers`, of the whole search, beside `type` and `where`.

```json
{"type": "Activity", "where": {"carried_out_by": {"is": "0194…"}}, "exclude_wrappers": ["MatchesCriteria"]}
```

Built for [matches criteria](matches-criteria.md) (a description's criteria never pass through another description),
but part of search, for anyone: "the activities this person is named in, not those they are only guessed to be in".

- **What it leaves out:** whatever a relation of the pattern would reach by a path that has a wrapper of one of the
  classes named, at any depth: a relation by id or by a pattern, `exists` (an edge to a wrapper left out is no
  relation; `exists: false` holds of a node that has only those), `$any`, and `$incoming` (what refers to an entity
  through one). `$mentions` and `$somewhere` look in the whole document: they do not find a node that is a wrapper
  left out, or is inside one.
- **Not the context of what is found.** A statement inside a `Negative` that names a person directly still refers to
  that person with `exclude_wrappers: ["Negative"]`, when the search is for what refers to them (`$incoming`): the
  path from the statement to the person does not pass through the wrapper. The search of the *document* for that
  statement does.
- **The classes below one named are left out too.** A node has the label of its own class, not of the wrapper its
  class is a kind of, so `check_excluded` adds the names of the subclasses.
- **Checked:** each name is a semantic space, a conjunction or a reified relation (a 422 otherwise), and a `through`
  that names one of them, or a wrapper item of `via` of one of them, is refused, since nothing could be found.
- **In Cypher:** `Compiler.path_allowed(p)` (`none(nd IN nodes(p) WHERE any(l IN labels(nd) WHERE l IN $names))`)
  where the compiler walks wrappers, and `Compiler.node_allowed(m)` (no excluded wrapper at or above the node, by
  the reverse edges) for `$mentions` and `$somewhere`. Neo4j's own compiler applies the same two. A search with none
  is the query it was.
- **Extensions:** the compiler has the names (`compiler.excluded`), for a key that finds things by ways of its own.
- In Python: `Match(where=..., exclude_wrappers=["Negative"])`; the SDK sends it; the interface's `SearchPattern` has
  `excludeWrappers`. The search form does not offer it yet.
- Conformance: seven tests in `test_search_wrappers_live.py` (both backends). Not measured on a large database: the
  test is of each path the relation already finds.

## Step 4: built

**`$incoming`** finds an *entity* by what refers to it: a list of patterns (or one), each of which has to be met by a node, and different patterns can be met by different nodes.

```json
{"type": "Person", "where": {"$incoming": [
  {"type": "Letter", "field": "sender", "where": {"date": {"lt": "1600-01-01"}}}
]}}
```

- **`type`** (needed): the class of the node that refers to it, a document (including one that is inside another document: the statements of a factoid) or an entity. It may be a parent class; its subclasses are found.
- **`field`** (optional): the relation of that class, by its own name (`sender`), not the reverse name. Left out, any relation of the class that can point at the entity (the entity's class or a parent or subclass of it); if the class has none, that is an error. A `field` that cannot point at the entity is refused, saying which fields can.
- **`where`**: a pattern for the referring node, checked against its class like any other (so `$incoming` can nest, and a relation of the referring node can have a pattern).
- **`through`**: as for a relation. If a relation of the class passes through wrappers (`Negative[Person]`), a node is found whether it refers directly or through them; with `through`, only through all of those named (by name only; a name is that class or one below it).
- **`via`** (2026-11-20): the places of the way from the referring node to the entity, in order, as for a relation: [`via`](#the-way-in-order-via-built-2026-11-20).
- Used as `$not: {"$incoming": [...]}`: entities nothing of that kind refers to. In a pattern for what a relation points at, it is a condition of that entity (letters whose sender is in an organisation).
- **Deleted** documents (and documents inside a deleted head document) and deleted entities refer to nothing. Whether the referring node's head is deleted, or hidden from the reader, is asked of the head found by the id the node records (`coalesce(s.head_node_id, s.id)`, by the index on `id`: `Compiler.not_in_hidden_head`), since 2026-12-17. Before, it walked up the reverse edges to the head (`not_in_hidden_document`, still used by the search of the types a relation points at), and Memgraph 3.15.0 planned that walk as a scan of every `HeadNode` when the plan was made on a database with few heads, and kept the plan (it keeps a plan by the text of the query until it restarts or `ANALYZE GRAPH`): `$incoming` of a `Person`, from a document nested in a factoid, among one person's id (as a description of `pangloss-criteria` asks it), profiled on the test Memgraph with 2,000 other factoids about 2,000 other people:

  | | planned with one factoid | planned then, run with 2,000 more | planned again with them |
  |---|---|---|---|
  | before (the walk up) | `ExpandVariable (s1)-[anon1]->(h3)` after `ScanAllByLabel (h3 :HeadNode)`, 36 hits | the same plan: `ScanAllByLabel (h3 :HeadNode)` 4,003 hits, 4,036 in all | `ExpandVariable (s1)-[anon1]->(h3)` from the node, 34 hits |
  | after (the seek by id) | `ScanAllByLabelProperties (h3 :HeadNode {id})`, 33 hits | the same, 33 hits | the same, 33 hits |

  `conformance/test_query_costs.py`, `test_what_refers_to_an_entity_is_tested_for_a_deleted_head_without_reading_the_others` (the work alone, among 200 other factoids planned before them on Memgraph, and planned again; and the deleted head hides it). On Neo4j the test holds too; its plan was not looked at more closely.
- **Only an entity is referred to, or a document cited** (a document is not looked up by what contains it); the search must be of an entity or a pattern for one, or of a document, and then `$incoming` is what cites it through a `Cites` field (✅ 2026-12-15: `{"type": "Statement", "where": {"$incoming": [{"type": "Note", "field": "evidence"}]}}`, the notes whose `evidence` cites the statement, by the citations' `target_id`, or a basis's `via_id`; a class with no such field is refused, "Note has no relation that cites a Letter"). Deleted citing documents, and those in a deleted head, cite nothing; the plan is a seek of each citation class's `target_id` index, then the head of the citing node by its id.
- **Not covered:** a relation in an *embedded* object of the referring document (the edge starts from the embedded node, not the document; the relation is not seen as one of the document's); a chain through several referring nodes ("referred to by a document that is referred to by...") is written by nesting `where` with a relation or `$incoming`.
- The reverse edge (`reverse: true`) is not used: the edge from the referring node is followed backwards, so the reverse names need not be known.

## Step 5: measured

Measured on 2026-10-27 on the data of [large data](large-data.md) (642,549 nodes, 1,649,526 edges: 100,000 entities, 30,000 factoids with 2 or 3 statements, some wrapped in `Negative`, `Hypothetical` or `Causes`), Memgraph 3.13.1 in Docker on a laptop, one search at a time. The script is `pangloss-demo/benchmarks/search_benchmark.py` (see the end of this section). Times are the shortest of two runs, through the models, for a page of 25 and the count of everything found.

### What was wrong, and what it was

The first measurement, of the compiler of steps 3 and 4, **timed out on every search that used `$mentions`, `$somewhere` or `$incoming`** (at 20 seconds; 90 for the first tries). The plans (`EXPLAIN`) showed why, and it was not a lack of an index:

- Inside an `EXISTS { ... }`, **a node found by `(m {head_node_id: n.id})`, or `WHERE m.head_node_id = n.id`, is found by looking at every node** (`ScanAll`) for each candidate, with or without an index on `head_node_id`. The same pattern outside an `EXISTS` (a `MATCH`, or a `CALL { WITH n ... }`) uses the index (`ScanAllByLabelProperties`): 100 documents took 11 ms there and 8,175 ms inside `EXISTS`. An index on `head_node_id` made no difference to the searches, which is why it is not recommended below.
- `$incoming` was written from the referring node (`(s:Activity)-[...]->(entity)`), so Memgraph scanned every node, kept the activities, and looked for an edge to the entity, for each entity. The deleted-head check (`(h:HeadNode {id: s.head_node_id})`) was the same fault.

The compiler then never looked a node up by property inside an `EXISTS`: it **walked from the node it already had**. **Memgraph 3.14.0 uses the index there** (measured 2026-10-28: 100 rows, 200,000 nodes, 2,001 ms on 3.13.1 and 20 ms on 3.14.0, if the pattern names the label), so `$somewhere` and `$mentions` now find the nodes of a document by `head_node_id` (index `PGIndexableNode(head_node_id)`, migration `pangloss_memgraph.0003_addindex`): see [the 3.14 result](#after-memgraph-314) below.

| Condition | Is compiled as |
|-----------|----------------|
| `$somewhere`, `$mentions` | (Memgraph 3.13; now by `head_node_id`, see below.) From the document's head node down the edges of the document: `(n)-[* (r, v \| v.head_node_id = n.id AND NOT r.reverse)]->(m:Type)` (not along reverse edges, which would make every path up and down the tree) |
| `$incoming` | From the entity back along its edges: `(n)<-[:field]-(s:Type)`; a deleted head document is found by going up the reverse edges from the source to its head |
| Relations (named or `$any`) | As before: from the node, along the edge |

### The result, with no indexes beyond those Pangloss makes

| Search | Time | Found |
|--------|------|-------|
| a person by `label`, `contains` or `eq`; a group by `name`; the 100 sources by `author` | 33 to 46 ms | 1 to 100 |
| every person (60,000), every factoid (30,000), all factoids not of a year | 46 to 70 ms | up to 60,000 |
| a factoid by `year` (134 found), a range of years (899), an `$any_of` of two years | 38 to 43 ms | |
| a factoid by its `source` (through a reified relation), by a pattern for it | 90 to 96 ms | 6; 574 |
| a factoid with an activity by a person (a hub of 20,006 as well as an ordinary one) | 107 to 109 ms | |
| a factoid with a statement inside a `Negative` (4,112); with any statement through one (5,702) | 81 to 158 ms | |
| `$mentions` a person, a place, or a person found by a pattern | 440 to 560 ms | 4 to 10,345 |
| `$somewhere` a transfer (17,912 found), with a condition on it | 190 to 275 ms | |
| a person by what refers to them: one person, or all who are in an activity | 60 ms; 125 ms | 1; 30,929 |
| the same, for activities of one year; places that any statement refers to | 85 ms; 90 ms | 278; 19,623 |

The searches that are not tied to an index look at every node of the class: **a search costs about the number of nodes in the database for a root of a class, and about the number of documents for `$mentions` and `$somewhere`**. A hub (one person referred to by 20,006 activities) costs nothing extra to any of them, because a search stops at the first edge that makes it true, and `$mentions` walks the document, not the entity's edges. Not measured: more than one search at once; a hub in a search that has to look at all of its edges (`$incoming` for a class that has none, which took 50 ms for the 20,006).

### Which indexes help

Done by hand on the same data, with the query as the compiler writes it (`MATCH (n:Factoid:HeadNode) WHERE NOT coalesce(n.deleted, false) AND n.year = 800`):

| Index | A search of a class | One property equal to a value | Others |
|-------|---------------------|-------------------------------|--------|
| None | `ScanAll`: **33 ms** (every node: 642,549) | 35 ms | |
| A label index (`CREATE INDEX ON :Factoid`) | `ScanAllByLabel`: **10 to 13 ms**, and the time is that of the class, not of the database | 10 to 12 ms | |
| A label-and-property index (`CREATE INDEX ON :Factoid(year)`) | not used for a search of the whole class (needs the label index) | **0.3 ms** | the planner uses it by itself |
| An index of `head_node_id` | | | no difference (see above) |
| An index for each edge type (`CREATE EDGE INDEX ON :carried_out_by`, twelve of them) | | | **no difference to any search**, including the hub: every search starts from a node it has, or scans a class, and goes along the edges of that node; an edge index would only be used by a search that started from the edges of a type |

Through the whole search (page of 25, the count, and the creation record of each):

| Search | No indexes | Label indexes | Label and property |
|--------|-----------|---------------|--------------------|
| factoid by `year` (134 found) | 41 ms | 12 ms | 4 ms |
| 100 sources by `author` | 35 ms | 3 ms | 4 ms |
| person by `label` | 37 ms | 10 ms | 32 ms |
| every factoid | 47 ms | 27 ms | 26 ms |

(The person `label` row: that run had an index on `Person(label)` which the whole-query planner did not use; by hand it did, at 0.3 ms. Not understood, probably the plan cache after the index was made.)

What an index costs to write, bare nodes in one transaction each: 3,975 a second without, 3,230 with a label index and a property index (about 0.06 ms a node). The text index costs 4.5 ms a commit, so these are small beside it.

**Recommendation (done: see "Indexes of the models" below):** (1) **a label index for each class of document and entity** (the class name of every `Document` and `Entity` model, including abstract parents, which a search of a parent class starts from): cheap, and the cost of a search of a class stops growing with the rest of the database. (2) **A label-and-property index on a field when a project searches by it a lot** (`year`, `author`, an identifier): 100 times faster, and a choice for the project, so a setting of the model rather than of Pangloss. (3) No edge indexes, and (on Memgraph 3.13) no `head_node_id` index; on 3.14 there is one, see [After Memgraph 3.14](#after-memgraph-314). These need a change to the structure that [migrations](migrations.md) keep (`initialise_database.structure()`), which is not made; see the questions below.

### Limits

- **A timeout.** `SEARCH_TIMEOUT_SECONDS` (30 by default; 0 for none) is sent with the transaction and Memgraph stops the query. Found on the way: Memgraph reports it as a *transient* error, and the driver **tries a transient error again** with waits of seconds, so a search that was too big took 15 seconds for a 2-second limit, and twice the limit in the first measurements. The search turns it into `PanglossSearchTimeoutError` itself, which the driver does not try again; the API answers it with a **`504`** (`error: PanglossSearchTimeoutError`) and the SDK raises the same class. Other reads are not limited by this.
- **Page size** is at most 100; the count is of the whole result, so a search is as costly for page 1 as for the last: the whole result is found, ordered and counted (30,000 documents: 46 ms). A result of millions would be more.

### Repeating it

On a scratch Memgraph (not one to keep: it makes and drops indexes), with the data of `bulk_load.py` ([large data](large-data.md#repeating-it)):

```bash
cp pangloss-demo/benchmarks/search_benchmark.py /tmp/smoke/ && cd /tmp/smoke
PYTHONPATH=. python search_benchmark.py --repeat 2 --timeout 40            # all the searches
PYTHONPATH=. python search_benchmark.py --indexes label property --profile  # with indexes, and the plan of each
PYTHONPATH=. python search_benchmark.py --explain --only mentions           # a plan, without running it
PYTHONPATH=. python search_benchmark.py --drop-indexes
```

### Indexes of the models (decided and built)

Decided 2026-10-27, after the measurements above:

- **A label index for each class of document and entity**, abstract ones too (a search of a parent class starts at its label). Made by `initialise_database()` and by migrations: the entries are in the structure of the snapshot (`kind: "label"`, no properties), the app of the model makes them (a new class is an `AddIndex` in the migration of its app; a class removed, a `RemoveIndex`). `pangloss_models.indexes.model_indexes()` lists them.
- **`Meta(indexes=["year"])`** on a document or entity: a label-and-property index of each field named (any literal field or list of literals, or `"label"`). Not inherited. Checked when the models are initialised (`PanglossMetaError` for a field that does not exist, a relation or other field with no property of its own, or a name twice). The demo asks for `Factoid.year`.
- **Measured on the same data after the demo's migration** (`demo_app.0002_addindex_addindex_addindex`: nine label indexes and `:Factoid(year)`): a factoid by year 41 to 3 ms, 100 sources 35 to 3 ms, every factoid 47 to 25 ms, a person by what refers to them 60 to 16 ms; `$mentions` and `$somewhere`, which walk the documents, did not change.
- **An existing database needs the migration**: `pangloss makemigrations` and `pangloss migrate` after updating (the server refuses to start while the models and the migrations differ, unless `MIGRATION_CHECK` is `warn` or `off`).

### Timeout

One timeout, `SEARCH_TIMEOUT_SECONDS`, for every search and every user, is what is wanted for now. A different one for some users or routes (lower for anonymous users, longer for an export) is not built.

## Embedded objects and ordering (built with `pangloss-dates`)

- **Embedded fields are searched like a relation**: `{"when": {"type": "JulianExactDate", "where": {"sort_day": {"between": [a, b]}}}}`. The `type` may be left out when the field is typed with one class (the class itself, even if abstract, is allowed: `JulianDate` matches every kind in the family, since the nodes carry their parents' labels). Embedded objects inside embedded objects work the same way. There is no deleted check and no wrappers (an embedded object is part of its document).
- **`order_by`** (in `Match`, so in the request body and in `Document.search(...)`): up to 3 of `{"field": "label" | "year" | "when.sort_day", "direction": "asc" | "desc"}`. A field is a text, number, decimal or date of the class, or of an embedded object in it (the class the field is typed with must have it; a kind of embedded object that lacks the value comes last). Results with no value come last either way; ties are ordered by label, as before. Compiled with an `OPTIONAL MATCH` per embedded object on the way, so a document without one is not left out.

## Published and reviewed (built with `pangloss-review`)

A search of a **head document** class can use two more fields, as ordinary conditions:

```json
{"type": "Letter", "where": {"published": {"eq": false}, "review_status": {"in": ["unchecked", "errors_found"]}}}
```

- `published` (a bool; a document with no property is published) takes `eq`, `ne`, `in`, `exists`.
- `review_status` (`unchecked`, `errors_found` or `checked`; none for a document of a class that is not reviewed) is
  text: `eq`, `ne`, `in`, `exists`, `contains`, `starts_with`.
- They are the head's own properties, so they are allowed only at the top of the pattern (also inside `$all`,
  `$any_of` and `$not`), not for what a relation points at, and not in a search of entities. A model that has a
  field of the same name keeps its own meaning for it (but do not call a field `published`: the property is the
  one that hides a document).
- The search still hides what a request may not see: for one that is not logged in, `published: {eq: false}`
  finds nothing. See [Review](review.md).

### After Memgraph 3.14

On the same 642,550 nodes (the `search_benchmark.py` run, no other change), with the index `PGIndexableNode(head_node_id)` and the nodes of a document found by it (`(m:PGIndexableNode:Transfer {head_node_id: n.id})`) instead of walked to:

| Search | 3.13, walking | 3.14, by `head_node_id` |
|--------|---------------|-------------------------|
| `$somewhere` a transfer (17,912 found) | 175 ms | 93 ms |
| the same with a condition on it | 177 ms | 94 ms |
| `$somewhere` a transfer given by a busy person | 251 ms | 106 ms |
| `$mentions` a busy person, an ordinary one, a place | 496 to 499 ms | 400 to 405 ms |
| `$mentions` a person found by a pattern | 518 ms | 433 ms |

The same documents are found in every case. `$mentions` gains less because most of its time is the test of each of the 287,505 nodes of the 30,000 documents (the plan, `--profile`, shows it in the filters of the relation, not in the scan). A search that **started from the entity** (the nodes that refer to it, then their heads) was 3 to 8 ms on a synthetic dataset, but cannot be had for every condition (a pattern, `$not`, wrappers); it is not built. `search_benchmark.py --profile` printed the times of 3.14's `PROFILE` as text and failed; it now prints them as they are.
