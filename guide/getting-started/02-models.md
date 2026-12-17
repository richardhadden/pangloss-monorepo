# 2. Your first models

Open `letters/models.py` and replace its contents with:

```python
from pangloss_models import Document, Entity


class Person(Entity):
    """Someone who wrote or received a letter"""

    name: str


class Place(Entity):
    name: str


class Letter(Document):
    """A letter, from one person to another"""

    text: str
    sent_by: Person
    sent_to: Person
    sent_from: list[Place]
```

That is all the code you write for the data model. Here is what it says.

## Two kinds of model

- An **`Entity`** is a real-world thing that other records refer to: a person, a place, a group. Many letters mention the same Ada Lovelace, and they should all point at the *one* `Person`. An entity exists on its own.
- A **`Document`** is a record: a letter, a statement, a claim. It can contain nested documents, and it refers to entities.

There are other kinds ([Defining models](../../implementation_docs/models.md) has them all); these two are enough to start.

A class's name is what its records are stored and found by (and its address in the API), so each name is one class
in the whole project, the installed apps' classes included: a second `Person` in another module, or a class of your own
named as an app's is (`Date` with `pangloss-dates` installed), is refused where it is declared, and `pangloss check`
shows it at that line. Give it another name.

## Fields

`name: str` and `text: str` are **literal** fields: a plain value stored on the node. Besides `str` you can use `int`, `float`, `bool`, `Decimal`, `date`, `datetime`, `time`, `timedelta`, `UUID`, pydantic's URL and email types, enums, `Literal["a", "b"]`, a `TypedDict`, and lists (or sets, or tuples) of these. `X | None` makes a literal optional, and a default (`year: int = 0`) means it can be left out, as in any pydantic model. A `datetime` with a zone is given back at the offset it was written at (`+02:00`, not the zone's name), and searched and ordered by its instant; an offset with seconds, a list with datetimes with and without a zone together, and a `time` with a zone, are refused. Constraints work as in pydantic too: `Annotated[int, Ge(1)]`, `Field(pattern=...)`, `PositiveInt`.

`sent_by: Person` is a **relation**: a field whose type is another model. It is stored as an edge from the letter to the person, and the person is *referred to*, not copied. Every `Letter` must have exactly one `sent_by` and one `sent_to`.

`sent_from: list[Place]` is a relation that can be empty or have several places. A relation can also be optional: `sent_from: Place | None` would be one place, or none.

Validators, constraints, methods and properties work as in pydantic; [Checking data, working things out, and methods](../validation/README.md) shows each, and what Pangloss adds.

Every Pangloss object also gets a `label` (a short human-readable name, required) and an `id` (generated), without you declaring them.

## What was generated

Each class gives you more than itself. After Pangloss reads your models, `Letter` has:

| | |
|---|---|
| `Letter.Create` | The model for making a letter: the fields you wrote, plus `label`. Relations are given as references (`{"type": "Person", "id": ...}`) |
| `Letter.Update` | The same, for replacing one |
| `Letter.HeadView` | What you get back when you read a letter: your fields, with each relation as a short summary of the thing it refers to, and a `meta` (who created it and when) |
| `Letter.get(id)`, `Letter.list()`, `Letter.delete(id)` | Reading and deleting |

The same goes for `Person` and `Place`. You will use these in [part 4](04-data.md), and the REST API is made from them in [part 5](05-api.md).

## A note on types

You can also ask for type stubs, so that your editor completes `Letter.Create(...)` and knows what `get` returns:

```console
$ pangloss make-stubs
```

It writes `letters/models.pyi` next to the models. Run it again when you change them.

Now the database has to learn about these models: [part 3](03-database.md).
