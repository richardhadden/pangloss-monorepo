"""A document's `ReferenceView` has the same `meta` wherever it is made (implementation_docs/models.md, "What a
reference's `meta` holds"): `is_head_node` true for a head and false for what is nested in one; `head_node_id` and
`head_node_type` null for a head, and the head's for what is nested; `published` and `review_status` those of the head;
`created_when` and `updated_when` what was read, never "now" by default. The places: `save()`, a list (plain, in an
order, searched by words, deep), a structured search, what refers to an entity, and "Similar"."""

import contextlib
from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, Match, initialise

pytestmark = pytest.mark.asyncio(loop_scope="session")

DEFAULT_USER = "pangloss_default_user"


def models(reviewed: bool = False, plain: bool = False):
    class Person(Entity):
        pass

    class Statement(Document):
        about: Person

    if reviewed:
        from pangloss_review import ReviewMeta

        class Factoid(Document):
            _review_meta = ReviewMeta(reviewable=True)
            concerns: Person
            statements: list[Statement]

    else:

        class Factoid(Document):
            concerns: Person
            statements: list[Statement]

    if plain:
        # (a class that is not reviewed, for a reviewed document to become)
        class Plain(Document):
            concerns: Person
            statements: list[Statement]

    initialise()
    return Person, Statement, Factoid


async def made(Person, Factoid):
    person = await Person.Create(label="Ann Smith").save()
    factoid = await Factoid.Create(
        label="Ann in Vienna",
        concerns={"type": "Person", "id": person.id},
        statements=[
            {
                "type": "Statement",
                "label": "Ann was in Vienna",
                "about": {"type": "Person", "id": person.id},
            }
        ],
    ).save()
    return person, factoid


def creators(meta) -> list[str]:
    return [creator.username for creator in meta.created_by]


def assert_head(meta, *, published=True, review_status=None):
    assert meta.is_head_node is True
    assert meta.head_node_id is None
    assert meta.head_node_type is None
    assert creators(meta) == [DEFAULT_USER]
    assert meta.created_when is not None
    assert (meta.published, meta.review_status) == (published, review_status)


def assert_nested(meta, factoid_id, *, published=True, review_status=None):
    assert meta.is_head_node is False
    assert meta.head_node_id == factoid_id
    assert meta.head_node_type == "Factoid"
    assert creators(meta) == [DEFAULT_USER]
    assert meta.created_when is not None
    assert (meta.published, meta.review_status) == (published, review_status)


async def similar(*ids) -> dict:
    """What "Similar" gives of each (`pangloss_vectors.views`: the reference views of what it found), read as the
    reference view of its class"""
    from pangloss_models import ModelRegistry
    from pangloss_vectors.views import reference_views

    found = await reference_views([str(i) for i in ids], see_unpublished=True)
    return {
        id: ModelRegistry.all_models()[view["type"]].ReferenceView.model_validate(view)
        for id, view in found.items()
    }


@no_type_check
async def test_a_head_document_and_a_nested_one_have_the_same_meta_everywhere(
    clear_database,
):
    Person, Statement, Factoid = models()
    person, factoid = await made(Person, Factoid)

    # save(): a head, never updated
    assert_head(factoid.meta)
    assert factoid.meta.updated_by is None
    assert factoid.meta.updated_when is None

    # an update's save: a head, with its creation as it was read and the update
    read = await Factoid.get(factoid.id)
    changed = await Factoid.Update.model_validate(
        {**read.model_dump(), "label": "Ann in Wien"}
    ).save(expected_version=1)
    assert_head(changed.meta)
    assert changed.meta.updated_by == DEFAULT_USER
    assert changed.meta.updated_when is not None
    statement_id = read.statements[0].id

    heads, nested = [], []

    # lists: plain (the newest first), in an order, by words, deep
    for listed in (
        await Factoid.list(),
        await Factoid.list(order="recent"),
        await Factoid.list(order="label"),
        await Factoid.list("wien"),
        await Factoid.list("wien", deep_search=True),
    ):
        [item] = listed.results
        assert item.id == factoid.id, listed
        heads.append(item.meta)
    for listed in (
        await Statement.list(),
        await Statement.list(order="recent"),
        await Statement.list("vienna"),
        await Statement.list("vienna", deep_search=True),
    ):
        [item] = listed.results
        assert item.id == statement_id, listed
        nested.append(item.meta)

    # a structured search (it finds heads)
    [found] = (await Factoid.search(Match())).results
    heads.append(found.meta)

    # what refers to an entity: the head and the document nested in it
    referring = await Person.get(person.id)
    [holder] = referring.concerns_reverse
    assert holder.id == factoid.id
    heads.append(holder.meta)
    [part] = referring.about_reverse
    assert part.id == statement_id
    nested.append(part.meta)

    # "Similar"
    seen = await similar(factoid.id, statement_id)
    heads.append(seen[str(factoid.id)].meta)
    nested.append(seen[str(statement_id)].meta)

    for meta in heads:
        assert_head(meta)
    for meta in nested:
        assert_nested(meta, factoid.id)

    # (the head's record of creation is the one record, read alike everywhere)
    assert len({meta.created_when for meta in heads}) == 1


@no_type_check
async def test_what_save_gives_of_a_create_says_the_time_a_read_gives(clear_database):
    """`created_when` of what `save()` gives is the time of the record of creation, which every read gives, not the
    end of the save; of an entity, of a document, and of each head `create_heads` makes"""
    from pangloss_models import create_heads

    Person, Statement, Factoid = models()
    person, factoid = await made(Person, Factoid)

    assert person.meta.created_when == (await Person.get(person.id)).meta.created_when
    assert (
        factoid.meta.created_when == (await Factoid.get(factoid.id)).meta.created_when
    )
    [listed] = (await Factoid.list()).results
    assert listed.meta.created_when == factoid.meta.created_when

    other, again = await create_heads(
        Person.Create(label="Bob Jones"),
        Factoid.Create(
            label="Bob in Graz",
            concerns={"type": "Person", "id": person.id},
            statements=[],
        ),
    )
    assert other.meta.created_when == (await Person.get(other.id)).meta.created_when
    assert again.meta.created_when == (await Factoid.get(again.id)).meta.created_when


@no_type_check
async def test_what_refers_to_an_entity_says_whether_its_head_is_published(
    clear_database,
):
    """(as a list does: `published` and `review_status` of the head, for it and for what is nested in it)"""
    Person, Statement, Factoid = models(reviewed=True)
    person, factoid = await made(Person, Factoid)
    statement_id = (await Factoid.get(factoid.id)).statements[0].id

    referring = await Person.get(person.id)
    [holder] = referring.concerns_reverse
    [part] = referring.about_reverse
    assert_head(holder.meta, published=False, review_status="unchecked")
    assert_nested(part.meta, factoid.id, published=False, review_status="unchecked")

    [listed] = (await Factoid.list()).results
    assert_head(listed.meta, published=False, review_status="unchecked")
    [listed_part] = (await Statement.list()).results
    assert listed_part.id == statement_id
    assert_nested(
        listed_part.meta, factoid.id, published=False, review_status="unchecked"
    )
    [found] = (await Factoid.search(Match())).results
    assert_head(found.meta, published=False, review_status="unchecked")


async def people(db_driver) -> None:
    from .helpers import DATABASE_NAME

    for name in ("ann", "bob"):
        db_driver.execute_query(
            "MERGE (:PGUser {username: $username})",
            parameters_={"username": name},
            database_=DATABASE_NAME,
        )


@contextlib.contextmanager
def as_user(username: str):
    from pangloss_users import current_request_username

    token = current_request_username.set(username)
    try:
        yield
    finally:
        current_request_username.reset(token)


def stored(meta) -> tuple:
    """What a save says that the next read says too"""
    return (meta.published, meta.review_status, creators(meta), meta.uploaded_by)


@no_type_check
async def test_save_gives_what_the_write_stored_and_the_next_read_says_the_same(
    clear_database, db_driver
):
    """`save()` of a create and of an update gives `published`, `review_status` and `uploaded_by` as the write stored
    them (implementation_docs/models.md, "What a reference's `meta` holds"): a new document of a reviewed class is
    unpublished and unchecked, an update by another user keeps that and says who uploaded the item, an update that
    asks for a status has it, and one that changes the class to one that is not reviewed is published"""
    from pangloss_models import ModelRegistry

    Person, Statement, Factoid = models(reviewed=True, plain=True)
    Plain = ModelRegistry._model_dict["Plain"]
    await people(db_driver)

    async def listed(cls, id):
        [item] = [item for item in (await cls.list()).results if item.id == id]
        return item.meta

    person = await Person.Create(label="Ann Smith").save(created_by=["ann"])
    made = await Factoid.Create(
        label="Ann in Vienna",
        concerns={"type": "Person", "id": person.id},
        statements=[],
    ).save(created_by=["ann"])
    assert stored(made.meta) == (False, "unchecked", ["ann"], DEFAULT_USER)
    assert stored(made.meta) == stored(await listed(Factoid, made.id))

    # an update by someone else: still unpublished and unchecked, made by ann, uploaded by the default user
    read = await Factoid.get(made.id)
    with as_user("bob"):
        changed = await Factoid.Update.model_validate(
            {**read.model_dump(), "label": "Ann in Wien"}
        ).save(expected_version=1)
    assert stored(changed.meta) == (False, "unchecked", ["ann"], DEFAULT_USER)
    assert changed.meta.updated_by == "bob"
    assert stored(changed.meta) == stored(await listed(Factoid, made.id))

    # an update that asks for a status has it
    read = await Factoid.get(made.id)
    published = await Factoid.Update.model_validate(read.model_dump()).save(
        expected_version=2, published=True
    )
    assert published.meta.published is True
    assert published.meta.review_status not in (None, "unchecked")
    assert stored(published.meta) == stored(await listed(Factoid, made.id))

    # a class change: review puts right in the write whether it is published (`hooks.in_write`)
    back = await Factoid.Update.model_validate(read.model_dump()).save(
        expected_version=3, published=False
    )
    assert stored(back.meta)[:2] == (False, "unchecked")
    plain = await Plain.Update(
        id=made.id,
        label="Ann in Wien",
        concerns={"type": "Person", "id": person.id},
        statements=[],
    ).save(expected_version=4, changing_class_from=Factoid)
    assert stored(plain.meta) == (True, None, ["ann"], DEFAULT_USER)
    assert stored(plain.meta) == stored(await listed(Plain, made.id))

    # an entity: always published; an update gives who uploaded it
    with as_user("bob"):
        renamed = await Person.Update(id=person.id, label="Ann Smyth").save()
    assert stored(renamed.meta) == (True, None, ["ann"], DEFAULT_USER)
    assert stored(renamed.meta) == stored(await listed(Person, person.id))
