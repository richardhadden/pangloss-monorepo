# Finding an item by more than its label

A search of a class reads the labels of its items. Often that is not enough. Charlemagne is called "Karolus" in one
source and "Carolus Magnus" in another, and neither is his label. This page shows how to make a search find him by
those names too. The design, with measurements, is in
[implementation_docs/search-text.md](../../implementation_docs/search-text.md).

## 1. Mark the fields

`Searchable()` marks a field of text as something a search of the class reads besides the label. It goes on a field of
the item itself: text, optional text, or a list of text.

<!-- example: searchable -->
```python
from typing import Annotated

from pangloss_models import Document, Entity, Searchable


class Person(Entity):
    aliases: Annotated[list[str], Searchable()] = []


class Source(Entity):
    siglum: Annotated[str | None, Searchable()] = None
```

`Searchable(of="named")` marks text that a document says *of an entity*. The field is on the document; `of` names the
relation that reaches the entity. So a naming makes its names count for the person it names:

<!-- example: searchable -->
```python
class Naming(Document):
    named: Person
    first_name: Annotated[str | None, Searchable(of="named")] = None
    family_name: Annotated[str | None, Searchable(of="named")] = None
```

The relation may reach the entity through wrappers: a reified relation, a semantic space, a `WeightedAlternative`. Each
entity it reaches gets the words. With `pangloss-library` installed, the `text` of `IdentificationFromText` and of
`IdentificationByToolchainFromText` is already marked this way: what a source wrote finds the person identified, even
before anyone confirms a toolchain's guess.

`initialise()` checks the markers. A field that is not text, or an `of` that names no relation to an entity, is an
error that names the class and the field. Markers are not data: adding or removing one is no migration.

## 2. What a search then finds

Three searches read the marked text, when the class (or a class below it) has any:

- the list of a class with words (`Person.list(search_terms="karolus")`, `GET /api/Person?q=karolus`, the search box of
  a list page);
- autocomplete (`Person.autocomplete("karolus")`, `GET /api/autocomplete?q=karolus&type=Person`, the search of a field
  in a form);
- search-everything with a type (`GET /api/search-everything?q=karolus&type=Person`, the quick search once a type is
  chosen).

An item is found if each word typed is in its label or in its search text. One word may be in the label and another in
an alias: "charlem karolus" finds Charlemagne. What has every word in its label comes first.

An item whose label lacks a word says what it was found by. The words are the stored ones, in lower case and without
accents, at most five:

<!-- example: searchable -->
```python
page = await Person.list(search_terms="karolus")
page.found_by        # {"<Charlemagne's id>": ["karolus"]}, or None when every label has every word
```

```sh
curl 'http://localhost:8000/api/autocomplete?q=karolus&type=Person'
# {"results": [{"type": "Person", "id": "…", "label": "Charlemagne", "foundBy": ["karolus"], …}], …}
```

The interface shows them small, after the item's chip: `Charlemagne  found by "karolus"`.

A search of everything with no type, the deep search and the structured search read labels only, as before.

## 3. Keeping the text current

An item's own marked fields are stored with it, in the same write. Nothing more is needed for them.

What documents say of an entity is collected by a **worker**. It runs inside the API server (`pangloss run`), and is
woken by every write of a document that can say such text. So a person is found by a new naming a moment after the
naming is saved, not in the same instant. To run the worker in a process of its own, set
`SEARCH_TEXT_WORKER_IN_SERVER = False` and run:

```sh
pangloss search-text worker
```

Run a **rebuild** when the text in the database cannot be current:

- after you add, remove or change markers on models that already have data (removing every marker too: the rebuild
  takes away the text they left);
- after `pangloss migrate` has applied a migration that changes data or models (anything but indexes and
  constraints), on models with markers: a migration that moves or renames a marked field's values leaves the stored
  text as it was, so every such migration marks the search text as needing a rebuild;
- after upgrading to a version of Pangloss with this feature, on a project with data.

A bulk load (`pangloss memgraph bulk-load`, `pangloss neo4j bulk-load`) runs the rebuild itself at its end, and says
so. `pangloss migrate` says, after applying migrations, when a rebuild is due and why; it does not run it, since on a
large database that takes time. An admin can also run it from `/admin` (the job "Search text: rebuild", offered when
the models have search text), where a line by the job says whether the search text is up to date, and why not, when it
was last rebuilt, and how many documents wait for the worker.

```sh
pangloss search-text status     # what is waiting, and whether a rebuild is due, and why
pangloss search-text rebuild    # writes all of it again; safe to run twice, and beside the server
```

The server says at start, in a warning, when a rebuild is due: the markers have changed since the last rebuild, a
migration was applied since, or the text was never built and there is data. Searches still work in
the meantime; they find less than they should.

## 4. Who finds what

A reader who is not logged in does not see unpublished documents (with `pangloss-review`). They do not find a person
by a name that only an unpublished document gives, either. Someone logged in does. A deleted document says nothing to
anyone. A naming inside a denied or hypothetical space still counts: the search leans towards finding, and the reader
sees the naming it came from.
