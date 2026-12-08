"""The order of a list that is not searched: a list of an entity class is in the order of the labels unless another is
asked for, a list of a document class the newest made first; `order=` asks for `label`, `newest`, `recent` or `oldest`
in either (implementation_docs/api.md, "Lists")"""

from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, PanglossSearchError, initialise

pytestmark = [pytest.mark.asyncio(loop_scope="session"), pytest.mark.kept_models]


def declare():
    class Person(Entity):
        pass

    class Letter(Document):
        to: list[Person]

    initialise()
    return Person, Letter


def models():
    from pangloss_testing.kept_models import kept

    return kept(declare)


async def every_page(model, page_size=2, **asked):
    """The labels of every page of the list, with each page's count checked against the first's"""
    pages = [await model.list(page_size=page_size, page_number=1, **asked)]
    while pages[-1].next_page:
        pages.append(
            await model.list(
                page_size=page_size, page_number=pages[-1].next_page, **asked
            )
        )
    assert {page.count for page in pages} == {pages[0].count}
    assert sum(len(page.results) for page in pages) == pages[0].count
    return [r.label for page in pages for r in page.results]


# (written in an order that is neither the order of the labels nor its reverse)
WRITTEN = ["ember", "Zürich", "eagle", "zebra", "élan", "Apple", "Zulu", "banana"]


@no_type_check
async def test_a_list_of_entities_is_in_the_order_of_the_labels_case_and_accents_ignored(
    clear_database,
):
    Person, _Letter = models()
    for label in WRITTEN:
        await Person.Create(label=label).save()

    # (the same on both backends: each orders by the label folded, `label_folded`, `pangloss_cypher.folded_label`)
    expected = [
        "Apple",
        "banana",
        "eagle",
        "élan",
        "ember",
        "zebra",
        "Zulu",
        "Zürich",
    ]
    # (page after page, nothing twice and nothing left out)
    assert await every_page(Person) == expected
    assert await every_page(Person, page_size=3, order="label") == expected


@no_type_check
async def test_entities_of_the_same_label_are_in_the_order_of_their_ids(
    clear_database,
):
    Person, _Letter = models()
    ids = [
        (await Person.Create(label=label).save()).id
        for label in ("Ada", "ada", "ADA", "Bea")
    ]
    pages = [await Person.list(page_size=1, page_number=n) for n in (1, 2, 3, 4)]
    listed = [page.results[0].id for page in pages]
    assert listed[:3] == sorted(ids[:3], key=str) and listed[3] == ids[3]
    # (asked again, the same)
    assert [
        (await Person.list(page_size=1, page_number=n)).results[0].id
        for n in (1, 2, 3, 4)
    ] == listed


@no_type_check
async def test_the_other_orders_of_a_list_of_entities(clear_database):
    Person, Letter = models()
    made = {}
    for label in ("charlie", "alpha", "delta", "bravo"):
        made[label] = (await Person.Create(label=label).save()).id
    await Person.Update(id=made["delta"], label="delta").save()

    assert await every_page(Person, order="newest") == [
        "bravo",
        "delta",
        "alpha",
        "charlie",
    ]
    assert await every_page(Person, order="recent") == [
        "delta",
        "bravo",
        "alpha",
        "charlie",
    ]
    assert await every_page(Person, order="oldest") == [
        "charlie",
        "alpha",
        "bravo",
        "delta",
    ]

    # (only what something refers to, in each order)
    await Letter.Create(
        label="A letter",
        to=[
            {"type": "Person", "id": made[name]}
            for name in ("delta", "alpha", "charlie")
        ],
    ).save()
    assert await every_page(Person, used_only=True) == ["alpha", "charlie", "delta"]
    assert await every_page(Person, used_only=True, order="newest") == [
        "delta",
        "alpha",
        "charlie",
    ]
    assert await every_page(Person, used_only=True, order="oldest") == [
        "charlie",
        "alpha",
        "delta",
    ]
    counted = await Person.list(use_counts=True)
    assert [r.label for r in counted.results] == ["alpha", "bravo", "charlie", "delta"]
    assert counted.use_counts[str(made["bravo"])] == 0

    # (deleted: not there)
    await Person.delete(made["bravo"])
    assert await every_page(Person) == ["alpha", "charlie", "delta"]


@no_type_check
async def test_a_list_of_documents_has_the_newest_first_unless_asked_for_the_labels(
    clear_database,
):
    _Person, Letter = models()
    for label in ("Bravo", "alpha", "Charlie"):
        await Letter.Create(label=label, to=[]).save()

    assert await every_page(Letter) == ["Charlie", "alpha", "Bravo"]
    assert await every_page(Letter, order="newest") == ["Charlie", "alpha", "Bravo"]
    assert await every_page(Letter, order="label") == ["alpha", "Bravo", "Charlie"]
    assert await every_page(Letter, order="oldest") == ["Bravo", "alpha", "Charlie"]


@no_type_check
async def test_a_list_of_what_one_user_made_is_in_each_order(clear_database, db_driver):
    from pangloss_users import current_request_username

    from .helpers import DATABASE_NAME

    Person, _Letter = models()
    db_driver.execute_query(
        "MERGE (:PGUser {username: 'ann'})", database_=DATABASE_NAME
    )
    token = current_request_username.set("ann")
    try:
        for label in ("Cat", "abe", "Bea"):
            await Person.Create(label=label).save()
    finally:
        current_request_username.reset(token)
    await Person.Create(label="Aaron").save()

    assert await every_page(Person, by="ann") == ["abe", "Bea", "Cat"]
    assert await every_page(Person, by="ann", order="label") == ["abe", "Bea", "Cat"]
    assert await every_page(Person, by="ann", order="newest") == ["Bea", "abe", "Cat"]


@no_type_check
async def test_a_searched_list_is_in_the_order_of_how_well_it_fits_and_takes_no_order(
    clear_database,
):
    Person, Letter = models()
    await Person.Create(label="Ada Lovelace").save()
    ada = await Person.Create(label="Ada").save()
    await Letter.Create(label="To Ada", to=[{"type": "Person", "id": ada.id}]).save()

    # (no order asked for: the class's own is not the search's, and is not refused)
    assert (await Person.list("ada")).count == 2
    assert [r.label for r in (await Person.list("ada", deep_search=True)).results] == [
        "Ada"
    ]
    assert (await Letter.list("ada")).count == 1
    for order in ("label", "newest", "recent", "oldest"):
        with pytest.raises(PanglossSearchError, match="only when it is not searched"):
            await Person.list("ada", order=order)
        with pytest.raises(PanglossSearchError, match="only when it is not searched"):
            await Letter.list("ada", order=order, deep_search=True)
    with pytest.raises(
        PanglossSearchError, match="'label', 'newest', 'recent' or 'oldest'"
    ):
        await Person.list(order="alphabetical")
