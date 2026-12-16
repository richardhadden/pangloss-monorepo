"""The settings of `pangloss-derived`, declared here (`pangloss_core.Setting`; implementation_docs/derived.md)"""

from pangloss_core import Setting

USER = Setting(
    "DERIVED_USER",
    str,
    "derived",
    "The username the worker writes derived documents as (an empty one is the default)",
)
WORKER_IN_SERVER = Setting(
    "DERIVED_WORKER_IN_SERVER",
    bool,
    True,
    "Whether the API server runs the worker that derives; False to run it on its own",
)
