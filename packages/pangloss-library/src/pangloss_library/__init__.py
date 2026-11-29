"""Ready-made models for Pangloss (an app: `INSTALLED_APPS += ["pangloss_library"]`, for its migrations)"""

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
    "Expectation",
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

    from pangloss_library import expectations

    # (which classes of statement an expectation may cite, told to the interface: its section asks the route of those
    # only, and offers to make one)
    if expectations.definition_extras not in hooks.definition_extras:
        hooks.definition_extras.append(expectations.definition_extras)


_install()
