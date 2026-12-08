"""The demo's own job on the admin page (`/admin`; found by `pangloss_admin`, nothing else imports this module).

`demo_counts` counts the factoids by their state of review, and writes the counts to its log. With "Store on sources",
it also counts the factoids that cite each source and keeps the number on the source (`Source.factoid_count`, a
computed field: no new version is made). Its words are in `translations/ui.jsonc`."""

from pangloss_admin import Choice, Flag, JobContext, JobKind

STATUSES = {
    "all": ("unchecked", "errors_found", "published"),
    "unpublished": ("unchecked", "errors_found"),
    "published": ("published",),
}


async def count(context: JobContext) -> None:
    from pangloss_core.storage import storage_of
    from pangloss_review import ReviewStatus, service

    from demo_app.models import Source

    statuses = STATUSES[context.options["statuses"]]
    store = context.options["store_on_sources"]
    steps = len(statuses) + (1 if store else 0)
    counts: dict[str, int] = {}
    for step, status in enumerate(statuses):
        context.progress(step, steps, status)
        found = await service.queue([ReviewStatus(status)], type="Factoid", page_size=1)
        counts[status] = found.count
        print(f"{status}: {found.count} factoids", flush=True)
    context.progress(len(statuses), steps, "sources", counts={"factoids": sum(counts.values())})
    if store:
        operations = storage_of().operations
        sources = 0
        page = 1
        while True:
            # (the newest first, by id: a cheap order, and one that does not move while the labels change)
            listed = await Source.list(page_number=page, page_size=100, order="newest")
            for reference in listed.results:
                source = await Source.get(reference.id)
                if source is None:
                    continue
                cited = await source.count_factoids()
                await operations.set_computed(source.id, {"factoid_count": cited})
                print(f"{source.label}: cited by {cited} factoids", flush=True)
                sources += 1
            if not listed.next_page:
                break
            page = listed.next_page
        counts["sources"] = sources
    context.progress(
        steps, steps, "", counts={"factoids": sum(v for k, v in counts.items() if k != "sources"), **counts}
    )


jobs = [
    JobKind(
        "demo_counts",
        count,
        options=(
            Choice("statuses", ("all", "unpublished", "published"), "all"),
            Flag("store_on_sources"),
        ),
    )
]
