"""What `pangloss check --database` says of the vectors: whether a rebuild is due, and why, as `pangloss vectors status`
works it out (`pangloss_vectors.status`)"""

from pangloss_models.diagnostics import Diagnostic


def rebuild_due_diagnostics(found) -> list[Diagnostic]:
    """A warning for each part and profile due for a rebuild, with the reasons (`found` a `status.Status`)"""
    said = [
        Diagnostic(
            "warning",
            f"vectors: the {kind} {name} is due for a rebuild: {'; '.join(reasons)} (`pangloss vectors rebuild`)",
        )
        for kind, name, reasons in [
            *(("part", p.part, p.reasons) for p in found.parts),
            *(("profile", p.profile, p.reasons) for p in found.profiles),
        ]
        if reasons
    ]
    return said


async def rebuild_due() -> list[Diagnostic]:
    from pangloss_vectors.status import status

    return rebuild_due_diagnostics(await status())


database_checks = [rebuild_due]
