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

    from pangloss_library import expectations, feasibility, rules

    # (which classes of statement an expectation may cite, told to the interface: its section asks the route of those
    # only, and offers to make one)
    if expectations.definition_extras not in hooks.definition_extras:
        hooks.definition_extras.append(expectations.definition_extras)
    # (the marker `_expectation_meta`, checked at `initialise()`; and the guard of feasibility, the first proposer)
    feasibility.install()
    if feasibility.guard not in expectations.proposers:
        expectations.proposers.insert(0, feasibility.guard)
    # (the rules of expectation and of authority, `ExpectationMeta` on a `DerivedEdge` class: checked after
    # `pangloss_derived` has made its classes, and asked after the guard. Which answer is taken does not hang on the
    # order: `expectations.pick`)
    rules.install()
    if rules.by_rules not in expectations.proposers:
        expectations.proposers.insert(1, rules.by_rules)


_install()
