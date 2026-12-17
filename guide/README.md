# Pangloss guides

Tutorials and how-tos. The reference, with the design of each part and what is built, is in [`implementation_docs/`](../implementation_docs/README.md).

**New here?** Take the half-hour tour in *Getting started*, or build a whole application step by step in the *Tutorial*; then read the guide for the part you need. To see which package does what:
[the packages, and where each is explained](packages.md). Every command is in [the command line](cli.md).

| Guide | |
|-------|--|
| [Getting started](getting-started/README.md) | Make a project, declare some models, store data, and use it from Python and over HTTP (about 30 minutes) |
| [Tutorial: your first application](tutorial/README.md) | Build an application from nothing, explaining why as well as how: entities and documents, the interface, statements with roles and dates, the API, optional packages, tests (a few hours) |
| [The command line](cli.md) | **Every command, grouped by package**, and what to type when |
| [Migrations](migrations/README.md) | Changing your models after there is data in the database |
| [The SDK](sdk/README.md) | **Your models in your own scripts**: build the SDK on the server, install it, connect, read and write, stay current |
| [Labels worked out from what an item holds](labels/README.md) | Label templates: `label_template="Will of {testator}"`, the mini-language, nested documents, the form's lock 🚧 |
| [Documents made with a new entity](companions/README.md) | Companions: a factoid of a new person's naming and gender, offered in the dialog that makes the person and written with it |
| [Checking data and methods](validation/README.md) | Validators and constraints, values worked out for the database, checks that read the database before a write, methods on your models |
| [Merging duplicate entities](merging/README.md) | Two entities that are one: merging them, undoing a merge, who may, in the web interface, from Python, the command line and the API |
| [Citing another document](citations/README.md) | `Cites[T]`: a document that names a statement of another as evidence; what is cited is protected from silent change |
| [Searching](search/README.md) | Lists, autocomplete, and structured search by a JSON pattern |
| [Finding an item by more than its label](search/search-text.md) | `Searchable()`: aliases, and names that documents give a person, found by a search of the class; "found by" in the interface; the worker and `pangloss search-text rebuild` |
| [Exporting as RDF](rdf/README.md) | Every item as RDF, the ontology, and aligning models to CIDOC-CRM |
| [Users, logins and the API](accounts/README.md) | Users, tokens (including personal access tokens for scripts), running the REST API |
| [Choosing and running a database](backends/README.md) | Memgraph or Neo4j; settings, differences, tests of add-ons |
| [Settings](settings/README.md) | A project's settings file, environment variables and `.env`, the database's settings, the ones most projects change, and where each add-on's are |
| [Logging](logging/README.md) | Levels, text or JSON, slow queries and slow requests, and where to look when something fails |
| [The admin page and its jobs](admin/README.md) | `/admin`: who sees it, running a job and reading its log, and adding your own job or part of the page (`pangloss-admin`) |
| [Extending Pangloss](extending/README.md) | What an app or an add-on can hook into: the files the core looks for (`settings.py`, `api.py`, `cli.py`, `checks.py`, `admin.py`, `interface/`), `Meta` slots, `definition_extras`, write events, `cited_through`, stand-ins. The core knows nothing of the optional packages |
| [Finding mistakes in your models](language-server/README.md) | `pangloss check`, and the language server in your editor: errors at the line, quick fixes, completion, hover, fresh stubs (`pangloss-lsp`) |
| [Review](review/README.md) | Checking documents before they are published, with comments (`pangloss-review`) |
| [History](history/README.md) | Every version of every document, diffs and restore (`pangloss-history`) |
| [Dates](dates/README.md) | Uncertain dates, ranges, periods and repeated events in the Julian or Gregorian calendar (`pangloss-dates`) |
| [Calendar](calendar/README.md) | What is dated on a day, in a month, in a year; feasts and Easter (`pangloss-calendar`) |
| [Typology](typology/README.md) | Vocabularies of types in a hierarchy (`pangloss-typology`) |
| [Derived relations](derived/README.md) | Rules that derive a network of relations from documents, kept up to date in the background (`pangloss-derived`) |
| [Similar items](vectors/README.md) | "Items like this one" on every item's page and over the API, by class and by what an item is connected to; groups, profiles, keeping the vectors current (`pangloss-vectors`, `pangloss-fastrp`) |
| [Finding people by name](vectors/names.md) | A search by a name that finds other spellings, variants and namesakes; a profile that weighs the name, a table of name variants, which fields are names (`pangloss-names`) |
| [Finding the other reports of an event](vectors/time.md) | Similar items by when: a profile that weighs the dates, so that the other reports of an event, and the same year of an event that recurs, are near (`pangloss-dates-vectors`) |
| [Who an unidentified person may be](vectors/reconcile.md) | For a mention that is not reconciled, the people it may be, by name and by the company they keep: "Suggested" in review's reconcile dialog, and two routes for a toolchain (`pangloss-reconcile`) |
| [Statements that are not simply asserted](spaces/README.md) | Semantic spaces for modellers: denied, possible, reported, ordered; the four options, a family of spaces, a statement type that brings its space (`Attribution`), the degree, the ground, the form and the marks, the walk in two worked examples, and how expected a denial was (`Expectation`) |
| [Entering what a source says](spaces/entering-data.md) | A page to hand to the people who enter data: "not", "perhaps", orders and what was ordered, what the marks mean, and the comparison they get for it. No model words |
| [Where sources agree and where they do not](compare/README.md) | Comparison of statements: `CompareMeta`, the relations (agree, contradiction, carried out, breach...), the "Compared" section and the page of two, people's judgements, learning from them (`pangloss-compare`) |
| [Network graphs](network/README.md) | The network of an item on a page of its own: declaring a view, which edges it draws, the limits, the page and the route (`pangloss-network`) |
| [Zotero](zotero/README.md) | A Zotero library kept in the database as sources and subjects (`pangloss-zotero`) |
| [The interface](interface/README.md) | The web interface: running it, colours, navigation, your own components, languages |

## Which guide for which job

| I want to… | Read |
|---|---|
| Run a script or notebook against a project's data | [The SDK](sdk/README.md), chapters 2 and 3 |
| Let colleagues' scripts in, safely | [The SDK](sdk/01-server.md#who-may-download-it) and [personal access tokens](accounts/README.md#personal-access-tokens-for-scripts) |
| Refuse a write by what is already in the database | [Checking data](validation/README.md#checks-that-need-the-database) |
| Change a model that already has data | [Migrations](migrations/README.md) |
| Make two entries for the same person one | [Merging duplicate entities](merging/README.md) |
| Point at a statement in another document as evidence | [Citing another document](citations/README.md) |
| Find "all letters from Smith before 1600" | [Searching](search/README.md) |
| Find a person by an alias, or by a name a source gives them | [Finding an item by more than its label](search/search-text.md) |
| Load hundreds of thousands of records | [Large data](../implementation_docs/large-data.md) |
| Show the people (or documents) most like the one on the page | [Similar items](vectors/README.md) |
| Find the people a name might be, whatever its spelling | [Finding people by name](vectors/names.md) |
| Find the other reports of the same event | [Finding the other reports of an event](vectors/time.md) |
| Get suggestions of who an unidentified person is | [Who an unidentified person may be](vectors/reconcile.md) |
| Record that a source denies, doubts or orders something | [Statements that are not simply asserted](spaces/README.md) |
| Explain to the people entering data how to enter "not", "perhaps" and orders | [Entering what a source says](spaces/entering-data.md) |
| Record how expected something a source denies was (or how likely an order was carried out) | [How expected a denial was](spaces/README.md#10-how-expected-a-denial-was) |
| See where two sources contradict each other, or whether an order was carried out | [Where sources agree and where they do not](compare/README.md) |
| See who a person is connected to, and who those are connected to, as a graph | [Network graphs](network/README.md) |
| Undo a bad edit | [History](history/README.md) |
| Know what a command is called, or what options it has | [The command line](cli.md) |
| Find a mistake in my models before anything runs, or have my editor show it | [Finding mistakes in your models](language-server/README.md) |
| Make and edit data in the browser | [The interface](interface/README.md#making-and-editing-items) |
| Manage users or run a long job (an RDF dump) from the browser | [The admin page and its jobs](admin/README.md) |
| Set a setting for one run, or keep the database's password out of the settings file | [Settings](settings/README.md#the-environment-and-env), [the database](settings/README.md#the-database) |
| Find out why a request failed, or which queries are slow | [Logging](logging/README.md#when-something-fails) |
