"""For every run of the tests in this repository: the tests marked `kept_models` (`pangloss_testing.kept_models`) of
each module are kept on one worker, so that they build their models once"""

import pytest
from pangloss_testing.kept_models import group_kept


# (first: xdist's own hook reads the groups into the tests' ids, for `--dist=loadgroup`)
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    group_kept(items)
