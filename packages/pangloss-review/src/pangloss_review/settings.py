"""The settings of review, declared here (`pangloss_core.Setting`) and read from the project's settings with these
defaults (`config.py`)"""

from pangloss_core import Setting

ALLOW_SELF_REVIEW = Setting(
    "REVIEW_ALLOW_SELF_REVIEW",
    bool,
    True,
    "Whether a user may check a document they created or last edited",
)
