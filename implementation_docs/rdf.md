# RDF export

🚧 The package `pangloss-rdf`: every document and entity as RDF, and an ontology made from the models. The design and what is not built are in [the plan](rdf-export-plan.md). A how-to is in [the guide](../guide/rdf/README.md).

Add `"pangloss_rdf"` to `INSTALLED_APPS`. Nothing about a model has to change.

## Shape of the data ✅

- A head document or entity is a **named graph**, named by its URI. What is known of the graph (`dcterms:creator`, `created`, `modified`, `pgo:version`, `pgo:reviewStatus`) is in the default graph.
- A **relation** is a direct triple and an edge node (`pgo:Edge`, a kind of `rdf:Statement`), joined by `pgo:edge`, with `rdf:subject`, `rdf:predicate`, `rdf:object`, `pgo:position` and the fields of an edge model.
- **The ground of the head** ([semantic-spaces.md](semantic-spaces.md#the-ground-what-a-head-says-of-what-it-holds-), step 4.5 of [the spaces plan](spaces-and-comparison-plan.md), 2026-11-26) is said of the graph, in the default graph: `pgo:standing` (`"claim"`, or `"record"`: what claims are held against; every head has one) and, where the class's ground names whose commitment it is (`Ground(by="source")`), `pgo:accordingTo` for each entity that field reaches, through a reified relation to what it is about (never through a space or a conjunction; nothing where the field is one the export leaves out, `RDFField(exclude=True)`). Both terms are defined in the ontology's core. The walk over each node's path starts from that ground: under a head whose ground leaves what it holds neither asserted nor denied (`Ground(veridical=0)`, a rumour), nothing it holds has its direct triples, outside classes or outside properties, in a space that asserts or in none, and neither have the head's own fields (their edge nodes are there). The head itself keeps its outside classes, and the field its ground names as `by` its direct triple: that there is a rumour, and whose, is not rumoured (`Context.asserted` is of a node, `Context.holds(field)` of what it holds itself). A head whose class says nothing asserts what it holds, as before. The names `standing` and `accordingTo` are main's, and the user may change them.
- Inside a **semantic space**, every node says `pgo:inSpace` for each space around it, and has its classes, literals and edge nodes. Whether it has its direct triples, outside classes and outside properties is decided by the walk over its path ([semantic-spaces.md](semantic-spaces.md#the-walk-what-a-path-says-of-a-node-), step 4.4 of [the spaces plan](spaces-and-comparison-plan.md), 2026-11-25): a node the path **asserts** (`veridical` 1: in `Known[...]`, a space with `Meta(veridical=1)`, or `Not[Not[...]]`) has them as if it were in no space, and keeps its `pgo:inSpace`; one it denies or neither asserts nor denies (`Not[...]`, `Not[Service(parts=[p])]` for `p`, and **every space of a project that sets no option on its spaces**) has none, so nothing negated or only reported is asserted. A reasoner given the ontology can still infer an outside *class* from the node's Pangloss class. The converter builds each node's path as it walks the view, as a stored path is made (`convert._held`: the view's own `meta.path` is not on every kind of nested node), and reads what the space classes say and the grounds of the head classes once a conversion (`registered_spaces()`, `registered_grounds()`); a package's converter has the result as `context.asserted` (and `context.holds(field)`; `pangloss_rdf.context.Context`, which has `path`, `known`, `grounds` and `head_type`; one made by hand with no grounds reads every head as asserting; one made by hand with spaces and no path is not asserted). A property that passes through a space to an entity (`by: Person | Known[Person]`) still has no outside property of its own, whatever the walk says: only the direct triple from the space. What a space holds in a field of its own (an embedded date of the report) is not inside it.
- A reference to an **entity** in a document gives it only `a` and `rdfs:label`.
- An entity's own export has its own data, and `pgo:referencedBy` for what refers to it. Reverse relations are not in the data: the ontology has `owl:inverseOf`.
- **An entity merged into another** (2026-12-10, as [entity-identity.md](entity-identity.md#reading-a-merged-entity) decided): its URI stays published, and all that is said of it is `B owl:sameAs A`, in its own graph, A being the entity it was merged into (the next of a chain: A's own export says where A went). `GET /api/rdf/{Class}/B` gives that one statement (a `200`; at a class B is not, the `301` to B's own class, as any item), and a dump writes it for each merge that stands (`done` or `running`) whose absorbed entity is of a class dumped and whose survivor is there and of a class exported (`dump._merged`, after the items, from `list_merges`). The URI itself, `{ENTITY_BASE_URL}/{Class}/B`, leads to A with a `303` (to A's data, or a browser to A's page): not a `301`, as a merge can be undone, and then B's URI leads to B again and the next dump has no `sameAs` (risk 9 of the identity plan). `owl:sameAs`, not `skos:exactMatch`, as for an entity's URLs (§14 of the plan). Tested in `tests/live/test_rdf_live.py` (`test_an_entity_merged_into_another_is_only_said_to_be_it`) and, without a database, the URI's redirect in `tests/test_rdf_resolve.py`.
- **A citation** (`Cites[...]`, of either kind; [entity-identity.md](entity-identity.md) part 3, 2026-12-17) is the nested document it is (`a :PGCitation`, its fields), and also says what it cites: the node whose field it is `dcterms:references` the cited document or part (`{ENTITY_BASE_URL}/{its class}/{id}`), a direct triple where the field holds as any relation's does, and the citation's node is the statement of that (`rdf:subject`, `rdf:predicate dcterms:references`, `rdf:object`) with `pgo:citedVersion`, the version of the cited head when it was cited. `dcterms:references`, not CiTO's `cito:cites` or PROV's `prov:wasDerivedFrom`: `dcterms` is the vocabulary the export already uses for what is said of a graph, its definition is "a related resource that is referenced, cited, or otherwise pointed to", and a citation in Pangloss is a pointer kept with what it pointed at, not a claim about derivation (an unprotected citation, "derived from this", is written the same way). Nothing is said of a citation whose target the reader may not see (`target_state` "hidden") or that is gone ("removed"), nor of one whose cited class is not exported (`RDFMeta(exclude=True)`); a `Cites` field with `RDFField(exclude=True)` is not written at all. The item export and the dump both have it (`convert._Walk.citation`). `pgo:citedVersion` is defined in the ontology's core.
- `DBField`s are not exported. Packages add what they mean: `pangloss_dates.rdf`, `pangloss_typology.rdf` (SKOS), `pangloss_zotero.rdf`.

## URIs ✅

| Thing | URI |
|---|---|
| Item, wrapper | `{ENTITY_BASE_URL}/{Class}/{uuid}` |
| Embedded, annotated value, `TypedDict` | `{parent}/{Class.property}` (`/{n}` in a list) |
| Edge node | `{subject}/edge/{Class.property}/{position}`: changes if a list is reordered |
| Class | `{RDF_ONTOLOGY_URL}{Class}` |
| Property | `{RDF_ONTOLOGY_URL}{Class.property}`, of the top-most class that has the field; camelCase. A field a class has only by fulfilling another (`Fulfils[X]`, `PresenceAt.at` on a `Coronation`) is the fulfilled class's: the node has it only while it is an `X` too |

A nested item is kept over an update only if the update names it by its id, so a head's URI is the one to cite.

## Settings

All optional but `ENTITY_BASE_URL`, which every project has.

| Setting | Default | |
|---|---|---|
| `RDF_ONTOLOGY_URL` | `{ENTITY_BASE_URL}/ontology/` | Where classes and properties are |
| `RDF_PREFIX` | made from `PROJECT_NAME` | What the project's classes and properties are called in Turtle, TriG and JSON-LD |
| `RDF_CORE_URL` | `{RDF_ONTOLOGY_URL}/core#` | The structural terms (`Edge`, `inSpace`, called `pgo:` in these docs). By default each project's own, and defined in its ontology; several projects that want to be queried alike can give one address, where those terms must then be published |
| `RDF_CORE_PREFIX` | `core` | What those terms are called in the output |
| `RDF_REFERENCED_BY_LIMIT` | 1000 (at most 500 are read of each field) | `pgo:referencedBy` of an entity, per incoming field |
| `RDF_HTML_URL` | none | Where the interface is, for sending a browser to an item's page |
| `RDF_EXPOSE_USERS` | `True` | Whether usernames are in the provenance |
| `RDF_LICENSE`, `RDF_DUMP_URL` | none | In the dataset description |

## Routes ✅

`GET /api/rdf/{Class}/{id}` (`?format=ttl|trig|jsonld|nt|nq` or `Accept`; `?view=true` as plain text), `GET /api/rdf/ontology` (`?part=shapes|context`), `GET /api/rdf` (VoID). Reading is what `GET /api/NAME/{id}` would show the same reader. An item asked for at a class it is not is a `301` to the right one, also a class that no longer exists.

## URIs lead somewhere ✅

`{ENTITY_BASE_URL}/{Class}/{id}` answers with a `303`: a browser (one whose `Accept` names HTML above any RDF) to the item's page at `RDF_HTML_URL`, or to the data as text if that is not set; anyone else to `/api/rdf/...`, keeping its `Accept`. An edge or an embedded object goes to the item it is in, and what is under the ontology's address to the ontology, when that is under `ENTITY_BASE_URL`.

**These requests must reach the API.** Where the interface's server is in front, `pangloss interface serve --api-path /entity` passes them on (the development server reads `PANGLOSS_API_PATHS=/entity`). `ENTITY_BASE_URL` therefore needs a path of its own: A dump in Turtle (`ttl`) has no named graphs, so which item a statement came from is lost: every item's statements are merged in one graph. Each item is written in turn, and each prefix is said once.

With `pangloss_admin` installed, an admin can also start a dump from `/admin` and download it ([Admin](admin.md)).

`pangloss rdf check` warns of one at the root of the site, which is the interface's.

## What a dump leaves out ✅

An entity class with `Usage(include_only_when_referenced=...)` ([meta slots](meta-slots.md)) is dumped only where something the reader can see refers to it. `RDFMeta(dump="all" | "used")` on the class overrules that, and `--include-unused` overrules both. This is the dump only: the URI of an item left out still resolves. An item that only another left-out item refers to is still dumped, as it counts as used. A dump reads the filter once for each page of 200; the filter measured 90 ms for 18,571 items (2026-11-09, [Zotero](zotero-sources.md)).

Measured 2026-11-09 (Memgraph, 691k nodes, one run each, uncompressed N-Quads): the default dump, 100,603 items and 2.77 million quads (710 MB), 133 s; with `--include-unpublished --include-unused`, 146,008 items and 8.82 million quads (2.4 GB, 88 MB gzipped), 336 s. The process reached 3.8 to 4.1 GB. Of a profile of 1,600 factoids before the list of classes was kept (`uris._registered`, which took 43%), writing N-Quads was about 3%: a faster writer would gain little.

## Commands ✅

`pangloss rdf check`, `ontology [--shapes] [--context] [--include-derived]`, `dump -o FILE[.gz] [--format nq|trig|ttl] [--types A,B] [--include-unpublished] [--include-unused] [--include-derived]`, `generate-ontology FILE --prefix crm [--title NAME] --out MODULE.py`.

## A package's own RDF ✅

An app's `rdf.py`, found by name, calls `register_rdf_converter(Class, function, replace=False)`. The function is given the view, its URI and a `Context` (`quad(...)`, `asserted`), and gives quads; it must leave out what it should not assert when `context.asserted` is false.

**A part of a dump that is not documents and entities** (2026-11-17): the same `rdf.py` calls `register_dump_section(DumpSection(name, quads, ontology))` (`pangloss_rdf.dump`). `quads()` is an async iterator of the quads of one item after another; `ontology()` gives the terms it uses. A section is left out unless asked for by name: `dump(path, include=["derived"])`, `ontology_quads(include=["derived"])`. A name no installed app adds is a `ValueError` that says which there are (the commands exit with 2, and nothing is written). `pangloss-rdf` knows no section itself.

**Derived edges** (`pangloss_derived/rdf.py`, the section `derived`; `--include-derived` on `dump` and `ontology`, and the flag "Include derived relations" of the admin job). An edge is written as a relation of a document is, a direct triple and a node that is the statement of it, in a graph of its own:

```turtle
<…/Person/A> :sameGroup <…/Person/B> .                    # only if a justification the reader sees is plain
<…/derived/SameGroup/KEY> a core:DerivedEdge, :SameGroup ;
    rdf:subject <…/Person/A> ; rdf:predicate :sameGroup ; rdf:object <…/Person/B> ;
    :SameGroup.group <…/Group/G> ;                        # its qualifiers
    core:plain true ; core:justificationCount 2 ; core:context "Negative" ;
    core:justifiedBy <…/Factoid/F1>, <…/Factoid/F2> .     # the documents it rests on
```

- **It says what the reader of the dump may know.** Only the justifications resting on documents the reader sees are counted (`read.edges_with_evidence`), so `plain`, the count, the context labels and `justifiedBy` can differ from what is stored: an edge whose only plain justification rests on an unpublished document has no direct triple in a dump for readers, and has one with `--include-unpublished`. What is only said inside a `Negative` is never asserted.
- An end of a class that is not exported (`RDFMeta(exclude=True)`) leaves the edge out; such a document among the evidence is counted and not named. A `PerJustification()` value is not written (justifications are not nodes of the export).
- **Ontology**: `core:DerivedEdge` (a `core:Edge`), `core:justifiedBy`, `core:plain`, `core:justificationCount`, `core:context`; for each class its property (`:sameGroup`: the class's name with a small first letter; `owl:SymmetricProperty` if symmetric, with domain and range where the ends are exported classes), the inverse by its `reverse_name` (`:receivedFrom owl:inverseOf :gaveTo`), the class of its statements (`:SameGroup`) and a property for each qualifier (`:SameGroup.group`). A derived class named as a model, or two that would be one property, is a `PanglossMetaError` when the ontology is written.
- Not measured on a large database. The read is one query for each 500 edges of a class.

## In the interface ✅

A menu in the console of an item: the RDF formats, and **API JSON**, the item as `GET /api/NAME/{id}` gives it. The console's own View as JSON button is not shown while this is installed (`jsonLinkIn` in the module's manifest, a general option: it comes back if the project disables `pangloss_rdf:ViewRdf`).
