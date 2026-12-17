# Zotero items as sources and as subjects 🚧

**Status: decided and built (option C), tested against a fake Zotero.** It is the modelling question that [the
Zotero package](zotero.md) depends on. The build differs from the first draft below in four places, marked
**Built:** and listed in "Decided".

## The problem

A Zotero item (a book, a letter, a charter) has to do two jobs:

- **Be the source of a factoid.** `Factoid.source` points at it, with the page (`AtPage[Source]`).
- **Be the subject of a factoid.** "This letter was sent from X to Y", "it was signed by Z", "it was written
  in 1342": the letter is what the statements are *about*, and a statement refers to an entity.

The old plugin made every `Factoid.source` point to a `ZoteroEntry` and nothing else. The strategy so far for the
second job is a separate `TextObject` entity with a link to the Zotero object. That works, but there are then two
nodes for one letter, and the question is whether they can be one.

Constraints from how Pangloss stores things (all checked in the code and docs, not assumed):

1. **A node has one class.** Its labels are its class, all its parent classes, its traits and its kind
   (`labels_for_model`), and the reader takes the first label as the class. The class is fixed when the node is
   created; the only way to change it afterwards is a migration (`RenameModel`, `AlterModelLabels`), which
   changes every node of a model, not one.
2. **A relation to a class accepts its subclasses**, and a relation to a trait accepts any class that has it.
3. **An entity can be given a URL as its id**, which is a node (`PGUrl`) with a uniqueness constraint, and a
   document's payload can *name* an entity by that URL and have it created if it does not exist yet
   (`create_on_reference` with `create_new`: a convenience for uploading data in batches; the entity is still its own
   head node, not part of the document). So an entity can exist before its data does.
4. **An update replaces the whole tree under the head node** and writes a new version. Anything written to an
   entity by something other than the user is overwritten by the user's next update unless it is in what they
   send back, and the sync would overwrite the user's relations if it used `Update` carelessly.
5. **`Fulfils` does not help.** It lets a class supply what another requires, so a payload can be written as
   both; it is decided by the content of one write, not a way of joining two existing nodes.

## The options

### A. Two nodes, linked (the current strategy)

```python
class ZoteroObject(Entity): ...            # plugin-controlled
class TextObject(Entity):
    zotero: ZoteroObject | None = None     # the link
class Factoid(Document):
    source: AtPage[ZoteroObject | TextObject]
```

- ➕ Nothing new to build; the plugin owns `ZoteroObject` completely.
- ➖ One letter is two nodes. A factoid whose source is the `ZoteroObject` and a statement about the `TextObject`
  refer to different nodes, so "everything about this letter" needs a query that follows the link both ways.
- ➖ Nothing stops two `TextObject`s pointing at one `ZoteroObject`, or none at all being made for a letter that
  needs one.
- ➖ The interface has to explain the pair to the user.

### B. Two nodes, one trait

Both carry a trait `Citable`, and `Factoid.source` is `AtPage[Citable]`. This lets the source be either, without a
union that lists them. It is A with a nicer type: it removes the union and none of the other costs.

### C. One class: the Zotero fields are on the project's own class (recommended)

The package does not own a class that projects link to. It gives an **abstract base with the Zotero fields**,
and the project's text class is built on it:

```python
from pangloss_zotero import ZoteroBacked

class TextObject(ZoteroBacked):
    """Anything that is a text: a letter, a chronicle, a charter"""
    # (project fields: language, repository, shelfmark ...)
```

`ZoteroBacked` is an abstract `Entity` with `zotero_url`, `zotero_key`, the library, the version, `item_type`,
`citation`, `bibliography`, `csl_json`, and so on; **all optional**, so a `TextObject` made by hand has none of
them. The sync writes items as the class that stands for their type (`_zotero_meta`, below; `ZoteroObject`, a concrete
class the package ships for projects that want nothing else).

Then:

- **Source and subject are the same node.** `Factoid.source: AtPage[TextObject]`; a statement about the letter
  refers to the same `TextObject`.
- **Not every `TextObject` is from Zotero.** Those made by hand have no key. The interface shows the citation
  where there is one.
- **What differs between kinds of text goes in statements, not in subclasses.** "Sent from X to Y" and "signed by
  Z" are factoids about the one `TextObject`; so no per-type `Letter` subclass is needed to hold a sender field,
  and nothing needs to change class when Zotero's item type is changed.
- **The entity id is the Zotero URL** (`https://www.zotero.org/groups/<id>/items/<key>`). Uniqueness is then
  guaranteed by the existing constraint, and a factoid uploaded before the sync has run can name the source by
  that URL: the stub is created, and the sync fills it in later. (This is what batch uploads of data from other
  places already do for people and places.)

The cases the question raised:

| Situation | What happens |
|-----------|--------------|
| A Zotero item is synced, and nobody has used it yet | A `TextObject` is created from it |
| A factoid names the item by its URL before it is synced | A stub `TextObject` (URL id, a label) is created from the payload; the sync finds it by the URL and fills in the Zotero fields |
| A user makes a `TextObject` by hand, and later wants it to be a Zotero item | They give it the item's `zotero_url` (the interface offers a search of the library). If the sync has not seen the item, it adopts the node; if the sync **has** already made a node for it, there are two nodes for one thing (below) |
| A text that is not in Zotero | A `TextObject` without Zotero fields |
| The Zotero item is deleted | The node is kept, flagged `removed_from_zotero`; it is not deleted (it is probably cited) |

**The one hard case is two nodes that turn out to be one**: a hand-made `TextObject` whose Zotero item the sync had
already created. Pangloss has no *merge entities* (re-point every incoming relation, the `PGUrl`s and the history
of one to the other, and delete it). Avoiding the case is cheap: the interface lets the user *pick* an imported
item to link to, instead of asking them to type a URL, and the sync report lists likely duplicates (the same
title). A general merge is worth building, but it is a feature of its own (it would serve people and places too),
so it is not a part of this design. **Built:** `POST /api/zotero/link` links a node made by hand to an item (refusing
an item that is a node already), and `pangloss zotero check` does not yet look for duplicates. See the open questions.

- ➕ One node; no link to maintain; the id is the same URL everywhere; works with batch uploads.
- ➕ Needs nothing from the model system that does not exist.
- ➖ The Zotero fields sit on the user's class, so they are editable in a form unless something stops it
  (see "Fields the sync owns", in [the package plan](zotero.md)).
- ➖ The project must name its class in a setting, and changing the class later is a migration (`RenameModel` and
  `AddField`: which is available, and does the whole set at once, which is what is wanted here).

### D. One node, promoted in place

Keep a package-owned `ZoteroObject`, and let a user turn a given one into a `TextObject` by adding labels and
changing its `type`: `pangloss zotero promote <key> --as TextObject`.

- ➕ Exactly what the question asked for ("make my TextObject also be the ZoteroObject, the latter already
  existing").
- ➖ Nothing in the models supports a node changing class. It would be a new operation in the write path (labels,
  `type`, `head_node_type` of what it owns, the history's idea of what it was), the node's views would have to be
  those of the new class, and the sync would have to keep to its own properties for ever after. It is the most
  invasive option, for a case that C removes by not having two classes.

## Recommendation

**C**, with the sync writing a class the project chooses, and the entity id being the Zotero URL.

It answers "one and the same object" without a new operation in the models, "not all text objects are Zotero
objects" with optional fields, and "the Zotero object has already been created" by never having two classes to
begin with. The cost is a field-protection question (below) and the unmerged-duplicate case.

If a project would rather keep the plugin's class apart (it does not want Zotero fields on its own classes), the
package's concrete `ZoteroObject` is option B: claim no types, give `TextObject` an optional
`zotero: ZoteroObject`, and use a trait if the source relation should accept both. Nothing in C stops that.

## Decided

### Subclasses of the text class

A project may have `Letter(TextObject)`, `Book(TextObject)` and so on. They inherit the Zotero fields and their
protection, a relation to `TextObject` accepts them, and they can have fields only a person fills in. What Zotero
knows of the item stays in `zotero_data`, not in typed properties on the subclasses.

**Built:** the class for an item type is declared **on the class**, by a meta slot, not in a settings mapping (there
is no `ZOTERO_MODEL`):

```python
class Atlas(TextObject):
    _zotero_meta = ZoteroMeta(item_types=[ZoteroItemType.BOOK])      # an enum of Zotero's types
```

- **Nothing is guessed.** A type claimed by two classes needs exactly one to say `default=True`; a subclass that only
  inherits the slot does not claim the types (`declared_slots`); a declaration that says nothing, or on an abstract
  class, is an error. All raised at start, naming the classes.
- **A type no class claims** is written as the class with `ZoteroMeta(fallback=True)` (at most one), or else as the
  package's `ZoteroObject`. Every item is imported. (The first draft here said an unclaimed type would be skipped
  and reported; importing it as the fallback was preferred.)
- **Zotero may have the type wrong** (a book entered as a document). The person says what it is on the node
  (`item_type_override`), and that is what a class is asked about when a node is linked to an item
  (`accepts`). Linking an `Atlas` to a Zotero letter is refused unless the person says it is a book.
- **The class is fixed when the node is created** (decided; it is how Pangloss stores nodes. *Since 2026-11-05 a person
  can change it, by hand: [below](#turning-an-item-into-a-project-class-by-hand-).*) An item whose type later
  changes in Zotero keeps its class and takes the new `item_type`; a stub made from a factoid's payload keeps the class
  that payload gave it. The sync fills in either and never changes a class. A way to change one node's class (option D)
  is not needed for a first version.
- The `creators` are one text, "Last, First; Last, First" (**Built:** not a list, which Pangloss makes required in every
  `Create`).

### Fields the sync owns are read-only

**Built:** `ZoteroBacked` has `_protect_meta = Protection(read_only=(...), delete_only_if="removed_from_zotero")`, a
slot of the models (a subclass **adds** to its parents' protection), and the **API** refuses (403) a create that sets
those fields, an update that changes their stored values (the form sends back what it was given, so it still works),
and a delete of an item that is not flagged. The sync writes through Python and is not stopped: code that writes
through Python is trusted. The SDK goes through the API and is covered. **Not built:** the exported models do not
carry the flag yet, so the interface cannot show the fields read-only. Not specific to Zotero.

### Deletion

Deleting in Pangloss never removes anything: the node is flagged, its id and URL stay taken, and it can be
undeleted. An entity that something refers to is not deleted, only marked. The rules follow from that, and **do not
depend on the class** (a bare `ZoteroObject` and a `Letter` are treated alike); what matters is whether the item is
used.

| Event | What happens |
|-------|--------------|
| The item is **in Zotero's trash** | Flagged `removed_from_zotero`, nothing else. It can come back, and then the flag is cleared |
| The item is **deleted for good** in Zotero, and nothing refers to it, and no person has edited it | Deleted (flagged deleted, hidden everywhere) |
| The same, but something refers to it, **or a person has edited it** (added fields or relations of their own) | Kept, flagged `removed_from_zotero`. The citation stays, so what cites it still reads |
| An item that was deleted by the sync **appears again** (restored in Zotero, or the key reused) | Undeleted, and its fields written again. (It has to be: the id is still taken, so a new node cannot be made.) |
| A **user deletes** a Zotero-backed node | Refused by the API, unless `removed_from_zotero` is set. It would only be made again, or undeleted, by the next sync. A user who wants it gone removes the item in Zotero |
| A user deletes a text object that has **no Zotero fields** | As for any entity |

"Edited by a person" is read from the node itself: each sync write sets `zotero_synced_entity_version` to the version
it makes (the sync is the user `zotero_sync`), and any other version means a person edited. The refusal of a delete is
`delete_only_if` of the protection above.

## Open questions

1. **A merge of two entities** (re-point relations, URLs, history; delete the second). Needed for the duplicate
   case; wanted generally. Decide whether to build it before or after the package.
2. **Reading a subclass through its parent.** Was a fault (`Model.get` on a parent class raised for a node of a subclass),
   **fixed**: it gives the subclass's view, the API's `GET /api/TextObject/{id}` answers with it (and `Content-Location`),
   and `/edit` redirects to the subclass's route. See [Defining models](models.md).
3. **Existing nodes with the wrong class** (the mapping changed, or the item type did): only reported for now. A
   way to change one node's class would be a new operation in the write path; wait to see how often it is wanted.
4. **Should `Factoid.source` point at the text object or at a Zotero item?** With C these are the same, but the
   demo's `Source` entity is already that class: the demo's `Source` becomes the `ZoteroBacked` one, or stays and
   the demo gains a `TextObject`. Decide when the demo is brought along.
5. **Several libraries** (a personal one and a group). The key is only unique in a library, which is why the id is
   a URL that has the library in it; `zotero_library` is a field of the item. Whether they can share a class is
   fine; whether a project can have items from two libraries with different classes needs a table per
   library (the table is global now).

## Turning an item into a project class by hand ✅

**Status: built 2026-11-05** (the routes: [the package](zotero.md#turning-an-item-into-a-book-by-hand)). Choosing the class by the Zotero type (`_zotero_meta`, above) is kept, but it is not
enough on its own: Zotero's type cannot always be trusted, and a book that is only a secondary source (a work of
historiography) must not appear as if it were a historical object. So a person decides, in the interface, that an
item is a `Book` (a project class built on `ZoteroBacked`), and it stays a Zotero item: the sync keeps its Zotero
fields up to date.

The usual set-up: no project class claims the types, so every item comes in as `ZoteroObject` (or the class that says
`fallback=True`); a person makes the ones that matter into a `Book`, a `Letter` and so on.

### Decided (the user, 2026-11-05)

1. **The class changes in place** (option D above, after all): the item's node becomes a `Book`, keeping its id, its
   URLs and everything that refers to it. This is a general operation of the models, not of this package:
   `Book.Update(...).save(expected_version=v, changing_class_from=ZoteroObject)`. It is refused if something refers to
   the node through a relation that cannot hold the new class.
2. **Linking a hand-made `Book` to an item that is already a node keeps the node that something refers to**, so that
   nothing is re-pointed. If only the item is referred to, the item becomes the `Book` (in place, as in 1) and takes
   the hand-made one's fields and URLs; the hand-made node is deleted. Otherwise the `Book` takes the item's fields
   and URL, and the item's node is deleted. If both are referred to, it is refused, saying what refers to each.
   (References are edges to a node: a URL is looked up when a reference is written, so moving a URL does not move
   them. Storing references by URL instead was considered and not chosen: it changes how every relation is stored.)
3. **Unlinking splits**: the `Book` keeps its id, its own fields and everything that refers to it, and loses the
   Zotero fields and URL; the item is written again at once as a new node of the fallback class, with its URL.
4. **A new `Book` can be based on an item**: on the new-item form a person picks an item, the form is filled in from
   it and says which item it is based on, and Save turns that item into the `Book` with what the form holds (so a
   `Book` with required fields of its own works).

### Rules (my choices, to be confirmed)

- What can be turned into a `Book`, or merged with one, is an item of the **fallback class** (`ZoteroObject` unless a
  class says `fallback=True`): one that has a project class already has been decided ("refuse if it has already
  happened"). The target is any concrete `ZoteroBacked` class other than the fallback.
- The fields the sync owns come from the item, never from the form (the form shows them, the server ignores them).
- `accepts` still applies: a `Book` that declares item types can only be an item of one of them, unless
  `item_type_override` says otherwise. A class that declares none accepts any.

### Parts

| Where | What |
|---|---|
| `pangloss-cypher` (`replace_head_node`) | `changing_class_from`: the head must be of that class exactly; every relation that refers to it must accept the new class (`PanglossClassChangeError`); the old class's labels are taken off. Conformance tests, both backends |
| `pangloss-models` (`hooks.WriteEvent`) | `changed_class_from`, so that history can tell |
| `pangloss-history` | The history of a node that changed class has the versions from before; restoring one of them is refused, saying why |
| `pangloss-zotero` (`adopt.py`) | `base_on`, `link` (now with the merge), `unlink`; routes `POST /api/zotero/base-on`, `/link`, `/unlink` |
| `interface-core` | General hooks, `newItemActions` (the console of the new-item form) and `newItemFields` (rows first among its fields, on its page and in a relation's dialog), given the form (read, set, and replace how it is sent); fields `readOnly` by `Protection` are not on forms |
| `pangloss_zotero/interface` | A module: the *Zotero item* row on the new form of a Zotero class; *Link to Zotero* and *Unlink* in the console of such an item |

### As built

As planned, with these details:

- `changing_class_from` checks what refers to the entity **inside the update's transaction**: it reads the incoming
  relations as the old class before the write and as the new class after it (`fetch_incoming_relations`, which is what
  the `HeadView` shows), and rolls back if anything is missing. So a relation through reified relations is judged as a
  read would judge it. Only an entity changes class.
- `pangloss-history`: the history of the node lists the versions from before (each says its `model`); restoring one of
  them is refused (`class-changed`); the history is found by the class the node is now.
- The interface module (`pangloss_zotero/interface`): the *Zotero item* row (*Find in the library*) on the new form of a
  target class, on its page or in a relation's dialog, fills in the label, shows the item as a chip with ✕, and sends Save
  to `base-on`. The fields the sync owns are not on any form (they are `readOnly`): Save takes them from the item; *Link to Zotero*
  (a search of the fallback class, or an address) and *Unlink* (asks first) are in the console of the item's page and of
  its form (the form is read again afterwards, and says so). After a merge that kept the item's node, the page goes to
  it (another id). ✅ (2026-12-16) Which classes are targets, and which is the fallback, is in the export the interface
  is given (`hooks.definition_extras`: `extras.zoteroTarget`, `extras.zoteroFallback`, from
  `pangloss_zotero.mapping.definition_extras`), and the console action `applies` only to a target: on the page of any
  other class its code is not fetched and nothing is read; on a target's it reads only the item. The *Zotero item* row
  of a new form reads the same from the export (since 2026-12-16), and asks the API nothing until an item is looked
  for: the interface no longer reads `GET /api/zotero/classes`, and the route was removed 2026-12-17 (no client was left: not
  the interface, not the SDK).
- `Create` takes no `urls`: a hand-made `Book` gets URLs of its own only by an update.
- Not done: a test that classes of earlier tests do not leak into a
  relation to `ZoteroBacked` (they stay its subclasses after the registry is emptied: the tests name the classes).

## The list and page of items ✅

The page of an item (`ZoteroItemPage`, `item_page` of `ZoteroBacked`) shows its title, creators by role, URL, language and
when it was synced, then what any item page has, without the fields the sync writes.

The list of the classes the sync fills (`ZoteroBacked`, the fallback, a class with `_zotero_meta`) shows at first only the
items that something refers to, with *Show all* / *Show used* beside the search (`?all=1`) and a bubble with how many things
refer to each. `ZoteroBacked` says so with `Usage(include_only_when_referenced=...)`, which is general and which
`InterfaceMeta(list_used_only=...)` follows unless it is set, over `used_only` and `use_counts` of `Model.list`,
`Model.search` and their routes. The RDF dump follows it too, with no knowledge of Zotero. A class only made by hand
(the demo's `Book`) is not affected.

Measured 2026-11-09 (Memgraph, 691k nodes, 18,571 items of which 7,117 used): the filter and all the counts of the class
90 ms, the counts of a page of 50 items 9 ms. It grows with the number of items and of their edges.

The bar has one link for Zotero: `ZoteroBacked`, named *Zotero Item* / *Zotero Items* (`translations/models.jsonc`). `interface_config.py`
keeps `ZoteroObject` and `ZoteroLibrary` off it; their pages are still at their addresses.
