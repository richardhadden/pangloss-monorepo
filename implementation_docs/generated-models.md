# Generated models

For each declared class, `initialise()` creates a set of Pydantic models and attaches them as class attributes. All of them are subclasses of `_ActionClass`, have `_owner` (the declared class) and share its `_meta`. Field names are accepted in `snake_case` or `camelCase` (`alias_generator=to_camel`, `populate_by_name=True`), and serialised by alias (`camelCase`) in the API. The fields added to the generated models after they are created do not get the alias from the generator, so `initialise()` ends by giving every field of every action class its camelCase alias (`apply_camel_case_aliases`). Every model has a `type` literal field holding the class name, which is the discriminator in unions.

| Attribute | Available on | Purpose | Status |
|-----------|--------------|---------|--------|
| `Create` | Document, Entity, Embedded, ReifiedRelation(Document), SemanticSpace, Conjunction | Validates user input for creating | ✅ |
| `CreateDB` | same | `Create` after ids, labels, each node's path (`context_path`) and semantic spaces are filled in; what the database layer consumes | ✅ |
| `Update` | same | Validates user input for updating (requires `id`). Nested items are either an `Update` (an existing item, with its `id`) or a `Create` (a new one). It is a full replacement, not a patch | ✅ for Documents and Entities |
| `UpdateDB` | same | Database-side counterpart of `Update` | ✅ for Documents and Entities |
| `View` | same | Nested representation returned from reads | ✅ |
| `HeadView` | Document, Entity, ReifiedRelationDocument | Top-level read model: `id`, `meta` (`created_by`: a list of who made it, see [users](users.md#toolchains-and-who-made-an-item-); `created_when`, `updated_*`, `semantic_spaces`, `path`, `head_node_*`), fields and incoming relations | ✅ |
| `EditView` | Entity | A `HeadView` without the incoming relations: `id`, `meta`, the node's own values and its outgoing relations. For editing: incoming relations are written in the documents that hold them. Read with `Entity.get_for_edit`, and can be changed and sent back as an `Update` | ✅ |
| `ReferenceSet` | Entity | `{type, id}` pointer used in `Create`/`Update` to refer to an existing entity (label is dropped if supplied) | ✅ |
| `ReferenceView` | Document, Entity, ReifiedRelationDocument | `{type, id, label, ...}` summary; used in lists and nested reads. A document's and an entity's have `meta`, of one model, by one rule ([models](models.md#what-a-references-meta-holds-)) | ✅ |
| `Where` | every kind (a wrapper's from `WrapperWhere`) | A structured search pattern (`pangloss_models.search_where`): a field for each field that can be searched, typed by its operators (`Text`, `Compare[T]`, `Choice[T]`, `Items[T]`, `Rel` or the `Where` of what a relation points at). Not an `_ActionClass`: no camelCase aliases, as the fields of a search are the Python names. See [Typed search patterns](search-where-implementation.md) | ✅ |

## What is promised ✅

Written 2026-12-17 from the code (TODO "What the generated models promise"). Each claim was checked by a script that
declares one class of each kind and initialises without a database (`initialise(bind_database=False)`), or is
pinned by the test named. The snapshot test, `packages/pangloss-models/tests/generated_models/test_generated_models_snapshot.py`
(with `tests/support/kitchen_sink.py` and `snapshot_support.py`), pins every field, annotation, default, alias and
discriminator of `Create`, `CreateDB`, `Update`, `UpdateDB`, `View`, `HeadView`, `EditView`, `ReferenceSet` and
`ReferenceView`; `Where` and `Order` are pinned by `tests/test_search_where_models.py`. What differs between the five
written and read models is the data of `initialise_models/kinds.py`; how they are made is `initialise_models/builder.py`.

### Public and internal

**Public** (a project's code, the SDK, the API's JSON and the interface depend on it; a change is a breaking change):

- the attribute names on the declared class: `Create`, `Update`, `View`, `HeadView`, `EditView`, `ReferenceSet`,
  `ReferenceView`, `Where`, `Order`, and the operations bound to them (`save()`, `get`, `get_for_edit`, `list`,
  `delete`, `undelete`, `merge`, `cited_by`, ...);
- the field names (snake_case in Python, camelCase in JSON), which fields are required, and the defaults;
- `type`, a `Literal` of the class's name with that name as its default, the discriminator of every union;
- the shape of `meta` in a `HeadView`, a `View` and a `ReferenceView` (`_APIHeadMeta` and the reference's meta:
  their field names, not the classes' names);
- that `Create` and `Update` refuse a key they have no field for (`extra="forbid"`), and take back what a read gave
  (the read-only keys are taken out first);
- that an `Update` is a whole replacement, not a patch.

**Internal** (may change without notice; nothing outside `pangloss-models` and the backends should name them):

- `CreateDB` and `UpdateDB`, their extra fields (`semantic_spaces`, `context_path`, `db_labels`, the `DBField`s) and
  `_to_db_model()`;
- the generated classes' own names (`StatementCreate`, `InRole[Person]Create`, `PersonReferenceSet`), their modules,
  and their base classes (`_DocumentCreateBase`, `_APIHeadMeta`, `_DocumentReferenceViewAPIMeta`, ...);
- the order of the members of a union (but see "Inconsistencies found": where more than one member fits, it decides
  which is used), the `TaggedUnion` metadata, and the models made for bindings and generics.

### Which models each kind has

| Declared kind | `Create` `Update` `CreateDB` `UpdateDB` `View` | `HeadView` | `EditView` | `ReferenceSet` | `ReferenceView` | `Where` | `Order` |
|---|---|---|---|---|---|---|---|
| `Document` | ✓ | ✓ | – | – | ✓ (`id`, `label`, `type`, `meta`) | ✓ | ✓ |
| `Entity` | ✓ | ✓ (with the incoming relations) | ✓ | ✓ (`id`, `type`, `label`, which is dropped) | ✓ (`id`, `label`, `type`, `meta`, `merged_into`) | ✓ | ✓ |
| `ReifiedRelationDocument` | ✓ | ✓ | – | – | ✓ (`id`, `label`, `type`: no `meta`) | ✓ | – |
| `ReifiedRelation`, `SemanticSpace`, `Conjunction` | ✓ | – | – | – | – | ✓ (`WrapperWhere`) | – |
| `Embedded` | ✓ | – | – | – | – | ✓ | – |

A generic class (`InRole[T]`, `Negative[T]`, `Both[A, B]`) has these models for its own fields only (`role`); the
fields that hold what it wraps (`target`, `contents`, `first`) are on the models made for each use
(`InRole[Person]Create`, with `target: list[PersonReferenceSet]`), which are internal.

### The fields of each, and where they come from

| Field | `Create` | `Update` | `CreateDB` / `UpdateDB` | `View` | `HeadView` |
|---|---|---|---|---|---|
| `type` | optional (defaults to the class) | optional | optional | optional | optional |
| `id` | not there; but an entity with `create_with_id` takes an optional `id` and `create_new` (`accept_url_as_id` alone adds neither) | required | `CreateDB`: required in the model, filled with a `uuid7` before validation if absent; `UpdateDB`: required (optional with `create_new` for a `create_with_id` entity) | required | required |
| `label` | Document, Entity, ReifiedRelationDocument: required, unless the class has a `label_template` (then optional, with `label_auto`) | as `Create` | as `Create` | required | required |
| `urls` (Entity) | optional | optional | optional | – | optional (in `EditView` too) |
| `review_status` (Document) | optional | optional | optional | – | – (in `meta`) |
| a literal | required unless optional (`X | None`), declared with a default, bound or supplied by `Fulfils` | as `Create` | required unless optional, defaulted or supplied by `Fulfils` (a binding is applied before: `kinds.py`, `CLIENT_LITERAL`) | as `Create` | as `Create` |
| a `DBField` | – | – | ✓ | – | – (but searchable: it is in `Where`) |
| a `Computed()` | – | – | – | ✓ | ✓ |
| a single relation | required unless `| None` | as `Create` | as `Create` | as `Create` | as `Create` |
| a list of relations | required (a declared `= []` is dropped: "Inconsistencies found") | required | required | optional, `[]` (nothing stored, nothing read) | optional, `[]` |
| a relation to an entity holds | `ReferenceSet`, and with `create_on_reference` the entity's `Create` | the same (a new entity is a `Create`) | `ReferenceSet`, or the entity's `CreateDB` (first) | `ReferenceView` | `ReferenceView` |
| a relation to a document or wrapper holds | its `Create` | its `Update` or `Create` | its `CreateDB` / its `UpdateDB` or `CreateDB` | its `View` | its `View` |
| `meta` | – | – | – | Document and ReifiedRelationDocument: optional (`_DocumentViewAPIMeta`); Entity, Embedded, wrappers: none | required (`_APIHeadMeta`: `created_by`, `uploaded_by`, `created_when`, `updated_*`, `version`, `published`, `review_status`, `path`, `semantic_spaces`, `head_node_*`, `merged_from`, `merged_into`, `marked_for_deletion`) |
| incoming relations (`<field>_reverse`) | – | – | – | – | Entity only, each optional |

What a read adds, then: `id` always; `meta` on a head (and on a nested document's `View`); the incoming relations
on an entity's `HeadView`; the `Computed()` fields; an empty list for a list relation with nothing in it. A read does
**not** give a `DBField`: those are written and searched, never read back.

The `Where` of a class has a field for each searchable field (its `DBField`s included), `label` and the combinators
`is_`, `all_`, `any_of_`, `not_`, plus the fields of the `Where` base of its kind and of `search_where.where_extensions` (`any_`,
`mentions_`, `somewhere_`, `spaces_`, `incoming_`, `published`, `review_status`, ...). Its field names are the Python names, without aliases. `Order` has
`field` (a `Literal` of the orderable fields) and `direction`.

### Inconsistencies found

Kept as they are (nothing here was changed); each is something a later decision should settle.

1. **A declared default on a list of relations is dropped.** `tags: list[str] = []` may be left out of a `Create`,
   but `ps: list[P] = []` and `neg: list[Negative[Statement]] = []` are required there (pydantic: "Field required").
   [Defaults](relations.md#defaults) says a declared default is carried; for relations it is not. It is lost twice:
   the relation's definition has no default to keep (`initialise_field_definitions.py`, where `RelationFieldDefinition`
   is made, never reads `field_info.default`), and the relation fields of `builder.add_fields` set only `None` or the
   read side's empty list. Whether to carry it is QUESTIONS.md 32; `tests/generated_models/test_list_relation_default.py`
   is the test of it, `xfail(strict=True)` until then.
2. **`Entity.View` has no `meta`, `Document.View` has.** An entity read inside something else is a `ReferenceView`
   (with `meta`), so the bare `View` of an entity is seldom seen, but the two kinds differ.
3. **A `ReifiedRelationDocument`'s `ReferenceView` has no `meta`**, where a document's and an entity's have; an
   entity's has `merged_into` too.
4. **The entity's reference meta class is named `_DocumentReferenceViewAPIMeta`**: one model for both, by one rule
   ([models](models.md#what-a-references-meta-holds-)); only the name says "Document".
5. **`UpdateDB` of a `create_with_id` entity has an optional `id` and a `create_new`**, while its `Update` requires
   `id` and has no `create_new`.
6. **The order of the members of a union differs by model**: `PlaceReferenceSet | PlaceCreate` in `Create` and
   `Update`, `PlaceCreateDB | PlaceReferenceSet` in the database models; for a wrapper's type variable `Update` offers
   `Create` first (`kinds.py`, the `quirk:` notes, and `tests/generated_models/test_union_order.py`).
7. **`Update` is the one model without a suffix for bound models and with cached generic models** (`kinds.py`,
   `bound_suffix`, `cache_generic`: marked `quirk`).
8. **`Where` is made for every kind**, wrappers included, while `Order` is made for documents and entities only. (The
   table above said `Where` was for Document, Entity and Embedded: corrected.)
9. **`review_status` is a field of a document's `Create` and `Update`** (a write instruction to `pangloss-review`,
   not stored as a field: `REVIEW_STATUS_DESCRIPTION` in `model_bases/document.py`), while the comment on
   `_APIHeadMeta` says of `meta.review_status` that "an update neither takes nor changes" it. Both are true of
   different fields of one name; a reader of the API sees one name with two meanings.

Optional literal fields (`X | None`) default to `None` in all of these models, so they can be left out when creating and are `None` when absent from the database. So do an optional single relation, embedded object or annotated value (`Person | None`, `Date | None`, `WithCertainty[str] | None`), in every kind of model (`initialise_models/kinds.py`: the rule `optional` of each kind's `relation`, `embedded` and `annotated_value`). A default the class declares (`count: int = 0`) is carried to all of them too, so such a field can be left out as well (see [Defaults](relations.md#defaults)).

**What a client sends is checked against the model, and a key the model has no field for is refused** (`Create`, `Update` and `ReferenceSet` have `extra="forbid"`): over the API that is a 422 naming the key, so a misspelt key in a script or an upload does not lose its value in silence. The one kind of key that is not a mistake is what the server itself gave in a read: `meta`, the incoming relations of an entity, the fields only the database side has (`DBField`), what the server computes (`Computed()`: in `View` and `HeadView`, in none of the models that are written; [matches criteria](matches-criteria.md), "As built"), and on a reference the fields its `ReferenceView` shows. Those are taken out before the check, so what `get` or `get_for_edit` gives can be changed and sent back as an `Update` as it is.

### Validators, write checks and methods ✅

What a declared class says is on the models made from it, each where it fits (`pangloss_models.write_checks`):

| Declared | On | Runs |
|---|---|---|
| `@model_validator` (any mode), `@field_validator` of a literal field | `Create`, `Update` | once, when a payload is parsed: `Person(...)`, a request to the API, the SDK's client. A `before` one is given the keys in snake_case, whichever the payload used. Not again on the database models, which are made from what it gave |
| `@create_validator` | `CreateDB` | on the server, on something new (a head, or what is new inside a document that is updated), with its `DBField`s: where what only the database has is worked out |
| `@update_validator` | `UpdateDB` | the same, on something that exists and is written again. One function may have both |
| `@before_create` (`async def f(self)`) | the `CreateDB` of what is new | on the server, before a write, for each new node in it of the class (the head, a nested document, an embedded object, a reified relation, an entity created on reference with `create_new`, its own head): may read the database through the models, and raise `PanglossWriteRefused(message, field=...)` (nothing is written; a 422 over the API, at the field if one is named, with the path of the node it is in, `["body", "clauses", 1, "text"]`; the same error in the SDK, with `path`) |
| `@before_update` (`async def f(self, previous)`) | the `UpdateDB` of what was there | the same, before a head is written again, for each node of the class that was in it, with `previous`, that node as it is now (found by its id in the head's `HeadView`, read before the write's transaction: one made meanwhile is refused by the version check). What is new in the update has its `@before_create`s: a node with no id (a `CreateDB`), and one given an id the head does not have (a worker's suggestion, every new part of a form several people edit), which is given as its `UpdateDB`. In either, `whole_write()` is the head being written and `nodes_of(whole_write())` every part of it with where it is: for a check of several parts together (`MatchesCriteria.check_the_places`) |
| a method, a `@property`, a `classmethod` or `staticmethod` | every model but the references (`ReferenceSet`, `ReferenceView`) | as methods do; in the stubs too. A relation there is a reference (`self.spouse.label` is there, `self.spouse.born` is not) |

Each is inherited (from a base class or a trait) and replaced by one of the same name. A `field_validator` of a relation is refused at `initialise()` (the field is a reference or a nested model there), and so is a method with the name of a field of the generated models or of an operation Pangloss gives them (`save`, `get`, `search`, ...). A `@computed_field` or a `model_config` of the class's own is a `PanglossModelWarning`: the generated models do not have them (`Person(...)` is `Person.Create(...)`, and what is read back is a `HeadView`). A `DBField` that a `@create_validator` fills in needs a default (`Annotated[int | None, DBField] = None`): the validator runs after the model's fields are validated. The write checks run in every write by the models: the API, a script, `bulk-load` (a record refused stops the load at its line). They run before the write's transaction, so two writes at once can both pass a check that each would fail after the other (two people of the same name, by a `@before_create` that looks): a rule that must hold whatever the timing is a database constraint.

## What the base classes add

- **`_CreateBase`** is the base of every `Create` model.
  - `_to_db_model()` builds the `CreateDB` instance, gives each node of it its path and semantic spaces (`propagate_context`, [semantic spaces](semantic-spaces.md)), and resolves `Fulfils` combinations.
  - A model validator applies [field bindings](relations.md#field-binding).
  - Document and Entity `Create` models get a `.save()` method, bound at initialisation to the database module.
- **`_UpdateBase`** is the base of every `Update` model. Like `_CreateBase`, it builds the `UpdateDB` instance with `_to_db_model()`, applies field bindings, and for Documents and Entities has a `.save()` bound to the database module. In `UpdateDB` unions, an entity that can be made on reference (`create_on_reference`) comes before its `ReferenceSet`, so that a new entity in an update is not mistaken for a reference to an existing one.
- **`_CreateDBBase`** has `type`, `id` (a `uuid7` is generated if missing), `semantic_spaces`, `context_path` (the path, stored as `meta.path`) and a `_labels` property that lists the class name, all parent classes (minus non-heritable traits and generic bases) and the kind (`"Document"`, `"Entity"`, ...). These become the node labels. What only the database has is filled in by the class's `@create_validator`s and `@update_validator`s (the `to_db`, `to_db_create` and `to_db_update` hooks that did it before were removed on 2026-11-08).
  - `_EntityCreateDBBase` also converts a URL `id` into a fresh UUID plus an entry in `urls`. (The database stores each URL as a node: see [the Memgraph backend](memgraph.md#graph-schema).)
- **`_ViewBase` / `_HeadViewBase`** convert `neo4j.time.DateTime` values to native datetimes and collapse single-valued relations (which the graph returns as one-item lists) into a single value.
- **`_ListItems[T]`** is the paginated list result: `results`, `count`, `page`, `page_size`, `next_page`, `previous_page`.

## The initialisation pipeline

`pangloss_models.initialise()` runs `ModelRegistry.finalise()`:

1. **Rebuild** every registered model with the full namespace so forward references resolve.
2. **Dependency order.** A stable topological sort over parent classes, generic arguments and annotations. Cyclic models (e.g. a Document with a relation to itself) are initialised in a separate pass.
3. **Field definitions** are built for every model in declaration order (`initialise_field_definitions`). Mistakes such as invalid relation targets raise `PanglossModelError`. A semantic space's `contents` gets its length here (`limit_contents`: at least one item, and one at most for a unary space), and the written models refuse what is outside it first, with a message that says why (the `before` validator `check_contents_length`, in `initialise_models/common.py`) ([semantic spaces](semantic-spaces.md#how-many-items-a-space-holds-)).
4. **Incoming relations** are worked out for Documents, Entities and ReifiedRelationDocuments.
5. **`ReferenceSet` / `ReferenceView`** models are created.
6. **`Create` + `CreateDB`**, then **`Update` + `UpdateDB`**, then **`View`**, then **`HeadView`** (and, for Entities, **`EditView`**). Each is first created empty and its fields are added afterwards, so models can refer to each other.
7. **`Where`** for each Document, Entity and Embedded model (`initialise_where_models`), all made before any is given its fields.
8. **Rebuild the action classes** twice so that models see the final versions of the models they reference.
9. **Bind the database.** `SETTINGS.STORAGE` names the storage backend (`pangloss_core.storage`). `ModelRegistry._bind_database_functions` (run after the models are built) takes its `operations` (the backend's `exposed_functions` module) and assigns the functions directly; sync and async both work:

   | Bound to | From `exposed_functions` |
   |----------|--------------------------|
   | `Document.get` | `get_document(cls, id)` |
   | `Entity.get` | `get_entity(cls, id)` |
   | `Document.delete` | `delete_document(cls, id)` |
   | `Entity.get_for_edit` | `get_entity_for_edit(cls, id)` |
   | `Entity.delete` | `delete_entity(cls, id)` |
   | `Document.undelete` | `undelete_document(cls, id)` |
   | `Entity.undelete` | `undelete_entity(cls, id)` |
   | `_DocumentCreateBase.save`, `_EntityCreateBase.save` | `create_head_node(instance, detail)` |
   | `_DocumentUpdateBase.save`, `_EntityUpdateBase.save` | `update_head_node(instance, detail, expected_version)` |
   | `Document.list`, `Entity.list` | `list_items(cls, search_terms, page_number, page_size, deep_search)` |

   A missing module raises `PanglossImportError`.

### How the five models are made

`Create`, `CreateDB`, `Update`, `UpdateDB` and `View` are made by one implementation, `initialise_models/builder.py`, driven by a `ModelKind` for each (`initialise_models/kinds.py`). A `ModelKind` is data: the base class for each kind of declared model, which models a relation offers (`Update` offers a new `Create` as well as an `Update`), how an entity is referred to (`ReferenceSet` to write, `ReferenceView` to read), whether bindings and descriptions apply, and when a field is optional. What the five do differently is therefore in one table, with the differences that look accidental marked `quirk` (see [Cleaning up initialise_models](code-reviews.md#2026-10-22-initialise_models-one-builder-for-the-generated-models-)).

The builder has two steps for a kind: `initialise_model` makes the empty model (named, with `type`, `label`, and `id` and `create_new` if the class can be given an id), and `add_fields` gives it its fields from the field definitions. A relation field's annotation (`relation_annotation`) is a union of what may be given for each type the relation allows: for an entity, a reference and, if the class allows it (`create_on_reference`), the entity itself; for a document, its model for this kind, made again with the parent's bindings if there are any (`build_bound_model`); for a generic wrapper such as `InRole[Person]`, a model made for that use (`build_generic_model`). The modules `initialise_create_model.py`, `initialise_update_model.py` and the like are the entry points the registry calls.

`ModelRegistry._reset()` clears all registrations and the models made for bindings and generics; the tests call it before every test. Calling `initialise()` again is harmless: models that exist are not made again, and the incoming relations are worked out afresh.

## Exceptions

| Exception | Raised when |
|-----------|-------------|
| `PanglossInitialisationError` | Registry or field-definition misuse, e.g. instantiating `ModelRegistry` |
| `PanglossModelError` | The user's model declaration is invalid, including a field of an [unsupported type](relations.md#field-kinds) |
| `PanglossMetaError` | Invalid `_meta` combination (e.g. `create_on_reference` without `create_with_id`) |
| `PanglossImportError` | The database module cannot be found |
| `PanglossAwaitingInitialisation`, `PanglossInternalError`, `PanglossRuntimeError` | Defined; used for internal states |
| `PanglossWriteError` | Base class of the errors below. A write was rejected and **nothing was written** |
| `PanglossNotFoundError` | The Document or Entity being updated does not exist, or is not of the given type |
| `PanglossReferenceError` | An existing entity that is referred to does not exist, or is not of a type allowed in that field |
| `PanglossConflictError` | An id given for a new object is already in use, or (in an update) belongs to a different document |
| `PanglossVersionConflictError` | An update said which version it was based on (`expected_version`), and that is not the latest: it has been updated since. Has `current_version` |
| `PanglossUserNotFoundError` | The user doing the write (`current_request_username`) has no `PGUser` node |
| `PanglossNotDeletableError` | A document nested in another document cannot be deleted: only head documents can |
| `PanglossEntityInUseError` | An entity that is referred to cannot be deleted. It **has been marked** for deletion (the one write error that leaves a change), and has `entity_id` and `referenced_by` |
