"""Through the SDK, a list of datetimes with and without a zone together is refused before anything is sent: a write
when its `Create` is made, a search when its pattern is checked (QUESTIONS.md 27). On the databases:
`conformance/test_datetime_offsets.py`"""

import datetime

import pytest
from pydantic import ValidationError

from pangloss_models import Document, Match, PanglossSearchError, initialise
from pangloss_models.literals import MixedZonesError
from pangloss_sdk.databases.api_sync import exposed_functions

AWARE = datetime.datetime(2024, 7, 1, 3, tzinfo=datetime.UTC)
NAIVE = datetime.datetime(2024, 7, 1, 3)


def models():
    class Meeting(Document):
        at: datetime.datetime | None = None
        ats: list[datetime.datetime] = []

    initialise()
    return Meeting


def test_a_mixed_list_is_refused_before_it_is_sent(monkeypatch):
    Meeting = models()

    class Client:
        def send(self, call):
            raise AssertionError("it was sent")

    monkeypatch.setattr(exposed_functions, "current_client", lambda: Client())

    with pytest.raises(ValidationError, match="not some of each") as refused:
        Meeting.Create(label="m", ats=[AWARE, NAIVE])
    assert any(
        isinstance(error.get("ctx", {}).get("error"), MixedZonesError)
        for error in refused.value.errors()
    )
    with pytest.raises(PanglossSearchError, match="not some of each"):
        exposed_functions.search(
            Meeting,
            Match.model_validate(
                {"where": {"at": {"in": [AWARE.isoformat(), NAIVE.isoformat()]}}}
            ),
        )
    # (a list of one kind is taken)
    Meeting.Create(label="m", ats=[AWARE, AWARE.astimezone()])
