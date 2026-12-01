"""Ready-made models for Pangloss (an app: `INSTALLED_APPS += ["pangloss_library"]`, for its migrations)"""

lazy from pangloss_library.feasibility import Excludes, ExpectationMeta
lazy from pangloss_library.identity import IdentityClaim
lazy from pangloss_library.models import (
    Expectation,
    Identification,
    IdentificationByToolchain,
    IdentificationByToolchainFromText,
    IdentificationFromText,
    Likelihood,
    SameEntity,
    WeightedAlternative,
)

__all__ = [
    "Excludes",
    "Expectation",
    "ExpectationMeta",
    "Identification",
    "IdentityClaim",
    "IdentificationByToolchain",
    "IdentificationByToolchainFromText",
    "IdentificationFromText",
    "Likelihood",
    "SameEntity",
    "WeightedAlternative",
]


def _install() -> None:
    from pangloss_models import hooks

    from pangloss_library import expectations, feasibility

    # (which classes of statement an expectation may cite, told to the interface: its section asks the route of those
    # only, and offers to make one)
    if expectations.definition_extras not in hooks.definition_extras:
        hooks.definition_extras.append(expectations.definition_extras)
    # (the marker `_expectation_meta`, checked at `initialise()`; and the guard of feasibility, the first proposer, so
    # that "impossible" by the data comes before any rule of expectation an app adds)
    feasibility.install()
    if feasibility.guard not in expectations.proposers:
        expectations.proposers.insert(0, feasibility.guard)


_install()
