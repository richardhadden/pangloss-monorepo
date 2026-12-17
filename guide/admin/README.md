# The admin page and its jobs

`pangloss-admin` adds the page `/admin` to the web interface: a page for admins only, where long jobs (an RDF dump, a
rebuild of the search text) are started and followed, and where other packages put what an admin needs (the users,
the merges made lately, the state of similarity). A job runs in a process of its own, so a long one does not slow the
server down. The design is in [the reference](../../implementation_docs/admin.md).

## Set up

Add `"pangloss_admin"` to `INSTALLED_APPS`, beside `"pangloss_interface"`: the page is part of the web interface.
Start `pangloss interface dev` again (or `pangloss interface build` for production), so that the page is built in.

There is one setting, which a project declares on its settings class if it wants another place:

| Setting | Default | |
|---|---|---|
| `ADMIN_JOBS_DIRECTORY` | `.pangloss/admin-jobs` | Where the jobs keep their state, their logs and what they make. A relative path is from the project's directory, where the server runs |

Nothing else is deployed for it. The server and its jobs must share a disk, and it does not run on Windows (it locks
files with `fcntl`).

## Who sees it

| Who | Sees |
|---|---|
| Someone not logged in | The login dialog. Giving up goes to the homepage |
| Someone logged in who is not an admin | The ordinary "not found" page. The API refuses them every route of the page (403) |
| An admin | The page |

Nothing links to `/admin`: an admin types the address. To make someone an admin: `pangloss users make-admin NAME`
([users, logins and the API](../accounts/README.md)), or the Users section of the page itself.

## What is on it

The page is made of sections that the installed apps' interface modules add, in the order of the modules. With the
packages of this repository:

| Section | From | What it is |
|---|---|---|
| Users | `pangloss_users` | What `pangloss users` does: new users and toolchains, admin or not, disabled or not, a new password, personal access tokens |
| Entities merged lately | `pangloss_interface` | The latest merges of entities, as they are made, with a link to all of them ([merging](../merging/README.md)) |
| Similarity | `pangloss_vectors` | The state of each part and profile, and a Rebuild button ([similar items](../vectors/README.md)) |
| Descriptions out of date | `pangloss_criteria` | How many matches criteria no longer fit the models, and a link to the list |
| Jobs | `pangloss_admin` | The jobs that can be started, and the latest 30 that were |

Each section is there only when its app is installed. A project can take one away with `InterfaceConfig(disabled=[...])`
in an app's `interface_config.py`, naming it as `app:key`: `"pangloss_users:Users"`, `"pangloss_interface:Merges"`,
`"pangloss_vectors:Vectors"`, `"pangloss_criteria:BrokenDescriptions"` or `"pangloss_admin:Jobs"`.

The jobs that the packages offer:

| Job | From | Does |
|---|---|---|
| RDF dump | `pangloss_rdf` | Every document and entity to a file, to download: N-Quads, TriG or Turtle, compressed or not, with or without what is unpublished, unused entities and derived relations ([exporting as RDF](../rdf/README.md)) |
| Search text: rebuild | `pangloss_admin` | `pangloss search-text rebuild`. Offered only where the models declare search text; a line beside it says whether a rebuild is due, and why ([search text](../search/search-text.md)) |
| Check references to merged entities | `pangloss_interface` | What `pangloss check-data` says of merges: references left on merged entities, merges that stopped part of the way, citations of what was removed. A file to download if there is anything; it moves nothing |
| Rebuild the similarity data | `pangloss_vectors` | `pangloss vectors rebuild`, of one part or all |
| Learn from reconciliations | `pangloss_reconcile` | `pangloss reconcile learn`, or a dry run ([who an unidentified person may be](../vectors/reconcile.md)) |
| Suggest identifications in stored documents | `pangloss_reconcile` | `pangloss reconcile suggest`, with "again" for `--again` |
| `compare_learn` | `pangloss_compare` | `pangloss compare learn`, or a dry run ([where sources agree](../compare/README.md)). It has no title of its own yet, so the page shows its name |

## Running a job

Choose the options under the job's title and press **Start**. Under **Recent jobs** it is then *Queued*, then
*Running*, with how far it is (`4 of 30`, what it is working on, and running counts). Only one job of a kind runs at a
time: starting a second is refused, and says so.

| State | Means |
|---|---|
| Queued, Running | Not finished. **Cancel** stops it |
| Finished | Done. What it made is under **Result**, to download, until an admin presses **Delete** (which every job that is not running has) |
| Failed | It stopped with an error, which is shown in red below it. Nothing it made is kept |
| Cancelled | Someone cancelled it. Nothing it made is kept |
| Interrupted | Its process has not been heard from for 30 seconds: the machine slept, or went down. Nothing it made is kept; start it again |

A job is not stopped by a restart of the server, so it goes on through `pangloss dev` reloading. A job that writes while
`pangloss migrate` runs fails, with the migration's message as its error. A dump is not a snapshot: it reads a page at a
time, so a document changed meanwhile may be in it as either version. What a job makes stays on the disk until it is
deleted, and nothing limits its size.

## Reading a job's log

The page shows a failed job's error: the exception's class and message, or, if the process died, `The process ended
with N.` and the end of its log. The whole log is a file on the server, in the job's own directory:

```sh
ls -1 .pangloss/admin-jobs | tail -3                              # the newest jobs last (the ids sort by time)
grep -l '"kind": "rdf_dump"' .pangloss/admin-jobs/*/job.json      # the dumps
less .pangloss/admin-jobs/<id>/log.txt
```

`log.txt` has what the job printed, Pangloss's warnings and errors (a job logs as a command does: only those, unless
`LOG_LEVEL` is `DEBUG`; see [logging](../logging/README.md)), and the traceback of an exception. `job.json` beside it has
the job's kind, options, state, who started it and when. `files/` has what it made.

## Your own job

An app declares its jobs in an `admin.py`, which `pangloss-admin` finds in every installed app. A job is an async
function, given a `JobContext`; its options are data (`Flag`, `Choice`), so the page draws their form and the app needs
no interface code. This one writes the id and label of every `Person` to a CSV file to download:

```python
# my_app/admin.py
import csv

from pangloss_admin import Choice, JobContext, JobKind


async def people_csv(context: JobContext) -> None:
    from my_app.models import Person

    delimiter = "\t" if context.options["separator"] == "tab" else ","
    written = 0
    page = 1
    with open(context.directory / "people.csv", "w", newline="") as file:
        rows = csv.writer(file, delimiter=delimiter)
        rows.writerow(["id", "label"])
        while True:
            listed = await Person.list(page_number=page, page_size=100)
            for person in listed.results:
                rows.writerow([person.id, person.label])
                written += 1
            context.progress(current=f"page {page}", counts={"people": written})
            if not listed.next_page:
                break
            page = listed.next_page
    print(f"{written} people", flush=True)          # into the job's log


jobs = [
    JobKind(
        "people_csv",
        people_csv,
        options=(Choice("separator", ("comma", "tab"), "comma"),),
        counts=("people",),
    ),
]
```

- `context.options` has each option's value, or its default. `context.directory` is where the job writes what it
  makes; it is offered for download only if the job finishes. `context.progress(step, steps, current, counts)` says how
  far it is, and is cheap to call often.
- The job's name starts with a lower-case letter and has only lower-case letters, digits and `_`. Two jobs of the same
  name, in any two apps, are an error.
- `counts` names the keys of the counts the job gives to `context.progress`: each needs its words (below), and
  declaring them lets a test check that every one has them, as the packages' own test does
  (`packages/pangloss-admin/tests/test_admin_job_words.py`). It is not sent to the page, and a run may give fewer.
- `JobKind(..., offered=function)` hides a job that has nothing to do in this project: the function is asked each time
  the page lists the jobs, and a job not offered cannot be started.
- Import your models inside the function, as the packages' own jobs do.

The words of the page are in the app's `translations/ui.jsonc`, a text for each language. Without them the page shows
the job's name:

```jsonc
{
  "people_csv_title": { "en": "People as CSV" },
  "people_csv_option_separator": { "en": "Separator" },
  "people_csv_separator_comma": { "en": "Comma" },
  "people_csv_separator_tab": { "en": "Tab" },
  "people_csv_count_people": { "en": "people" }
}
```

The pattern is `{job}_title`, `{job}_option_{option}`, `{job}_{option}_{value}` for each value of a choice, and
`{job}_count_{key}` for each key of `counts` (the job's declared `counts`; a count without words is shown by its key). `pangloss-demo/demo_app/admin.py` is a fuller example, with a flag, a
choice and steps.

## Your own section of the page

Anything else on the page is a section of an interface module: an entry under the place `admin` of the manifest's
`slots`. If the app has no module yet, make one with `pangloss interface new-module my_app`
([the interface](../interface/README.md#making-it-yours)). Then, in `my_app/interface/src/index.ts`:

```ts
export default defineModule({
  name: "my_app",
  requires: [],
  components: {},
  routes: [],
  slots: {
    admin: { Checklist: () => import("./components/ChecklistAdminSection") },
  },
});
```

and the section, a component with no props, its text in `t()` slots:

```tsx
// my_app/interface/src/components/ChecklistAdminSection.tsx
import { useTranslations } from "@pangloss/interface-core";

export default function ChecklistAdminSection() {
  const { t } = useTranslations();
  return (
    <section>
      <h2 class="mb-3 text-sm font-semibold uppercase">{t("my_app_checklist_title", "Before a release")}</h2>
      <p class="text-sm text-slate-700">{t("my_app_checklist_dump", "Make an RDF dump, and check the references to merged entities.")}</p>
    </section>
  );
}
```

with `my_app_checklist_title` and `my_app_checklist_dump` in `my_app/translations/ui.jsonc`. The key, `Checklist`, is
what `InterfaceConfig(disabled=["my_app:Checklist"])` would name. A section that reads the API does it as the packages'
own do: `pangloss_criteria`'s `BrokenAdminSection.tsx` is a short one. Run `pangloss interface check` after a change to
a module.
