"""The settings of `pangloss-admin`, declared here (`pangloss_core.Setting`; implementation_docs/admin.md)"""

from pathlib import Path

from pangloss_core import Setting

JOBS_DIRECTORY: Setting[str | Path | None] = Setting(
    "ADMIN_JOBS_DIRECTORY",
    str | Path | None,
    ".pangloss/admin-jobs",
    "Where the jobs started from /admin keep their state and logs (relative to where the server was started)",
)
