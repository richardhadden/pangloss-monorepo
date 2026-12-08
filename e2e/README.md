# End-to-end tests

A real project (the API, the test Memgraph, the built interface) driven in a browser by [Playwright](https://playwright.dev/python/).
`./run_tests.sh` runs them last (`--no-e2e` leaves them out); to run them alone:

```sh
uv sync --all-packages --all-groups --all-extras   # the `e2e` group has pytest-playwright
uv run playwright install chromium                 # once (about 100 MB)
uv run pytest e2e                                  # headless
uv run pytest e2e --headed --slowmo 300            # to watch
uv run pytest e2e --tracing retain-on-failure      # then: uv run playwright show-trace test-results/…/trace.zip
PANGLOSS_TEST_DATABASE_PER_WORKER=1 uv run pytest e2e -n 4 --dist=loadgroup   # as run_tests.sh runs them
```

On four workers (2026-11-12: 2:36, where one took 8:08) each worker has a project, servers and Memgraph of its own
(7687, 7711, 7712, 7713, started in Docker if they are not there: `pangloss_testing.backends`). The tests are dealt out
one at a time, so a test must not need one that ran before it: its fixtures make what it needs (`types` empties the
documents, people, roles and types first). `test_changed_project.py` (its project is on the one test Neo4j) and
`test_dev_mode.py` (one development server) are each kept on one worker (`xdist_group`).

Needs the test Memgraph on :7687 (**wiped**, as the other tests do) and Node. The session fixture (`conftest.py`) makes a
new project in a temporary directory with the commands a user runs (`new-project`, `makemigrations`, `migrate`,
`interface build`, …), starts `pangloss run` and `pangloss interface serve`, and puts a small proxy in front so that `/api` is
beside the interface, as it is when deployed. The project's app `roles` has its models in `conftest.py` (`MODELS`) and
an interface module of its own, copied from `roles_interface/` (a project's own cards: `roles:CodexCard`).

One project is built for the whole session. What needs the models changed after there is data, or other settings (no
span for the calendar, a login cookie that lasts a minute), is in `test_changed_project.py`, which builds a second,
small project on the **test Neo4j** (:7693, as `pangloss_testing` starts it; wiped): those four tests are skipped where
there is no Neo4j. `test_module_unit_tests.py` and the `…module_tests_pass…` tests run each interface module's own
Vitest tests and type-check in the built project, as a module has no `node_modules` of its own.

What is covered, and what is not yet, is in [COVERAGE.md](COVERAGE.md): **update it with every test or feature you add**.
`uv run python e2e/cleanup.py` lists servers an interrupted run left behind (`--kill` stops them).

Keep these few: what only a browser shows (drag and drop, the built chunks, hydration). Logic belongs in the Vitest tests
of the interface and the API tests.

Notes for writing them (more in COVERAGE.md):
- The page is server-rendered and then hydrated: wait for `window._$HY.done` before something needs a handler (a drag).
- Drag with `page.mouse` in steps; `drag_to` moves in one step, which the browser does not take for a drag.
- Log in with `POST /api/users/session` (the `logged_in` fixture) when a test is not about the login; `test_login.py` drives the dialog.
