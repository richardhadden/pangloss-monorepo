# REST API

The API is the `pangloss-api` package, built with [FastAPI](https://fastapi.tiangolo.com/). It has the user endpoints, and routes made from the models of the project. Start it with `pangloss run` or, to restart on changes, `pangloss dev` (see [Command line](cli.md#running-the-server)).

```python
from pangloss_api import create_app

app = create_app()  # or: uvicorn "pangloss_api.app:create_app" --factory
```

`create_app()` uses the settings already imported, or else the module named by the environment variable `PANGLOSS_SETTINGS`. Building the app imports the `models` module of each installed app and runs `initialise()` (the routes are made from the models); starting the server (the app's lifespan) connects to the database through the `setup` module of the storage backend (`STORAGE`) (see [Command line](cli.md#what-a-database-backend-supplies)). A short `AUTHJWT_SECRET_KEY` (under 32 characters) gives a warning.

## CORS: using the API from a frontend

A browser only lets a page use the API if the API says that the page's origin may. Put the origins of the frontends in `BACKEND_CORS_ORIGINS`:

```python
BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173", "https://app.example.com"]
```

An origin is a scheme, host and port, with no path (a trailing `/` is dropped, and the case does not matter); a string of origins separated by commas is accepted, so it can be set in the environment or `.env` as `BACKEND_CORS_ORIGINS=http://localhost:5173,https://app.example.com`, as long as the field keeps core's `NoDecode` (`from pydantic_settings import NoDecode`: declared as above, as a project made by `pangloss new-project` does, or not declared again); a field declared again as a plain `list` takes only a JSON list from the environment. A project made with `pangloss new-project` allows `http://localhost:5173`, where the dev server of Vite and SvelteKit runs. With the list empty there is no CORS: only a page of the API's own origin can use it.

For those origins, the API answers preflight requests and allows the methods `GET POST PUT PATCH DELETE`, and the headers `Authorization`, `Content-Type`, `Accept`, `If-Match` and `Pangloss-Contributors`; the frontend can read the response header `ETag`. Errors carry the headers too, so that the frontend can read them, including a `500` from a bug (answered with `{"detail": "Internal server error"}`, and the exception is logged).

- **Tokens:** send `Authorization: Bearer <access token>`; nothing more is needed.
- **Cookie sessions:** the frontend has to ask for the cookies to be used, with `fetch(url, { credentials: "include" })`, and the API allows that for the origins in the list. Cookies are sent between pages and an API of the same *site*, which is the host name without the port (`localhost:5173` and `localhost:8000`, yes; `127.0.0.1:5173` and `localhost:8000`, no, so use one name for both). Between different sites, the cookies need `AUTH_COOKIE_SAMESITE = "none"` and HTTPS (`Secure` is then set), or tokens should be used instead.
- **`*`** allows any site to use the API, but without credentials, so only tokens work (a cookie of a visitor must not be usable by any site). It gives a warning.

## Authentication

Logging in gives either **tokens** or a **session**.

| | |
|--|--|
| Tokens | `POST /api/users/token` returns an access token and a refresh token. Send the access token as `Authorization: Bearer <token>` |
| Session | `POST /api/users/session` puts the two tokens in HTTP-only cookies (`pangloss_access`, `pangloss_refresh`); a request with the access cookie is logged in |

Both are JWTs signed with `AUTHJWT_SECRET_KEY` (HS256). Each has the username as its subject and a `type` (`access` or `refresh`), and a token of one kind is refused where the other is wanted. The user is looked up on every request, so a user who has been disabled is refused at once, even with a token that has not expired.

An authenticated request sets `current_request_username`, so what the user writes is recorded as theirs.

| Setting | Default | |
|---------|---------|--|
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | |
| `AUTH_REFRESH_TOKEN_EXPIRE_DAYS` | `14` | |
| `AUTH_COOKIE_SAMESITE` | `"lax"` | `"lax"`, `"strict"` or `"none"` (which also sets `Secure`) |
| `AUTH_COOKIE_SECURE` | `False` | Set it when serving over HTTPS |

A cookie session is used only from the API's own site, or from one of `BACKEND_CORS_ORIGINS`: a write (anything but `GET`, `HEAD`, `OPTIONS`) that is logged in by the cookie, and a login, refresh or logout of a session, is refused (403) when the browser says it came from another site (`Sec-Fetch-Site: cross-site`, or an `Origin` that is neither the request's host nor an allowed origin). That is what protects the cookies from a request forged by a page on another site, beyond `SameSite`; there is no CSRF token, and none is to be added (decided 2026-12-15: the header check covers every current browser, and a token would be work for every client). A request with neither header (a script, the SDK) is not a browser carrying someone else's cookies, and is let through. A token in the `Authorization` header is never refused for this: another site cannot add that header.

## Sessions ending, and personal access tokens

Each access and refresh token has an id (`jti`) and the user's `token_generation` at the time. A token is refused (401) if it has been **revoked** (logout: `POST /token/revoke`, `DELETE /session`; the id is kept until the token would have expired anyway), or if it was made before the user's sessions were **ended**: a password change (by the user, an admin, or the CLI) and `POST /me/logout-all` raise the user's generation. The access token is checked on every request, as the user already is, at the cost of one more lookup.

A **personal access token** (`pgl_...`) is for scripts and `git`: long-lived, named, revocable, optionally expiring, and with a scope: `read` can only use `GET`, `HEAD` and `OPTIONS` (403 otherwise), `write` does what the user can. It is used as `Authorization: Bearer pgl_...`, or as the password of HTTP Basic (the SDK's downloads and git). It is not a session's: `logout-all` does not end it, only revoking it does, or disabling the user. Memgraph keeps them as `PGAccessToken` nodes (the hash, never the token) and revocations as `PGRevokedSession`; they are indexed (unique) by a migration of `pangloss_memgraph`, and a token notes when it was last used (at most once in 10 minutes).

**Wrong passwords** are limited: after `LOGIN_MAX_FAILURES` for a username within `LOGIN_FAILURE_WINDOW_SECONDS` the username gets `429` with `Retry-After` (even for the right password) until the oldest failure is out of the window. It is kept in memory in each server process, so it slows guessing and is not a proxy's rate limit.

## User endpoints

All under `/api/users`. A `User` never includes a password or its hash.

| Endpoint | Who | |
|----------|-----|--|
| `POST /toolchains` | an admin | `{username, fullName?}`: a user of kind `toolchain`, which cannot log in and is named as a maker of what it produced ([users.md](users.md#toolchains-and-who-made-an-item-)) |
| `POST /token` | anyone | Form `username`, `password` (OAuth2). Returns `access_token`, `refresh_token`, `token_type`, `expires_in` |
| `POST /token/refresh` | anyone | `{"refresh_token": ...}` returns a new access token |
| `POST /session` | anyone | Same form; sets the cookies |
| `POST /session/refresh` | the refresh cookie | A new access cookie, and a new refresh cookie (a session lasts from its last use); the answer says how long the access cookie lasts (`expires_in`, seconds), as logging in does |
| `DELETE /session` | anyone | Clears the cookies, and revokes the tokens in them |
| `POST /token/revoke` | anyone with the token | `{"refresh_token": ...}`: it stops working (204; a token that is not good is ignored). An access token already made lasts until it expires |
| `GET /me` | logged in | The current `User` |
| `PATCH /me` | logged in | `email` and/or `full_name` |
| `PUT /me/password` | logged in | `{"old_password", "new_password"}`. **Ends every session**, this one too: log in again |
| `POST /me/logout-all` | logged in | End every session of yours: all tokens made until now stop working (204). Personal access tokens go on |
| `POST /me/tokens` | logged in (not with a personal access token) | `{"name", "scope": "read" \| "write", "expiresDays"}`: a **personal access token**. The token is in the answer once (`token`); it is kept only as a hash. 201 |
| `GET /me/tokens` | logged in | Your tokens (id, name, scope, dates), never the tokens |
| `DELETE /me/tokens/{id}` | logged in | Revoke one (204; 404 if it is not yours) |
| `GET /` | admin | All users |
| `POST /` | admin | `username`, `email`, `password`, `full_name`, `admin`. Returns 201 |
| `GET /directory` | logged in | Everyone's `username` and `fullName`, and no more |
| `GET /{username}/items` | logged in | `page`, `pageSize` (at most 100). The entities and top-level documents that user made or changed, the last touched first: `user`, `count`, `page`, `pageSize`, `results` (`id`, `type`, `label`, `action`, `when`) |
| `GET /{username}` | admin, or that user | |
| `PATCH /{username}` | admin | `email`, `full_name` |
| `PUT /{username}/password` | admin | `{"password"}` |
| `PUT /{username}/admin` | admin | `{"admin": bool}` |
| `PUT /{username}/disabled` | admin | `{"disabled": bool}` |

The JSON of the user endpoints is `camelCase` too (`fullName`, `createdWhen`, `oldPassword`). The exception is the two token endpoints (`/token` and `/token/refresh`), which use the names OAuth2 defines (`access_token`, `refresh_token`, `token_type`, `expires_in`), as clients and the interactive docs expect them.

A wrong username, password, an unknown user or a disabled user all give the same 401 at login. An admin cannot change their own `admin` or `disabled` status (400), so that the last admin cannot lock everyone out.

| Status | When |
|--------|------|
| 401 | No token, a bad, expired or wrong-type token, a disabled or deleted user |
| 403 | Not an admin, or reading another user's details as an ordinary user |
| 404 | No such user |
| 409 | Username or email already in use |
| 422 | A bad username, email or password (including a wrong old password) |

## Routes for the models

For every Document and Entity of the project, `NAME` being the class name (so `Person`, not `person`). Class names are unique, so the kind is not in the path: the server knows which a name is. **An abstract class has only the two routes that read** (`GET /api/NAME` and `GET /api/NAME/{id}`): they list and find the items of its subclasses, each as its own class (`type` says which, and `Content-Location` is its route). Nothing is created, edited, updated or deleted at an abstract class: `POST` is a 405, and the other routes are not there. Use the subclass. **A document with `create_directly=False`** (only ever part of another document) has every route but `POST /api/NAME`, which is a 405: what there is of it can still be edited and deleted.

(A model cannot be called `users`, `docs`, `redoc` or `openapi.json`, whatever the case: those are used by the API, and `initialise` refuses it.)

| Endpoint | Login | |
|----------|-------|--|
| `GET /api/NAME` | no | A page of a list: with no `q`, in the type's own order (`default_list_order` in `pangloss_models.search`: an entity type's by the labels, a document type's the newest first; decided 2026-12-08, and easy to change there and in core's `schema/listOrder.ts`), with `q` the best match first. `order=` asks for another: `label` (the labels, case and accents ignored, as the folded label orders on Memgraph; on Neo4j `toLower(label)`, case only; the same label by id; no label last), `newest` (by id, descending: an id Pangloss makes begins with its time; one the writer gave has the place of its text), `recent` what was last made or changed first, `oldest` last (by the newest record of an update of each, or of its creation; slower). Each reads the whole type before the page is cut ([Large data](large-data.md#the-order-of-a-plain-list-2026-12-07)); with `q` any `order` is a 422 (none is not), and an order that is none of these is a 422. `by=USERNAME`: only what that user made or has changed (a record of its creation or of an update of its head names them, `created_by`, `updated_by` or `updated_with`; with any search, order or `used_only`; a name no user has gives an empty list). Parameters: `q` (searches the labels; of a class with search text, `Searchable`, each word may instead be in the item's own marked fields or in what documents say of it, and what has every word in its label comes first: [Search text](search-text.md#as-built-step-4-2026-12-08)), `deep` (search more, by labels), `used_only` (only what something the reader sees refers to), `use_counts` (`useCounts`: how many things refer to each item of the page, by id), `page`, `page_size` (up to 500). Includes the subtypes of `NAME`. Returns `results` (summaries), `count`, `page`, `page_size`, `next_page`, `previous_page`, `truncated` (true if a word of `q` had more hits than `SEARCH_HIT_LIMIT` in either index: there are more results than `count`), and `foundBy` (a search of a class with search text: for each item of the page whose label lacks a word, by id, the stored words, folded, that it was found by, at most five; null when there are none). A search that takes longer than `SEARCH_TIMEOUT_SECONDS` is a `504` ([Deep search](deep-search.md)) |
| `GET /api/autocomplete` | no | Entities whose label has every word of `q`, over the entity types named by `type` (repeated; or `Entity`). A page: `page`, `page_size` (up to 50). Of a type with search text (`Searchable`) a word may instead be in the entity's own marked fields or in what documents say of it; such an item says what it was found by (`foundBy`). Returns `results` (`id`, `type`, `label`, `mergedLabel`, `foundBy`), `count`, `page`, `page_size`, `next_page`, `previous_page`. See [Autocomplete](autocomplete.md) |
| `GET /api/search-everything` | no | Head documents and entities of any class with `global_search` on, whose label has every word of `q`, the most connected first; narrowed by `type` (repeated), which then also finds what is inside documents, and, of a class with search text, by words in that text too (`foundBy` on such an item, as autocomplete's; without a `type`, labels only). `page`, `page_size` (default 25, up to 50). With no `q`, the most connected of `type`; with neither, nothing. Answers as autocomplete does. `documents=true` leaves out every entity (what a citation is chosen from). See [The homepage](homepage-and-pages.md) |
| `POST /api/references` | no | Which of some entities are still there: `{"ids": [...]}` (up to 1000) gives `found`, the entities with those ids that are not deleted (`id`, `type`, `label` as they are now), in the order asked. `Entity.references(ids)`. See [Unsaved changes and the stash](interface-features.md#unsaved-changes-and-stashed-items) |
| `POST /api/search` | no | Head documents or entities that fit a JSON pattern (`type`, `where`: field → condition, `page`, `page_size` up to 100). Answers a page of reference views, as the lists do; a pattern that cannot be made is a 422 naming the field and operator. So far: literal fields, lists, and relations by id or by a nested pattern, with `$all`, `$any_of`, `$not`, `$any`, `$somewhere`, `$mentions`, `$spaces`, `$incoming` and `through`. A search that takes longer than `SEARCH_TIMEOUT_SECONDS` is a `504`. `review_status` and `by` in the body narrow it as they narrow a list. See [Structured search](structured-search.md) |
| `POST /api/search/types` | no | The concrete types that a relation (`field`) of the nodes of `type` that fit `where` points at, through wrappers, each with how many of the nodes point at one: `{"types": {"Transfer": 12}}`. `parts: true`: every node of the class, parts of documents too. The search form offers only those. See [Structured search](structured-search.md) |
| `GET /api/NAME/{id}` | no | The `HeadView`; 404 if there is none, or it has been deleted. For an entity, `{id}` can be one of its URLs (see below). **If the item is a subclass of `NAME`, this is the view of that subclass** (its `type` says which) and the header `Content-Location` is its own route (`/api/Sub/{id}`). An entity has everything that refers to it, in its incoming fields (`bornInReverse`), by the label of what refers. **`?incoming_limit=N`** (1 to 500) gives no more than N in each of those fields, and adds `incomingCounts` (how many there are in each field that has any): for an entity that thousands of documents refer to, which is megabytes whole. **`?incoming_limit=0`** reads none of it (the fields are empty and `incomingCounts` is `null`): `GET .../incoming` reads it apart. **`?extras=false`** leaves out what installed apps add to the view (`_derived` of pangloss-derived), for a reader that asks the apps itself (the interface's item page does both, so that the item is on show at once) |
| `GET /api/NAME/{id}/incoming` | no | (an entity; only at its id) What refers to it, in every incoming field at once: `limit` (50 by default, at most 500) of each, the first by label. Answers `limit`, `counts` (how many there are in each field that has any, by its key) and `fields` (the items of each, by its key, as they are in that field of the view). 404 if there is no such entity |
| `GET /api/NAME/{id}/incoming/{field}` | no | (an entity; only at its id) What refers to it by one relation, a page at a time: `field` is an incoming field of its view (`bornInReverse` or `born_in_reverse`), `page` (from 1) and `page_size` (50 by default, at most 500). Answers `field`, `count` (all of them), `page`, `pageSize` and `results`, the items as they are in that field of the view, by label. 404 if there is no such entity, or its class has no such field |
| `POST /api/NAME` | yes | Create, with the body of `NAME.Create`. Returns 201 and a summary (`ReferenceView`), or with `?detail=true` the whole `HeadView` |
| `POST /api/NAME/with-companions` | yes | (an entity with `companions`) The entity and its companions in one transaction: `{"item": <NAME.Create>, "companions": [{"name": ..., "document": ...}]}`, each document without the entity, which the server puts in the field of each part that is for it. Answers 201, `{item, companions}` (summaries, or with `?detail=true` the `HeadView`s) and the entity's `ETag`. A 422 is at its place in the body (`companions[i].document...`). `created_by` and `toolchain` as for a create. See [companion documents](companion-documents.md) |
| `POST /api/create-heads` | yes | ✅ (2026-12-16) Several heads of any classes in one transaction, all or none, in the order sent (`pangloss_models.create_heads`): `{"items": [{"item": <NAME.Create>, "id": <uuid, optional>}, ...]}`, 1 to `CREATE_HEADS_LIMIT` of them (a setting of the core's, 100; more is a 422 at `["body", "items"]` that names it). An `id` given beside an item is the id its head gets, so that a later item names it; **only an admin may give one** (decided 2026-12-16): anyone else is refused with a 403 at `["body", "items", i, "id"]` and nothing is written, so a script whose heads name each other in one request runs as an admin. One given twice is a 422, and one taken already a conflict. An id inside the item, of a class with `create_with_id`, is allowed to anyone logged in, as `POST /api/NAME` allows it. Each item is refused as its own `POST /api/NAME` would be: a class with no create of its own (abstract, `create_directly=False`, written by something other than people) is a 422 at `items[i].item.type`, a field something else keeps a 403. Any refusal of one is at its place in the body (`["body", "items", i, "item", ...]`, from the write's `item_index`) and nothing is written. Answers 201, `{"items": [...]}` (summaries, or with `?detail=true` the `HeadView`s), with no `ETag` (each head's version is in its `meta`; until 2026-12-16 it said `"1"`, which nothing read). The query is a create's, for every head: `created_by` and `toolchain` (an admin's), the instructions of the installed apps, and with `pangloss-review` `review_status` and `review_assigned_to`. See [companion documents](companion-documents.md#several-heads-over-the-api-) |
| `GET /api/NAME/{id}/edit` | yes | What to edit: for an entity its `EditView` (no incoming relations), for a document its `HeadView`. For an item that is a subclass of `NAME`: **`308` to `/api/Sub/{id}/edit`**, as the edit view and the body of an update are the subclass's |
| `PUT /api/NAME/{id}` | yes | Update, with the body of `NAME.Update`: a full replacement, which what `/edit` returns can be sent back as. The `id` in the body must be the one in the path (400); the item must be a `NAME` and not a subclass of it, nor of a class that fulfils it (`Fulfils[NAME]`) (409, naming the route to use); and the header `If-Match` says which version it is based on (see below). Returns a summary, or with `?detail=true` the `HeadView` |
| `DELETE /api/NAME/{id}` | yes | Delete. 204. 409 for an entity that is referred to (it is marked for deletion), or for one whose package refuses (nothing is changed: see protection, below). `If-Match` optional (below) |
| `POST /api/NAME/{id}/undelete` | yes | Undelete. 204. `If-Match` optional (below) |
| `GET /api/NAME/{id}/deletable` | yes | Whether a delete would go through, and if not why, without changing anything (a delete of an entity that is referred to marks it for deletion; this does not): `deletable`, `reason` (a sentence), and for an entity in use `referencedBy` (up to ten: `id`, `type`, `label`) and `referenceCount`. A document inside another, and a model whose `delete_only_if` field is not true, are not deletable. The interface asks this before its Delete |
| `GET /api/NAME/{id}/version` | yes | Where the item stands, read from its head node alone (one statement, nothing below the head): `type`, `version`, `updatedBy`, `updatedWith` and `updatedWhen` (of the latest update; null, and an empty list, for one never updated), `deleted`, `mergedInto` (an entity merged into another: that one's id). The `ETag` is the version. Unlike every other read, one that is deleted or merged is found and said to be so, and one whose class an update changed in place is answered as the class it is now, at the route of the class it was. 404 only when no head node has the id (or it is unpublished and the reader may not see it). For an open form, which asks every few seconds whether something else has written to what it edits ([live-editing-plan.md](live-editing-plan.md), step 1.1) |
| `POST /api/NAME/{id}/contribution` | yes | A note, signed by the API, that the user of the request has changed a draft of the item: `{note, version, expires}` (good for 24 hours, for this item). Nothing is written. For an update that writes the changes of several people (below) |

**An update made of several people's changes.** The interface lets several people edit one draft, and one of them saves it: one update, in that person's name. So that the version can name the others without taking the saver's word for it, each of them asks the API for a contribution note (`POST /api/NAME/{id}/contribution`, as themselves), and the update is sent with the header `Pangloss-Contributors`: the notes, with commas between. The API names those whose notes it can check as `meta.updatedWith` (the saver's own note, and a note twice, name no one more). A note it did not sign, that has run out, or that is of another item is a **400**, and nothing is written. A note given at a later version than the update is based on means the update is stale: **412**. Who made which change is not recorded.

**Versions: editing without overwriting.** Each Document and Entity has a `meta.version`: 1 when it is made, and 1 more for each update. An update replaces the whole thing, so if two people load it, and both save, the second would silently undo the first. To prevent that, an update says which version it is based on:

1. `GET /api/NAME/{id}/edit` returns the version in the header `ETag` (`"3"`), as well as in `meta.version`. (The create and update responses have it too: `"1"`, and the version made.)
2. `PUT /api/NAME/{id}` has to have the header `If-Match: "3"`. If that is still the latest version, the update is made, and the response has the new `ETag` (`"4"`; after `?detail=true`, from the `HeadView`).
3. If someone has updated it since, nothing is written and the response is **412 Precondition Failed**, with `currentVersion` and the current `ETag`. The frontend loads the edit view again, to show what has changed, and the user saves from there. Nothing is merged for them.
4. Without the header the response is **428 Precondition Required**: an update cannot be blind. `If-Match: *` updates whatever the version is (a deliberate overwrite; the response then has no `ETag`, so load it again to go on). A header that is not a version, or is a weak ETag (`W/"3"`), is 400.
5. `DELETE /api/NAME/{id}` and `POST /api/NAME/{id}/undelete` ✅ take the same header, **optionally**: given, and not the latest version, the response is **412** as for an update (with `currentVersion` and the `ETag`) and nothing is changed (an entity that is referred to is not marked for deletion either); without it, or with `*`, they are made whatever the version is (no 428). The version is checked in the write's own transaction, as an update's is (`expected_version` of `Model.delete` and `Model.undelete`, which the SDK sends as `If-Match`).

The version belongs to the thing itself: a change in what refers to an entity does not change the entity's version, and deleting or undeleting does not change it.

Everything can be looked at by anyone; creating, loading for edit, updating, deleting and undeleting need a logged-in user, whose name is recorded as the creator or updater. (Finer permissions are not written yet ⏳.) A disabled user is refused with 401.

The JSON is `camelCase` throughout (`bornIn`, `meta.createdBy`, `aboutPersonReverse`), though the models declare their fields in `snake_case`. Requests accept either. (The models do this with an `alias_generator`, and a pass at the end of `initialise()` that gives the same aliases to the fields added to the generated models afterwards.)

A summary (a `ReferenceView`: the items of a list or a search, what a create or update returns, what refers to an
entity, and a reference in a document) has `id`, `type`, `label` and `meta`, of one shape for a document and an
entity (`isHeadNode`, `headNodeId`, `headNodeType`, `semanticSpaces`, `path`, `createdBy`, `uploadedBy`,
`createdWhen`, `updatedBy`, `updatedWith`, `updatedWhen`, `published`, `reviewStatus`); an entity's also has
`mergedInto`. The same rule everywhere: `isHeadNode` true and `headNodeId`/`headNodeType` null for a head, the head's
for what is nested in one, `published` and `reviewStatus` the head's, and what was not read null, never "now" (a
reference in a document is read without the referred entity's records, so its `meta` has no creator and no times;
`save()` does not read `published` or `reviewStatus`) ([models](models.md#what-a-references-meta-holds-)).

**Query parameters** ✅ are read in either case too (`?pageSize=100` is `?page_size=100`; the docs write `snake_case`), on every route of the API and of the installed apps: a middleware (`pangloss_api.query.QueryNames`) puts the names in `snake_case` before the request is routed, and never changes a value. A parameter a route does not have is a 422 that names it and lists those the route has (`Unknown query parameter 'pagesize'. This route has: deep, page, page_size, published, q, review_status`): ignored, a misspelt name gave the default with no word of why. The one exception is an entity read at one of its URLs (below): the query string is then the URL's, so nothing in it is renamed or refused. A route of an app that reads parameters it does not declare (`/api/derived/{Class}?family=<id>`: any field of the class) is marked `@checks_own_parameters` and calls `refuse_unknown_parameters(request, also=...)` with what it reads (both from `pangloss_api`).

**The instructions of a write** ✅. `POST /api/NAME`, `POST /api/NAME/with-companions`, `POST /api/create-heads` and `PUT /api/NAME/{id}` also take, as query parameters, the instructions the installed apps declare (`hooks.declare_write_instruction`; `?suggest=false`, in either case), and give them to the save (`save(instructions=...)`; [packages.md](packages.md#the-instructions-of-one-write-)). They are marked `@checks_own_parameters` and refuse every other parameter they do not have, as any route does; a declared one with a value it does not allow is a 422 with `error: "PanglossInstructionError"`, before anything is written. No other route takes them. They are in the OpenAPI document as parameters of those four routes (`openapi_extra`), as declared when the app is made.

**What a 422 says** ✅. `detail` is a list of problems, as FastAPI gives it, made shorter and easier to place (`pangloss_api/validation.py`): `loc` is the path in what was sent and nothing else (`["body", "statements", 0, "text"]`), so a form finds the field; what the input was read as is in `model` (`DeathCreate`; for a generic class without the types it takes, `Causes[…]Create`); and `input` is given only when it is short (200 characters as JSON), not the whole object a field is missing from. Pydantic puts the member of a union in the location, and the name of a generic class is every type it takes: one problem in a project with 68 kinds of statement was 3 KB.

```json
{"detail": [{"type": "missing", "loc": ["body", "statements", 0, "text"], "msg": "Field required",
             "input": {"type": "Death", "label": "d"}, "model": "DeathCreate"}]}
```

| Status | When |
|--------|------|
| 412 | An update, or a delete or undelete that gave `If-Match`, based on a version that is no longer the latest (see below) |
| 428 | An update without `If-Match` |
| 400 | The `id` in an update body is not the one in the path; loading to edit, updating, deleting or undeleting an entity at a URL; deleting a document that is part of another (`PanglossNotDeletableError`); other rejected writes |
| 401 | Not logged in |
| 404 | No such item (also: update, delete or undelete of one that does not exist) |
| 409 | (Every error answer has `detail` and `error`, the name of the exception class, which the SDK raises again.) An id already in use; undeleting what is not deleted; deleting an entity that is referred to. For the last, the response also has `referencedBy`, a list of `{id, type, label}`, and the entity is marked for deletion |
| 503 | A write while `pangloss migrate` runs (`PanglossReadOnlyError`, with `Retry-After`); any request once the database has been migrated since the server started: its `detail` says to restart the server (see [Database migrations](migrations.md)) |
| 422 | A body that is not valid for the model, including a key the model has no field for (`extra_forbidden`, with the key in `loc`: a misspelt key is refused, not dropped; what a read gave, such as `meta`, may be sent back); a reference to an entity that does not exist or is of the wrong type; a bad page; a query parameter the route does not have |

**URLs.** An entity can be given URLs, such as its address in another database, by creating it with a URL as its `id` (if its class has `create_with_id`; the entity still gets an id of its own). To get an entity, one of its URLs can be put in the path instead of its `{id}`, as it is:

```
GET /api/Person/https://example.com/people/john-smith
```

The response has the entity's `id`. **Everything else is only ever at an id**: loading it to edit (`/edit`), and update, delete and undelete, are refused at a URL with 400 ("this is done at the id of an entity"), so get the entity at its URL first to find the id. Documents are found by id only. A URL can also refer to an entity in the body of a request (`{"type": "Person", "id": "http://..."}`). Details:

- The rest of the path is the URL, so one that ends in `/edit`, `/undelete`, `/deletable` or `/version` is taken for the route of that name.
- `http:/` is read as `http://`, as servers and proxies often merge slashes.
- The query string of the request is the URL's (`.../Place/http://example.com/p?id=5` is the URL with `?id=5`).
- Percent-encoded characters are decoded in the path, and the URL is then normalised as when it was stored. A URL that has an encoded `/`, `?` or `#` in it cannot be told apart this way.

The URLs of an entity are returned as a list, `urls`, in its `HeadView` and `EditView`. To change them, send `urls` in the update body (the `EditView` can be sent back changed): the list replaces the entity's URLs, so a URL left out is removed, and `[]` removes them all; if `urls` is not in the body they are left as they are. A URL that belongs to another entity (even a deleted one) is refused with 409.

The OpenAPI document (`/openapi.json`, with the interactive `/docs`, and `/redoc`) describes every route, with the schemas of the models. For a large project it is megabytes (2.5 MB for 96 classes; about 100 KB compressed) and takes seconds to make the first time it is asked for: it is made in a thread (`pangloss_api/openapi.py`), once, so the server goes on answering other requests meanwhile, and is kept from then on. `/docs` is [RapiDoc](https://rapidocweb.com) (`add_rapidoc`; its script is in the package, `static/rapidoc/`, and served at `/docs/rapidoc-min.js`, so that nothing on the API's origin is loaded from a CDN) rather than FastAPI's Swagger UI, which does not get as far as listing the routes of the smoketest project (840 operations) in three minutes; RapiDoc lists them in under a second once the document is made, and opens an operation in one or two.

### The document as a source for a client ✅ (2026-12-17)

`pangloss openapi [--output FILE]` writes the document without a database: it makes the app as the server does
(`create_app()`: the settings, the models imported and initialised, the installed apps' routers and
`configure_app`), and does not start it. Making the app creates the backend's database object but does not connect
(`setup.create_database` never does; `connect` is in the lifespan), and the migrations are checked only in the
lifespan, so neither a database nor applied migrations are needed (tested with a backend that records its calls, and
with every app installed against an address where nothing listens and a socket that refuses to connect). It does need
`AUTHJWT_SECRET_KEY` of the usual length, as the app refuses to be made without one.

What makes it fit to generate a client from (`pangloss_api/openapi.py`, tested in `test_openapi_document.py`, which
checks the document's structure as OpenAPI 3.1, as no validator is a dependency):

- **Operation ids.** Each route of a model, and most of the apps', gives its own (`get_Person`, `review_queue`). A
  route that gives none is named by `operation_id`, the app's `generate_unique_id_function`: its function's name
  after its router's first tag (`users_read_me`, `history_list_versions`), or the name alone when it starts with the
  tag. It depends only on the route's own declaration, so adding routes changes no other id. With the kitchen-sink
  models and every app that has routes there is no id twice and none of FastAPI's own (`read_me_api_users_me_get`).
- **Errors.** Every operation's `422`, `4XX` and `5XX` are a `PanglossError`: `detail` (a message, or a list of
  `PanglossProblem`, each `loc`, `msg`, `type`, and perhaps `model`, `input`: `validation.py`), `error` (the
  exception's class), and what some errors add (`currentVersion`, `mergedInto`, `referencedBy`, `changed`, `removed`,
  `fix`, `heads`, `limit`). FastAPI's `HTTPValidationError`, which describes pydantic's 422 and not the one sent, is
  left out.
- **Answers that are not JSON** say so: an admin job's file and the SDK's download are binary, the RDF routes text
  in each RDF format.
- **Answers without a model.** Of the 150 kinds of operation (each model route counted once; the kitchen sink with
  every app), 80 declare a model for their answer, 10 answer no JSON body, and **60 answer an untyped object**
  (`{}` or `{"type": "object", "additionalProperties": true}`): `search`, `search_field_types`, `create_heads`,
  `cited_{Model}`, the merges (`merge_permissions`, `list_merges`, `get_merge`, `verify_merge`, `reject_merge`,
  `undo_merge`, `propose_undo_merge`, `reject_undo_merge`, `merge_`/`preview_merge_`/`propose_merge_`/`merges_of_{Model}`),
  history (6), derived (10), criteria (`criteria_shared`, `criteria_settled`), typology's tree, calendar's attach
  and detach, the library's (`identity_cluster`, `expectations_of`, `notable_absences`, `impossible_denials`),
  vectors (2), `names_search`, reconcile (4), `compare_statement`, the network (2), admin (4), Zotero (2), the SDK
  server (2) and `interface_health`. A generated client types these as a map of anything.

### A typed client for the interface ⏳ (recommendation, 2026-12-17: not now)

The interface's types of the models are generated from `export_models()` (`pangloss interface export-models`) and
guarded by `test_models_match_typescript.py`; its client (`interface-core/src/api/client.ts`) is written by hand,
with the shapes of the other answers typed by hand (`api/types.ts`, and each module's own). A client generated from
the document (`openapi-typescript` and `openapi-fetch`, say) would add types for the routes that are not the
models': users and sessions, review, history, criteria, merges, vectors and the rest, and a type error in the
interface when a route's parameters or answer change.

What it would cost, and why not now:

- **Most of what it would add is untyped.** The routes the interface reads by hand-written types are mostly among
  the 60 above (history, derived, merges, vectors, compare, network, the library's): generated, they are
  `Record<string, unknown>`, no better than today. Users and review, which are typed, are the exception.
- **The document is the project's, not the package's.** The model routes, and the bodies of every write, come from
  the project's models: the document is made per project (2.5 MB for 96 classes), so the client would be generated
  by `pangloss interface install`/`build` into `.pangloss/interface/`, as `generated/models.ts` is. An interface
  module in a package (review's, history's) is type-checked against that project's file, so it could name only what
  every project has.
- **A second source for the models' types.** The model shapes would then come both from `export_models()` and from
  the document's schemas, which differ (the export says what a form needs; the schemas what pydantic validates).
- **A new npm dependency and a generator step**, with a file of megabytes for a large project to type-check.

Options, in the order they are worth doing:

1. **Give the 60 routes response models** (pydantic models of what they answer), app by app. This makes the document
   and RapiDoc useful to anyone, and is needed before either of the next two is worth it.
2. **A guard as for the models**: a test, in each package with an interface module, that the TypeScript types it
   reads an answer with have the keys of the route's response model (as `test_models_match_typescript.py` does for
   the export). Small, and no generator.
3. **Generate the client** per project from `pangloss openapi`, for the routes that are not the models' (the model
   routes keep the export's types), once most routes have models.

### Merging two entities ✅

Two entities that are one are merged at `POST /api/NAME/{id}/merge` (`{id}` stays, `absorb` in the body is merged
into it), previewed at `.../merge/preview`, proposed for someone else to verify at `.../merge/propose`, and undone
at `POST /api/merges/{merge}/undo`. The routes, who may use them (`MERGE_DIRECTLY`) and the statuses are in
[Duplicate entities](entity-identity.md), "As built: part B". What every client of the API meets:

- `GET /api/NAME/{id}` of an entity that was merged gives the entity it was merged into, with `meta.mergedFrom`
  and `Content-Location`.
- A write **addressed to** a merged entity (update, delete, undelete) is `409`, with `mergedInto`.
- A write that **names** a merged entity in a relation is made with the entity it was merged into, and says so in
  the header `Pangloss-Resolved-References: given=survivor, …`.

### Entities said to be the same ✅

With `pangloss_library` installed, `GET /api/identity/{id}/cluster` (`?steps=one` for the first step only) gives the
entities joined to one by statements that two entities are one, the statements, and what to warn of; and a search
takes `$same_as` on the pattern of an entity (`{"$same_as": "<id>"}`: that entity, or any of its cluster). Neither
is used by any other route: a list, a search or an entity's page never follows these statements unless asked. See
[Duplicate entities](entity-identity.md), "As built: reading through identities".

## Routes from installed apps

An app in `INSTALLED_APPS` that has an `api.py` with a `router` (a FastAPI `APIRouter`) has it included in the API, as an app with a `cli.py` adds commands. An `api.py` can also have `configure_app(app, settings)`, called as the app is made, to add middleware to add an async function to `app.state.startup_hooks`, which the server calls as it starts (after the migrations are checked), or to add a `BackgroundTask` to `app.state.background_tasks` (below). (`pangloss_sdk_server` uses both: see [the SDK](sdk.md).) A model cannot be called `sdk` (it is reserved with `users`). The router gives its own prefix (`pangloss_interface` uses `/api/interface`). An error in the module is not hidden, and a `router` that is not an `APIRouter` is a `TypeError`.

## Background tasks

Something an installed app keeps running for as long as the server does (`pangloss_zotero` watches a library) is a
`BackgroundTask(name, run)` added to `app.state.background_tasks` in `configure_app`, where `run` is `async def
run(settings)` that loops until it is cancelled. The server runs each as an `asyncio` task on its own event loop, after
the migrations are checked and the startup hooks have run, and cancels them (waiting 5 s) before the database
disconnects. A task that raises is logged, with the traceback, and started again after 1 s, doubling to 60 s (back to 1 s
after a run that lasted a minute); one that returns, or is cancelled, is not started again, nor one that raises
`PanglossModelsChanged` (it found the database migrated since the server started). A task that asks whether it has
been (`pangloss_models.migrations.running.project_check`: the workers of marks and Zotero's watch) is given the
server's own check, made when the server started (`MigrationWatch.same`, set in `server_migrations` around starting
the tasks), so a run started again after a migration compares with the server's start, not its own, and looks before
it writes ✅ (2026-12-10). `app.state.supervisor.status()`
gives each task's state (`starting`, `running`, `waiting` to start again, `finished` or `stopped`), number of restarts
and last error. With several server workers each would run its tasks: see
[Zotero](zotero.md#background-tasks-in-pangloss-api) for how a task is run apart. Built in `pangloss_api/background.py`.

## Fields that are kept up to date by something else

A model with `_protect_meta = Protection(read_only=("title",), delete_only_if="removed")` (see [meta slots](meta-slots.md))
has those fields protected in the routes: a create that sets one, an update that changes one (leaving it out counts), and a
delete while `removed` is not true, are refused with `403` and a message saying which. Code that writes through Python,
such as a sync, is not stopped.

A package can also give a model its own rule for deleting (`Protection(delete_refused=...)`, a function that says why
not): the delete is then refused with `409` and the reason, **and nothing is marked for deletion**; `/deletable` gives the
same reason. A type of a typology has one: it is not deleted while it has subtypes or anything has it as a type (see
[typology](typology-implementation.md)).

## Not done yet ⏳

- A route to list the types (the interface reads them from the exported models).
- Per-type or per-object permissions.

## The calendar (`pangloss_calendar`)

An installed `pangloss_calendar` adds read-only routes under `/api/calendar` (see [the calendar plan](calendar-implementation.md)). A day is `J1500-03-02` (Julian), `G1500-03-12` (Gregorian) or a day number; a bad one is a 422. The visibility of any search applies: a reader who may not see unpublished documents does not find them. Two things are left out of every view: a date that is only unknown (`UnknownDate`: it says nothing of when, and its bounds are every day there is), and a long period that covers all of what is asked for, which is counted (`covering`) and read from its own route. A period that begins or ends among the days asked for is a date of them like any other.

| Route | Gives |
|---|---|
| `GET /api/calendar/settings` | what the interface reads: `calendar` (`CALENDAR_DEFAULT`), `first_year` and `last_year` (the span; null if not set), `narrow_days`, `extend_margin_years` |
| `GET /api/calendar/years/{calendar}?from=&to=` | the years from `from` to `to` (default: the span; 422 without either) with how many dates state a range that meets each (`count`), at most 1000 years; `truncated` as for a month |
| `GET /api/calendar/day/{ref}?calendar=` | the day by both names and its weekday, with `previous` and `next` (the days either side), the characterisations on it (`origin` `rule` or `manual`; `via` says whether it is attached to the day, its month, its year or a span), and the documents dated on it, each `stated` (a period whose strict bounds hold the day; a single date that names the day; a repeated event that falls on it) or `possible` (a single date known only to a range that holds the day, or one whose allowance for doubt alone reaches it), with `single` (one day, as against a period) and the range it states (`first`, `last`); `covering`: how many long periods cover the day and are not among the hits (see `covering` below); `truncated` if there were more than `MONTH_LIMIT` (20,000) dates |
| `GET /api/calendar/month/{calendar}/{year}/{month}` | the weeks, the days with their characterisations and the dates on them (single days, and periods of `CALENDAR_NARROW_DAYS` days or fewer); `spanning`: longer periods; `between`: single dates known only within a range of days that lies in the month; `roughly`: single dates known only within a range that reaches beyond the month; `characterised_spans` (those attached to the month, year or a span); `covering`: how many long periods cover the whole month and are not in `spanning`; `truncated` if more dates were found than shown |
| `GET /api/calendar/covering?first=&last=&page=&page_size=` | the long periods that cover every day from `first` to `last` (default: `first` alone): they begin before `first`, end after `last` and state `CALENDAR_LONG_DAYS` (366) days or more. `count`, and a page of them (`results`, each with `ref`, `first`, `last`), the earliest to begin first; `page_size` 50 by default, at most 500; 422 if `last` is before `first` |
| `GET /api/calendar/year/{calendar}/{year}` | the months, Easter, and the characterisations that move with it |
| `GET /api/calendar/easter/{calendar}/{year}` | Easter in that calendar, and the characterisations that move with it |
| `GET /api/calendar/characterisations?q=` | the characterisations (entities of a subclass of `DateCharacterisation`), each with `kind` (the kind of its `when`) and `repeated` (a rule) |
| `GET /api/calendar/characterisations/{id}/days?from=&to=` | the days between two days that it is on, by its rule (`origin` `rule`) and by hand (`manual`) |
| `POST /api/calendar/attach`, `POST /api/calendar/detach` | (logged in) attach a characterisation to `day`; `calendar`, `year` and `month`; `calendar` and `year`; or `first` and `last` (a span); 422 if beyond the span and its margin, 404 if there is no such characterisation; `detach` takes away only what was attached by hand |

## Similar items (`pangloss_vectors`) 🚧

An installed `pangloss_vectors` adds two routes ([vectors](vectors.md), "The API"):

| Route | Gives |
|---|---|
| `GET /api/NAME/{id}/similar?profile=&type=&limit=` | For any document or entity class `NAME` (the item's own, or one above it): `{"status": "ok" \| "pending" \| "rebuild_due", "results": [...]}`, each result the item's reference view (as a list gives it, camelCase) with `similarity`, the cosine of the two vectors, nearest first. `pending`: the item has no vector yet, or the profile was never built; `rebuild_due`: the vectors in use are not those today's settings make (the results, if any, are of those in use). What the reader may see, as for `GET /api/NAME/{id}` (of a document nested in another, by its head): 404 for an item that is not there, is deleted, or is unpublished to a reader who is not logged in, or is of another class; such items are never among the results either. The item and the results may be nested documents (a statement in a factoid): a nested result's `meta` has `isHeadNode` false, `headNodeId` and `headNodeType`, as the search's results do. `profile` (default `default`; an unknown one is a 422), `type` a group (a class with `VectorsMeta(searchable=True)`; 422 if it is not one), `limit` 1 to 100 (10) |
| `GET /api/names/search?text=&type=&k=&profile=` | (`pangloss-names`) The items whose names are nearest to `text`: `{"status", "profile", "results"}`, reference views each with a `score`, nearest first; `k` from 1 to 100; unpublished documents only for a reader logged in ([names](names.md)) |
| `GET /api/vectors/status` | (logged in) For each part and profile: the generation in use, when built, the count, and whether a rebuild is due, with the reasons in words |

## Comparison of statements (`pangloss_compare`) 🚧

An installed `pangloss_compare` adds one route ([comparison](compare.md#the-comparison-and-its-route-)):

| Route | Gives |
|---|---|
| `GET /api/compare/{type}/{ref}` | The statement `ref` (its id) of the class `type` (its own, or one above it) compared with the statements it is paired with: `{statement, pairs, more}`, `statement` and each pair's `other` with id, class, label and head (id, class, label); each pair with what is worked out (`relation`, `likelihood`, `fields`, `how`, `reported`, `within`, `strength`, `superseded`, `first` and `second`, a prescription first, `common`), how it was found (`found: "rule"`, `by`: `[{field, entity, kind}]`), and its judgements (`judgements`, newest first, each `{id, type, verdict, fields, note, createdBy, createdWhen, changedSinceCited}`; `judged` the newest's verdict or null). The newest judgement overrides `relation` and `fields` (`two_events` is `two`; `how` empty, `reported` false), and `workedOut` keeps the maths' (`relation`, `fields`, `how`, `reported`). The strongest first, `two` and `nothing` last. What the reader may see, as for `GET /api/NAME/{id}`, judgements too: a 404, the same for each, for no such class, an entity class, an id of nothing or of another class, a class that is not compared, a statement the reader may not see; 422 for an id that is not one. Writes nothing. A judgement is written by the ordinary `POST /api/NAME` of the project's class below `EventJudgement` |

## Writing in the name of others ✅

`POST /api/NAME` takes, from an admin only (403 otherwise; 422 for a name that is not a user):
`created_by` (repeated: the people who made it, in order), `toolchain` with `toolchain_version` and `toolchain_date`
(the program that made it, and which run), and with `pangloss-review` `review_assigned_to`. `meta.createdBy` is then
the list of those makers and `meta.uploadedBy` the admin. A `toolchain` that is a person or disabled is a 422
(`PanglossWriteRefused`, the words an update's refusal has) before anything is read, on this route, the
with-companions route ✅ (2026-12-10) and `POST /api/create-heads` (2026-12-16); a disabled person may be named in `created_by`. See
[users.md](users.md#toolchains-and-who-made-an-item-).

`PUT /api/NAME/{id}` takes, from an admin only (403 otherwise), `toolchain` with `toolchain_version` and
`toolchain_date` (not `created_by`: an update has one maker): the update is recorded as made by that toolchain
(`meta.updatedBy`, the version in history, what review is told of a write by a toolchain) and its record keeps the
admin as `uploaded_by`. A name that is not a user, is a person, or is a disabled toolchain is a 422
(`PanglossWriteRefused`), before anything is read ✅ (2026-12-09).
