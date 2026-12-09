import pytest
from pangloss_cli import users
from pangloss_cli.main import build_app
from typer.testing import CliRunner

runner = CliRunner()


class Result:
    def __init__(self, result):
        self.exit_code = result.exit_code
        self.output = result.output + result.stderr


def invoke(*args: str, input: str | None = None):
    app = build_app(argv=[], environment={})
    return Result(runner.invoke(app, list(args), input=input))


def create(username="john", email="john@example.com", *extra):
    admin = [] if "--admin" in extra else ["--no-admin"]
    return invoke(
        "users",
        "create",
        "--username",
        username,
        "--email",
        email,
        "--password",
        "correct horse",
        *admin,
        *extra,
    )


def test_create_and_list(project):
    result = create("john", "john@example.com", "--admin", "--full-name", "John Smith")
    assert result.exit_code == 0, result.output
    assert "Created user 'john'" in result.output

    result = invoke("users", "list")
    assert result.exit_code == 0
    assert "john  john@example.com  John Smith  [admin]" in result.output


@pytest.fixture
def terminal(monkeypatch):
    """As if at a terminal: the runner's stdin is not one, and nothing is asked without one"""
    monkeypatch.setattr(users, "at_a_terminal", lambda: True)


def test_create_asks_for_what_is_missing(project, terminal):
    result = invoke(
        "users",
        "create",
        input="jane\njane@example.com\ncorrect horse\ncorrect horse\ny\n",
    )
    assert result.exit_code == 0, result.output
    assert "Created user 'jane'" in result.output
    assert "[admin]" in invoke("users", "list").output


def test_create_takes_the_username_as_the_other_commands_do(project, terminal):
    """`pangloss users create admin` only said "Username: Aborted.": the name was not taken, and not refused either"""
    result = invoke(
        "users",
        "create",
        "ada",
        "--email",
        "ada@example.com",
        "--password",
        "correct horse",
        "--admin",
    )
    assert result.exit_code == 0, result.output
    assert "Created user 'ada'" in result.output
    assert "Username" not in result.output
    assert "ada  ada@example.com  [admin]" in invoke("users", "list").output
    # (the rest is still asked for, after the name)
    asked = invoke(
        "users",
        "create",
        "bob",
        input="bob@example.com\ncorrect horse\ncorrect horse\nn\n",
    )
    assert asked.exit_code == 0, asked.output
    assert "Email" in asked.output and "Username" not in asked.output
    # two names that differ
    both = invoke("users", "create", "carol", "--username", "caroline")
    assert both.exit_code == 1 and "Two usernames" in both.output
    # with nothing to read the answers from, it says what it lacks
    nothing = invoke("users", "create", "dave", input="")
    assert nothing.exit_code == 1 and "Email" in nothing.output


def test_create_reports_errors_without_a_traceback(project):
    assert create().exit_code == 0

    taken = create("john", "other@example.com")
    assert taken.exit_code == 1
    assert "already in use" in taken.output

    bad_email = create("jane", "not an email")
    assert bad_email.exit_code == 1

    short = invoke(
        "users",
        "create",
        "--username",
        "jane",
        "--email",
        "jane@example.com",
        "--password",
        "short",
        "--no-admin",
    )
    assert short.exit_code == 1
    assert "at least 8 characters" in short.output


def test_set_password_and_flags(project):
    create()

    result = invoke("users", "set-password", "john", "--password", "a new password")
    assert result.exit_code == 0, result.output

    # (another admin: the only one cannot be made an ordinary user)
    assert create("root", "root@example.com", "--admin").exit_code == 0

    def johns_line() -> str:
        listed = invoke("users", "list").output.splitlines()
        return next(line for line in listed if line.startswith("john "))

    assert invoke("users", "make-admin", "john").exit_code == 0
    assert "[admin]" in johns_line()
    assert invoke("users", "remove-admin", "john").exit_code == 0
    assert "admin" not in johns_line()

    assert invoke("users", "disable", "john").exit_code == 0
    assert "[disabled]" in johns_line()
    assert invoke("users", "enable", "john").exit_code == 0
    assert "disabled" not in johns_line()


def test_the_last_admin_is_refused_in_one_line(project):
    assert create("root", "root@example.com", "--admin").exit_code == 0
    assert create().exit_code == 0

    for command in ("remove-admin", "disable"):
        refused = invoke("users", command, "root")
        assert refused.exit_code == 1, refused.output
        assert len(set(refused.output.strip().splitlines())) == 1, refused.output
        assert "only admin who is not disabled" in refused.output
        assert "Traceback" not in refused.output
    assert "root  root@example.com  [admin]" in invoke("users", "list").output

    # with another admin, it is not refused
    assert invoke("users", "make-admin", "john").exit_code == 0
    assert invoke("users", "disable", "root").exit_code == 0


def test_without_a_terminal_nothing_is_asked(project):
    """With no terminal (a script, an agent), a prompt would wait for ever: `Make admin?` takes its default, and
    what has no default is refused in one line naming the option"""
    # (the runner's stdin is not a terminal)
    made = invoke(
        "users",
        "create",
        "jane",
        "--email",
        "jane@example.com",
        "--password",
        "correct horse",
        input="y\n",
    )
    assert made.exit_code == 0, made.output
    assert "Make admin" not in made.output
    assert "jane  jane@example.com" in invoke("users", "list").output
    assert "[admin]" not in invoke("users", "list").output

    for args, option in (
        (["users", "create", "--email", "x@example.com"], "the username"),
        (["users", "create", "ann", "--password", "correct horse"], "--email"),
        (["users", "create", "ann", "--email", "ann@example.com"], "--password"),
        (["users", "set-password", "jane"], "--password"),
        (["users", "tokens", "create", "jane"], "--name"),
    ):
        refused = invoke(*args, input="anything\nanything\n")
        assert refused.exit_code == 1, (args, refused.output)
        assert len(set(refused.output.strip().splitlines())) == 1, refused.output
        assert "no terminal" in refused.output and option in refused.output


def test_unknown_user(project):
    result = invoke("users", "disable", "nobody")
    assert result.exit_code == 1
    assert "There is no user 'nobody'" in result.output


def test_tokens_are_made_listed_and_revoked(project):
    create()

    made = invoke(
        "users", "tokens", "create", "john", "--name", "for scripts", "--scope", "read"
    )
    assert made.exit_code == 0, made.output
    token = next(line for line in made.output.splitlines() if line.startswith("pgl_"))
    token_id = made.output.split("id ")[1].split(":")[0]

    listed = invoke("users", "tokens", "list", "john").output
    assert token_id in listed and "for scripts" in listed and "[read]" in listed
    assert token not in listed  # (never shown again)

    assert invoke("users", "tokens", "revoke", "john", token_id).exit_code == 0
    assert "has no tokens" in invoke("users", "tokens", "list", "john").output

    missing = invoke("users", "tokens", "revoke", "john", token_id)
    assert missing.exit_code == 1 and "no token" in missing.output


def test_a_token_needs_a_known_user_and_a_scope(project):
    nobody = invoke("users", "tokens", "create", "nobody", "--name", "x")
    assert nobody.exit_code == 1 and "no user" in nobody.output

    create()
    bad = invoke("users", "tokens", "create", "john", "--name", "x", "--scope", "root")
    assert bad.exit_code == 1
