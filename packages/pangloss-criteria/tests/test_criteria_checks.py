"""What `pangloss check --database` says of the descriptions (`pangloss_criteria.checks`), from counts made here"""

import asyncio

from pangloss_criteria import checks, maintenance


def test_descriptions_whose_criteria_do_not_fit_are_a_warning_and_none_say_nothing(
    monkeypatch,
):
    counts = {"not_fitting": 2, "broken": 1}

    async def description_status() -> dict[str, int]:
        return counts

    monkeypatch.setattr(maintenance, "description_status", description_status)

    assert checks.database_checks == [checks.descriptions_out_of_date]
    assert asyncio.run(checks.descriptions_out_of_date()) == [
        "criteria: 2 description(s) with criteria that do not fit the models now (`pangloss criteria check`)"
    ]
    counts["not_fitting"] = 0
    assert asyncio.run(checks.descriptions_out_of_date()) == []
