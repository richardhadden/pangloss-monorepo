"""For every run of the tests in this repository: the tests marked `kept_models` (`pangloss_testing.kept_models`) of
each module are kept on one worker, so that they build their models once; and a run with a database for each worker
has no more workers than there are ports for their databases (`pangloss_testing.backends`)"""

import pytest
from pangloss_testing.backends import TooManyWorkers, check_worker_count
from pangloss_testing.kept_models import group_kept


def pytest_configure(config):
    # (on the controller only: by now xdist has made `-n auto` a number)
    workers = getattr(config.option, "numprocesses", None)
    if hasattr(config, "workerinput") or not isinstance(workers, int):
        return
    try:
        check_worker_count(workers)
    except TooManyWorkers as error:
        raise pytest.UsageError(str(error)) from None


# (first: xdist's own hook reads the groups into the tests' ids, for `--dist=loadgroup`)
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    group_kept(items)
