"""A list of relations the class declares with a default (`mentions: list[Person] = []`) keeps it in the models that
are written, as a literal's declared default does (`implementation_docs/generated-models.md`, "Inconsistencies found",
1): today the default is dropped and the field is required in `Create`. Whether to carry it is QUESTIONS.md 32, not
answered: the test says what carrying it would mean, and fails until it is done"""

from typing import no_type_check

import pytest
from pangloss_models import Document, Entity, initialise


@pytest.mark.xfail(strict=True, reason="QUESTIONS.md 32")
@no_type_check
def test_a_declared_empty_list_of_relations_may_be_left_out():
    class Person(Entity):
        pass

    class Letter(Document):
        mentions: list[Person] = []

    initialise()

    for name in ("Create", "Update", "CreateDB", "UpdateDB"):
        assert not getattr(Letter, name).model_fields["mentions"].is_required(), name
    assert Letter.Create(label="A letter").mentions == []
    # (and a default is not shared between two)
    first, second = Letter.Create(label="One"), Letter.Create(label="Two")
    assert first.mentions is not second.mentions
