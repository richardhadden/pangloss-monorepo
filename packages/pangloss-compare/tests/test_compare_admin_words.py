"""The admin job `compare_learn` has words for every count it can give (`fits.Learnt.counts`), in each language of the
package's `ui.jsonc` (its title and option: pangloss-admin's `test_admin_job_words.py`)"""

from pathlib import Path

import pytest
from pangloss_compare import fits, learning

read_ui_file = pytest.importorskip("pangloss_interface.i18n.files").read_ui_file

UI = Path(fits.__file__).parent / "translations" / "ui.jsonc"


def test_every_count_of_the_learning_job_has_its_words():
    every = fits.Learnt(
        dry_run=False,
        judgements=1,
        left_out=dict.fromkeys(learning.LEFT_OUT, 1),
        examples=dict.fromkeys(learning.MODELS, 1),
    )
    ui = read_ui_file(UI)
    languages = sorted({language for texts in ui.values() for language in texts})
    missing = [
        f"compare_learn_count_{key} ({language})"
        for key in every.counts()
        for language in languages
        if language not in ui.get(f"compare_learn_count_{key}", {})
    ]
    assert not missing, "\n".join(missing)
