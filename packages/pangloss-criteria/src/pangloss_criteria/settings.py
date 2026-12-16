"""The settings of `pangloss-criteria`, declared here (`pangloss_core.Setting`; implementation_docs/matches-criteria.md)"""

from pangloss_core import Setting

MAX_CANDIDATES = Setting(
    "CRITERIA_MAX_CANDIDATES",
    int,
    50,
    "How many candidates of a description are linked as its target",
)
WORKER_IN_SERVER = Setting(
    "CRITERIA_WORKER_IN_SERVER",
    bool,
    True,
    "Whether the API server runs the worker that finds the candidates; False to run it on its own",
)
