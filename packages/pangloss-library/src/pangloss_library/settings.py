"""The settings of `pangloss-library`, declared here (`pangloss_core.Setting`; implementation_docs/entity-identity.md)"""

from pangloss_core import Setting

CLUSTER_WARNING = Setting(
    "IDENTITY_CLUSTER_WARNING",
    int,
    5,
    "From more entities than this on, the cluster of an entity (joined by claims that two are one) is said to be "
    "large",
)
