"""Which class a Zotero item type is written as: declared, never guessed"""

import pytest
from pangloss_models import PanglossMetaError, included_only_when_referenced
from pangloss_zotero import ZoteroBacked, ZoteroItemType, ZoteroMeta, ZoteroObject
from pangloss_zotero.mapping import accepts, build_table

BOOK, LETTER = ZoteroItemType.BOOK, ZoteroItemType.LETTER


def test_with_no_declarations_everything_is_a_zotero_object():
    class TextObject(ZoteroBacked):
        pass

    table = build_table()
    assert table.by_type == {}
    assert table.class_for("book") is ZoteroObject


def test_a_class_stands_for_the_types_it_names():
    class TextObject(ZoteroBacked):
        pass

    class Atlas(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[BOOK, ZoteroItemType.BOOK_SECTION])

    class Letter(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[LETTER])

    table = build_table()
    assert table.describe() == {
        "book": "Atlas",
        "bookSection": "Atlas",
        "letter": "Letter",
    }
    assert table.class_for("manuscript") is ZoteroObject


def test_a_subclass_that_only_inherits_does_not_claim_the_types():
    class Atlas(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    class AtlasOfCities(Atlas):
        pass

    assert build_table().by_type == {"book": Atlas}
    assert AtlasOfCities._zotero_meta == Atlas._zotero_meta


def test_two_classes_for_one_type_need_exactly_one_default():
    class Atlas(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    class Chronicle(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    with pytest.raises(
        PanglossMetaError,
        match="'book' is claimed by Atlas, Chronicle, and none says default",
    ):
        build_table()


def test_a_default_decides_between_two_classes():
    class Atlas(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK], default=True)

    class Chronicle(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    assert build_table().by_type == {"book": Atlas}


def test_two_defaults_for_one_type_are_refused():
    class Atlas(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK], default=True)

    class Chronicle(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK], default=True)

    with pytest.raises(PanglossMetaError, match="2 of them say default"):
        build_table()


def test_the_fallback_takes_the_types_no_class_claims():
    class TextObject(ZoteroBacked):
        _zotero_meta = ZoteroMeta(fallback=True)

    class Letter(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[LETTER])

    table = build_table()
    assert table.class_for("letter") is Letter
    assert table.class_for("report") is TextObject


def test_two_fallbacks_are_refused():
    class One(ZoteroBacked):
        _zotero_meta = ZoteroMeta(fallback=True)

    class Two(ZoteroBacked):
        _zotero_meta = ZoteroMeta(fallback=True)

    with pytest.raises(
        PanglossMetaError, match="Only one class can be the Zotero fallback"
    ):
        build_table()


def test_a_declaration_that_says_nothing_is_refused():
    class Nothing(ZoteroBacked):
        _zotero_meta = ZoteroMeta()

    with pytest.raises(PanglossMetaError, match="says nothing"):
        build_table()


def test_an_abstract_class_cannot_stand_for_types():
    from pangloss_models import Entity

    class Base(ZoteroBacked):
        _meta = Entity.Meta(abstract=True)
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    with pytest.raises(PanglossMetaError, match="abstract"):
        build_table()


def test_a_class_accepts_the_types_it_stands_for_and_one_that_says_nothing_accepts_all():
    class TextObject(ZoteroBacked):
        pass

    class Atlas(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[BOOK, "someNewType"])

    class AtlasOfCities(Atlas):
        pass

    assert accepts(TextObject, "letter")
    assert accepts(Atlas, "book") and accepts(Atlas, "someNewType")
    assert not accepts(Atlas, "letter")
    assert accepts(AtlasOfCities, "book") and not accepts(AtlasOfCities, "letter")


def test_the_override_of_the_type_is_on_the_forms_only_of_a_class_that_names_types():
    from pangloss_interface.meta import resolved_meta

    class Book(ZoteroBacked):
        pass

    class Atlas(ZoteroBacked):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    def hidden(model: type):
        meta = resolved_meta(model)
        assert meta is not None
        return meta["hideOnForms"]

    assert hidden(Book) == ["item_type_override"]
    assert hidden(ZoteroObject) == ["item_type_override"]
    # (a person says what an item is where the class asks: "an Atlas cannot be a Zotero letter")
    assert hidden(Atlas) is None


def test_what_the_sync_fills_matters_only_where_it_is_cited_and_what_is_made_by_hand_always():
    class ByHand(ZoteroBacked):
        pass

    assert included_only_when_referenced(ZoteroBacked)
    assert included_only_when_referenced(ZoteroObject)
    assert not included_only_when_referenced(ByHand)


def test_the_interface_is_told_which_classes_an_item_can_be_made_into_and_which_the_items_are(
    offline_settings,
):
    """`hooks.definition_extras`, registered when the package is imported: `zoteroTarget` on each class an item can
    be made into by hand (the link action is loaded only on their pages), `zoteroFallback` on the class of the items,
    nothing on the abstract base or a class not built on it; and so in the export the interface is given"""
    pytest.importorskip("pangloss_interface")
    from pangloss_interface.meta import export_definitions
    from pangloss_models import Entity, hooks, initialise
    from pangloss_zotero.mapping import definition_extras

    class TextObject(ZoteroBacked):
        pass

    class Atlas(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    class Place(Entity):
        pass

    assert definition_extras in hooks.definition_extras
    assert definition_extras(Atlas) == {"zoteroTarget": True}
    assert definition_extras(TextObject) == {"zoteroTarget": True}
    assert definition_extras(ZoteroObject) == {"zoteroFallback": True}
    assert definition_extras(ZoteroBacked) == {}
    assert definition_extras(Place) == {}

    initialise()
    models = export_definitions()["models"]
    assert models["Atlas"]["extras"]["zoteroTarget"] is True
    assert models["TextObject"]["extras"]["zoteroTarget"] is True
    assert "extras" not in models["Place"]


def test_a_class_that_says_fallback_is_the_class_of_the_items_and_no_target(
    offline_settings,
):
    pytest.importorskip("pangloss_interface")
    from pangloss_interface.meta import export_definitions
    from pangloss_models import initialise
    from pangloss_zotero.mapping import definition_extras

    class TextObject(ZoteroBacked):
        _zotero_meta = ZoteroMeta(fallback=True)

    class Atlas(TextObject):
        _zotero_meta = ZoteroMeta(item_types=[BOOK])

    assert definition_extras(TextObject) == {"zoteroFallback": True}
    assert definition_extras(Atlas) == {"zoteroTarget": True}
    # (ZoteroObject is not the fallback then: an item can be made into it as into any other)
    assert definition_extras(ZoteroObject) == {"zoteroTarget": True}

    initialise()
    models = export_definitions()["models"]
    assert models["TextObject"]["extras"] == {"zoteroFallback": True}
    assert models["Atlas"]["extras"] == {"zoteroTarget": True}
