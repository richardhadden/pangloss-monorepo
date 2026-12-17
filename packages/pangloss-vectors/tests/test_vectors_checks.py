"""What `pangloss check --database` says of the vectors (`pangloss_vectors.checks`), from a status made here"""

import asyncio

from pangloss_vectors import checks
from pangloss_vectors.status import PartStatus, ProfileStatus, Status


def part(name: str, *reasons: str) -> PartStatus:
    return PartStatus(
        part=name,
        dimension=8,
        signature="s",
        generation=1,
        built_at=None,
        count=3,
        stale=0,
        reasons=reasons,
    )


def profile(name: str, *reasons: str) -> ProfileStatus:
    return ProfileStatus(
        profile=name,
        weights={"text": 1.0},
        dimension=8,
        generation=1,
        built_at=None,
        count=3,
        reasons=reasons,
    )


def test_each_part_and_profile_due_is_a_warning_with_its_reasons():
    found = Status(
        parts=[part("text"), part("graph", "it has never been built", "and more")],
        profiles=[profile("default", "the graph part it weighs has to be rebuilt")],
    )

    said = checks.rebuild_due_diagnostics(found)

    assert [(d.severity, d.message) for d in said] == [
        (
            "warning",
            "vectors: the part graph is due for a rebuild: it has never been built; and more "
            "(`pangloss vectors rebuild`)",
        ),
        (
            "warning",
            "vectors: the profile default is due for a rebuild: the graph part it weighs has to be rebuilt "
            "(`pangloss vectors rebuild`)",
        ),
    ]


def test_nothing_due_says_nothing():
    assert checks.rebuild_due_diagnostics(Status([part("text")], [profile("p")])) == []


def test_the_check_is_declared_and_reads_the_status_as_vectors_status_does(
    monkeypatch,
):
    from pangloss_vectors import status

    async def read() -> Status:
        return Status([part("text", "its signature is now b")], [])

    monkeypatch.setattr(status, "status", read)

    assert checks.database_checks == [checks.rebuild_due]
    [said] = asyncio.run(checks.rebuild_due())
    assert "its signature is now b" in said.message
