# Logging: what Pangloss says while it runs

Everything Pangloss logs goes through Python's `logging`, to loggers whose names start with `pangloss`
(`pangloss.api.auth`, `pangloss.memgraph.transactions`, ...). The API server writes it to stderr, so it is in the
terminal of `pangloss run` or `pangloss dev`, or wherever your process manager keeps a service's output. Nothing is
written to a file by Pangloss itself. What is logged at each level, logger by logger, is in
[the reference](../../implementation_docs/logging.md).

## The settings

On the project's settings class, or as environment variables of the same name (see [settings](../settings/README.md)):

| Setting | Default | |
|---|---|---|
| `LOG_LEVEL` | `"INFO"` | `"DEBUG"`, `"INFO"`, `"WARNING"`, `"ERROR"` or `"CRITICAL"` |
| `LOG_FORMAT` | `"text"` | `"text"`, a line each; or `"json"`, an object a line, for a log collector |
| `SLOW_QUERY_MS` | `500` | A database transaction that takes longer is a warning |
| `SLOW_REQUEST_MS` | `2000` | A request that takes longer is a warning |

A line of text:

```
2026-10-24 10:00:00 INFO pangloss.api.auth [3f2a…] Login: 'ann' from 10.0.0.2 (token)
```

The same as JSON has `time`, `level`, `logger`, `message`, and `request_id` and `exception` where there are any.

**The command line logs less.** `pangloss migrate` and the other commands show their own progress, so they log only
warnings and errors, unless `LOG_LEVEL` is `"DEBUG"`. For one run:

```sh
LOG_LEVEL=DEBUG pangloss migrate --plan
```

A job of the [admin page](../admin/README.md) logs as a command does, into its own `log.txt`.

## What is in it, and what is not

At `INFO` the server says when it starts (the project, the database, the models, the apps) and stops; each login,
logout and change to a user; each write, as `Write: create Person <id> v1 by 'ann'`; each migration applied. Warnings
are what someone should look at: wrong passwords and logins throttled, edit conflicts (`412`), writes refused during a
migration, pending migrations at start-up, slow transactions and requests. Errors are failures: an unhandled error in a
request, with its traceback; a database that cannot be reached; a migration that failed.

**Never a secret, never your data.** No password, token or `Authorization` header is logged, nor the content of a
document or entity: ids, model names, counts, and the *names* of a query's parameters. As a last defence, anything that
looks like a token or a password in a message or traceback is written as `[redacted]`, and the value of a secret
setting is never shown, in Pangloss's lines or in the server's own (uvicorn's access and error lines).

## Slow queries and slow requests

Every database transaction is timed. One over `SLOW_QUERY_MS` is a warning from `pangloss.<backend>.transactions`
(`pangloss.memgraph.transactions` or `pangloss.neo4j.transactions`):

```
... WARNING pangloss.memgraph.transactions [3f2a…] read transaction <the function> took 812 ms (slow)
```

(`read` or `write`, and the name of the Python function that ran the transaction.)

Every request is timed too. One over `SLOW_REQUEST_MS` is a warning from `pangloss.api.requests`, with its method, path
(never the query string, which can hold search terms), status and time. The request id in brackets is on both, so a
slow request can be matched to the transactions it made.

To see the query itself, turn up the queries' logger alone, in the settings module after the settings are made (or
everything, with `LOG_LEVEL = "DEBUG"`):

```python
import logging

logging.getLogger("pangloss.memgraph.queries").setLevel("DEBUG")      # pangloss.neo4j.queries on Neo4j
```

Each statement is then logged at `DEBUG`, cut to 600 characters, with the names of its parameters (not their values).
The time to look at is the transaction's (`... transaction X took N ms`): a statement's own time is only until the
database took it up. A query that is slow on a small database may be quick on a large one, and the other way round:
see [large data](../../implementation_docs/large-data.md) before deciding.

## When something fails

- **The browser shows an error, or a script gets a `500`.** The API answers `Internal server error` and nothing more,
  and logs the error with its traceback at `ERROR`, from `pangloss.api.errors`. Every answer has an `X-Request-ID`
  header: look for that id in the log. A client may send its own `X-Request-ID` (letters, digits, `.`, `_`, `-`, at
  most 64), which is then used, so a script can find its own requests.
- **A `412` or `428` on a save.** Not a fault: the document was changed by someone else since it was read, or the
  request did not say which version it was based on. A `412` is logged as a warning.
- **A `503` from every request.** The database was migrated while the server ran; the log says so at `ERROR`. Restart
  the server.
- **The server will not start.** Read the last lines it wrote: pending migrations (`MIGRATION_CHECK`), a database that
  cannot be reached, or settings that cannot be loaded, each say so.
- **A command fails.** It says why in its own output; add `LOG_LEVEL=DEBUG` before it for everything else.
- **A job of the admin page fails.** Its error is on the page, its whole log in `log.txt` in its directory
  ([reading a job's log](../admin/README.md#reading-a-jobs-log)).
- **A worker** (derived relations, search text, vectors, criteria, reconciliation) running in the server logs into the
  server's log, under its package's name (`pangloss.derived.worker`, `pangloss.search_text`, ...); run on its own
  (`pangloss derive worker`, ...), into that command's output.
- **The web interface's own server** (`pangloss interface dev` or `serve`) is a Node or Bun process with its own
  output, which these settings do not touch. An error of the API behind it is in the API's log.

## Logging from your own code

Use a logger under `pangloss` and it goes where Pangloss's own go, with the request id:

```python
import logging

logger = logging.getLogger("pangloss.my_app")

logger.info("Imported %d letters", count)
logger.warning("Letter %s has no date", letter.id)       # an id, not the letter's text
```

Follow the same rules: no secrets and no content, and a name from a user with `%r`, so it cannot make a line of its
own.

Pangloss's own handler redacts what it writes. A handler of your own (a file, a log service), on `pangloss` or any
other logger, does not: put `RedactFilter` on the handler, and its lines are redacted as Pangloss's are (message,
arguments and traceback; the server does this for uvicorn's loggers):

```python
from pangloss_core.logs import RedactFilter

handler = logging.FileHandler("imports.log")
handler.addFilter(RedactFilter())
logging.getLogger("my_imports").addHandler(handler)
``` The SDK (`pangloss.sdk.client`) logs but sets up no handler: a script that uses it sets up its own
(`logging.basicConfig(level="INFO")`).
