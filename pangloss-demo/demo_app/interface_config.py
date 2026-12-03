"""What the demo tells the interface that is not about one model (`InterfaceConfig`,
implementation_docs/interface-modules-implementation.md): its sections of the navigation bar and what goes in them, how
it would turn off a part of the installed modules (it turns off none), and the pattern of the band of a kind of semantic space."""

from pangloss_interface import InterfaceConfig, NavLink, NavModel

config = InterfaceConfig(
    # (the sections the demo adds, after Documents and Entities; the models' own `nav_section` places the rest)
    sections=["Research", "Sources", "Offices"],
    nav=[
        NavModel("Factoid", label="Factoids", section="Research", order=1),
        NavModel("DerivedFactoid", label="Derived factoids", section="Research", order=2),
        NavModel("ResearchNote", label="Notes", section="Research", order=3),
        NavModel("Source", label="Sources", section="Sources", order=1),
        NavModel("Letter", label="Letters", section="Sources", order=2),
        NavModel("Book", label="Books", section="Sources", order=3),
        NavModel("Office", label="Offices", section="Offices", order=1),
        # (a page of an interface module, for someone logged in: the merges of entities made, to check or undo)
        NavLink("Merges", href="/merges", section="Research", order=10, requires_login=True),
        NavLink(
            "Regesta Imperii",
            href="https://www.regesta-imperii.de/",
            section="Sources",
            order=20,
            external=True,
        ),
    ],
    # (parts the installed modules add that the project does not want, as "app:key": the demo shows every feature, so
    # none. To take the console's button that sorts what refers to an item by date off every page, for instance:)
    disabled=[
        # "pangloss_dates:SortByDate",
    ],
    # (what a source denies is crossed through, in every space of that kind that does not say otherwise)
    space_bands={"denies": "cross"},
)
