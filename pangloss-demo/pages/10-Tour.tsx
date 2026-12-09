import {
  getModel,
  kindRule,
  kindTint,
  PageTitle,
  pluralNameOf,
  useModels,
  useTranslations,
} from "@pangloss/interface-core";
import { For } from "solid-js";

const linkClass = "font-medium text-slate-900 underline underline-offset-2 hover:text-slate-600";

/** A page of the interface that is not a list of a type: its address, and the slot and English of its link */
interface Place {
  href: string;
  slot: string;
  english: string;
}

/** A feature of Pangloss, and where it is seen: the lists of types whose items show it, and other pages */
interface Stop {
  slot: string;
  english: string;
  types?: string[];
  places?: Place[];
}

const CALENDAR: Place = { href: "/calendar", slot: "demo_tour_link_calendar", english: "the calendar" };
const REVIEW: Place = { href: "/review", slot: "demo_tour_link_review_queue", english: "the review queue" };
const IDENTIFICATIONS: Place = {
  href: "/review/identifications",
  slot: "demo_tour_link_identifications",
  english: "the toolchain's identifications",
};
const MERGES: Place = { href: "/merges", slot: "demo_tour_link_merges", english: "merges" };
const ADMIN: Place = { href: "/admin", slot: "demo_tour_link_admin", english: "administration" };
const USERS: Place = { href: "/users", slot: "demo_tour_link_users", english: "users" };

// (each stop links to the lists of types, never to an item by its id: the data is made again by `reset.sh`)
const STOPS: Stop[] = [
  {
    slot: "demo_tour_factoids",
    english:
      "A factoid is what one source says, at a page, as statements nested in it; statements can sit in semantic spaces (denied, ordered, hoped for), and the bands round them say so.",
    types: ["Factoid", "Source"],
  },
  {
    slot: "demo_tour_entities",
    english:
      "People, groups and places are entities: documents refer to them, and each entity's page lists what refers to it, by field or on a timeline (the console's Sort by date).",
    types: ["Person", "Group", "Place", "Office"],
  },
  {
    slot: "demo_tour_dates",
    english: "Dates are uncertain and Julian: ranges, approximate and unknown dates, periods and feasts of the calendar.",
    types: ["Feast"],
    places: [CALENDAR],
  },
  {
    slot: "demo_tour_typology",
    english: "Vocabularies of types in a hierarchy, dragged into place, with labels in several languages.",
    types: ["OccupationType", "OfficeType"],
  },
  {
    slot: "demo_tour_review",
    english:
      "Factoids are reviewed before they are published; names not yet identified wait to be reconciled, and a toolchain's suggestions to be confirmed (log in).",
    places: [REVIEW, IDENTIFICATIONS],
  },
  {
    slot: "demo_tour_identity",
    english:
      "Two records of one person are merged (and can be unmerged), or said to be one by a statement that cites its evidence.",
    types: ["SamePerson"],
    places: [MERGES],
  },
  {
    slot: "demo_tour_derived",
    english: "Rules derive relations and whole factoids from what people wrote; each says what it rests on.",
    types: ["DerivedFactoid"],
  },
  {
    slot: "demo_tour_compare",
    english:
      "Statements that may tell of one event are compared side by side, and a person's judgement of them is kept; a denied statement's expectedness is judged too.",
    types: ["StatementJudgement", "NegativeExpectation"],
  },
  {
    slot: "demo_tour_sources",
    english: "Sources with every kind of field, a seal drawn by the demo's own card, and books and letters from Zotero.",
    types: ["Source", "Book", "Letter"],
  },
  {
    slot: "demo_tour_notes",
    english: "The demo's own list page and item page: research notes as cards, and a note's text as prose.",
    types: ["ResearchNote"],
  },
  {
    slot: "demo_tour_history",
    english: "Every version of every item is kept: History in an item's console shows them, compares and restores (log in).",
    types: ["Factoid"],
  },
  {
    slot: "demo_tour_admin",
    english: "Jobs that run for a long time, the state of similarity, and the users (log in as an administrator).",
    places: [ADMIN, USERS],
  },
];

// The tour (`/tour`, linked first in the console of the homepage and of the project's pages): where each feature of
// Pangloss is seen in the demo
export default function Tour() {
  const definitions = useModels();
  const { t, modelName } = useTranslations();
  const known = (type: string) => getModel(definitions, type) !== undefined;
  // (a type the tour names that is no model, renamed or removed, has no link: said where it is seen while the demo
  // is changed; `test_demo_tour.py` holds the names to the demo's models)
  if (import.meta.env.DEV) {
    for (const type of new Set(STOPS.flatMap((stop) => stop.types ?? []))) {
      if (!known(type)) console.warn(`The tour names the type ${type}, which is not a model of the demo`);
    }
  }
  return (
    <main class="mx-auto max-w-3xl px-6 py-12">
      <PageTitle section={t("page_tour", "Tour")} />
      <h1 class="text-4xl font-semibold tracking-tight text-slate-800">{t("page_tour", "Tour")}</h1>
      <p class="mt-8 leading-relaxed text-slate-700">
        {t(
          "demo_tour_intro",
          "Every feature of Pangloss is used somewhere in the demo. Here is where to look for each: the lists named below, and the items in them.",
        )}
      </p>
      <ol class="mt-8 flex flex-col gap-6" data-testid="tour">
        <For each={STOPS}>
          {(stop) => (
            <li class="flex flex-col gap-2 border-t-[0.5px] border-slate-400/70 pt-5">
              <p class="leading-relaxed text-slate-700">{t(stop.slot, stop.english)}</p>
              <div class="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                <For each={(stop.types ?? []).filter(known)}>
                  {(type) => (
                    <a
                      href={`/${type}`}
                      data-type-info={type}
                      data-testid="tour-type"
                      class={[
                        "rounded-xs border-[0.5px] px-2 py-0.5 text-xs font-semibold uppercase select-none hover:brightness-95",
                        kindTint(getModel(definitions, type)?.kind, getModel(definitions, type)?.interfaceMeta?.colour),
                        kindRule(getModel(definitions, type)?.kind, getModel(definitions, type)?.interfaceMeta?.colour),
                      ]}
                    >
                      {pluralNameOf(modelName, type)}
                    </a>
                  )}
                </For>
                <For each={stop.places ?? []}>
                  {(place) => (
                    <a href={place.href} class={["text-sm", linkClass]}>
                      {t(place.slot, place.english)}
                    </a>
                  )}
                </For>
              </div>
            </li>
          )}
        </For>
      </ol>
    </main>
  );
}
