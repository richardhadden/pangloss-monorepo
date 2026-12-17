// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { ApiClient } from "../api";
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  ModelsProvider,
  ModulesProvider,
  useIncomingView,
} from "../context";
import type { IncomingViewState } from "../context";
import { defineModule } from "../schema";
import type {
  ComponentMap,
  FieldDefinition,
  IncomingViewProps,
  ItemSectionProps,
  ModelDefinition,
  ModelDefinitions,
  ModuleManifest,
} from "../types";
import { ItemContents } from "./ItemContents";
import { ItemSections } from "./ItemSections";
import { ReferenceChip } from "./ReferenceChip";

const field = (
  name: string,
  key: string,
  kind: FieldDefinition["kind"] = "literal",
) =>
  ({
    name,
    key,
    kind,
    description: null,
    dbField: false,
    readOnly: false,
    required: false,
    nullable: false,
  }) as FieldDefinition;

const model = (
  name: string,
  kind: ModelDefinition["kind"],
  fields: FieldDefinition[] = [],
  incoming: ModelDefinition["incoming"] = [],
  interfaceMeta: ModelDefinition["interfaceMeta"] = null,
): ModelDefinition => ({
  name,
  kind,
  abstract: false,
  description: null,
  parent: null,
  concreteTypes: [],
  typeParameters: [],
  createWithId: false,
  createDirectly: true,
  globalSearch: true,
  acceptUrlAsId: false,
  requireLabel: true,
  useInSemanticSpaceLabel: true,
  interfaceMeta,
  fields,
  incoming,
});

// (what a dateable document has of its date: only in the database, and in its reference)
const dateCopies = () =>
  ["date_sort_day", "date_end_sort_day", "date_text"].map((name) => ({
    ...field(name.replaceAll("_", " "), name.replace(/_(\w)/g, (_, c: string) => c.toUpperCase())),
    dbField: true,
    readOnly: false,
  }));

const definitions: ModelDefinitions = {
  models: {
    Factoid: model("Factoid", "Document", [
      field("year", "year"),
      {
        ...field("nicknames", "nicknames", "annotatedValue"),
        model: "WithCertainty",
        valueType: { type: "string" },
        many: true,
      } as unknown as FieldDefinition,
      field("statements", "statements", "relation"),
      field("involves", "involves", "relation"),
      {
        ...field("known_as", "knownAs", "annotatedValue"),
        model: "WithCertainty",
        valueType: { type: "string" },
      } as unknown as FieldDefinition,
    ]),
    WithCertainty: model("WithCertainty", "AnnotatedValue", [
      field("value", "value"),
      field("certainty", "certainty"),
    ]),
    Activity: model("Activity", "Document", [
      field("activity_type", "activityType"),
      field("places", "places", "relation"),
      field("done", "done"),
      field("date", "date", "embedded"),
      field("note", "note"),
    ]),
    Involves: model("Involves", "ReifiedRelation", [
      field("certainty", "certainty"),
      field("target", "target", "relation"),
    ]),
    Claim: model("Claim", "ReifiedRelationDocument", [
      field("target", "target", "relation"),
    ]),
    Date: model("Date", "Embedded", [field("when", "when")]),
    Person: model("Person", "Entity"),
    Alternative: model(
      "Alternative",
      "Conjunction",
      [field("alternatives", "alternatives", "relation")],
      [],
      { colour: null, listPage: null, itemPage: null, viewCard: null, editCard: null, collapse: true },
    ),
    Identification: model(
      "Identification",
      "ReifiedRelation",
      [field("identified_by", "identifiedBy"), field("target", "target", "relation")],
      [],
      { colour: "violet", listPage: null, itemPage: null, viewCard: null, editCard: null, collapse: true },
    ),
    AtPage: model(
      "AtPage",
      "ReifiedRelation",
      [field("page", "page"), field("target", "target", "relation")],
      [],
      { colour: null, listPage: null, itemPage: null, viewCard: null, editCard: null, collapse: true, headless: true } as ModelDefinition["interfaceMeta"],
    ),
    Gloss: model("Gloss", "Document", [
      // (all it can hold, one, and it must: the relation is shown without its head)
      {
        ...field("source", "source", "relation"),
        required: true,
        many: false,
        options: [{ kind: "reifiedRelation", type: "AtPage", edgeModel: null, params: {} }],
      } as unknown as FieldDefinition,
      // (one of several: it has its head, and folds)
      { ...field("cites", "cites", "relation"), many: true, options: [{ kind: "reifiedRelation", type: "AtPage", edgeModel: null, params: {} }] } as unknown as FieldDefinition,
    ]),
    Place: model(
      "Place",
      "Entity",
      [],
      [{ name: "happened_here", key: "happenedHere", sources: [] }],
    ),
    // (what refers to a person can be dateable: a birth, an office; a note cannot)
    Witness: model(
      "Witness",
      "Entity",
      [],
      [
        { name: "born_reverse", key: "bornReverse", sources: [] },
        { name: "held_reverse", key: "heldReverse", sources: [] },
        { name: "about_reverse", key: "aboutReverse", sources: [] },
      ],
    ),
    Birth: {
      ...model("Birth", "Document", dateCopies()),
      traits: ["Dateable", "SingleDateable"],
    },
    Office: { ...model("Office", "Document", dateCopies()), traits: ["Dateable"] },
    Note: { ...model("Note", "Document"), traits: [] },
    Negative: model(
      "Negative",
      "SemanticSpace",
      [field("contents", "contents", "relation")],
      [],
      {
        colour: "rose",
        listPage: null,
        itemPage: null,
        viewCard: null,
        editCard: null,
      },
    ),
  },
  enums: {},
};

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

// (the view of what refers to the item, as the console has it: a module's button chooses it)
let incoming: IncomingViewState;
function Probe() {
  incoming = useIncomingView();
  return null;
}

// (a module with a view that takes the offices, and a section after the item's contents)
const offices = defineModule({
  name: "offices",
  components: {},
  incomingViews: {
    Held: {
      takes: (item) => item.type === "Office",
      component: async () => ({
        default: (props: IncomingViewProps) => (
          <section data-testid="held">
            {props.type}/{props.id}: {props.entries.map((entry) => entry.item.label).join(", ")}
          </section>
        ),
      }),
    },
  },
  itemSections: {
    Extra: async () => ({
      default: (props: ItemSectionProps) => <aside data-testid="extra">{`${props.model.name} ${props.id}`}</aside>,
    }),
  },
  itemNotices: {
    Warned: async () => ({
      default: (props: ItemSectionProps) => <p data-testid="warned">{`${props.model.name} ${props.id}`}</p>,
    }),
  },
});
const settle = () => new Promise((resolve) => setTimeout(resolve));

function show(item: Record<string, unknown>, modules: ModuleManifest[] = [], disabled?: string[]) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ConsoleMountProvider>
        <Probe />
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={{ ...definitions, disabled }}>
            <ModulesProvider modules={modules}>
              <ItemSections item={item} place="before" />
              <ItemContents item={item} />
              <ItemSections item={item} />
            </ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      </ConsoleMountProvider>
    ),
    container,
  );
  return container;
}

const place = { id: "p1", type: "Place", label: "Rome" };
const activity = {
  id: "a1",
  type: "Activity",
  label: "A crowning",
  activityType: "ceremony",
  done: true,
  note: "",
  places: [place],
  date: { id: "d1", type: "Date", when: "0800-12-25" },
};

test("the keys are on the left, in the order of the model, the contents on the right", () => {
  const host = show({ id: "f1", type: "Factoid", year: 800, statements: [] });
  expect([...host.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual([
    "year",
  ]);
  expect(host.querySelector("dd")?.textContent).toBe("800");
});

test("a field with nothing in it is left out; a yes or a no is said", () => {
  const host = show(activity);
  const keys = [...host.querySelectorAll("dl")[0].querySelectorAll(":scope > div > dt")];
  expect(keys.map((dt) => dt.textContent)).toEqual([
    "activity type",
    "places",
    "done",
    "date",
  ]);
  expect(host.textContent).toContain("Yes");
});

test("a member of an enum is said by its name, not by the value that is stored", () => {
  const activityType = definitions.models.Activity.fields.find((each) => each.key === "activityType")!;
  const before = { ...activityType };
  Object.assign(activityType, { kind: "literal", type: { type: "enum", enum: "ActivityType" } });
  (definitions.enums as Record<string, unknown>).ActivityType = {
    name: "ActivityType",
    members: [
      { name: "Meeting", value: "meeting" },
      { name: "Ceremony", value: "ceremony" },
    ],
  };
  try {
    const host = show(activity);
    expect(host.querySelector("dd")?.textContent).toBe("Ceremony");
    dispose?.();
    // (a value the enum does not have, as data from before a member was taken away, is shown as it is)
    const other = show({ ...activity, activityType: "journey" });
    expect(other.querySelector("dd")?.textContent).toBe("journey");
  } finally {
    Object.assign(activityType, before);
    delete (definitions.enums as Record<string, unknown>).ActivityType;
  }
});

test("an entity is a chip: its type on the left, its label on the right, a link", () => {
  const host = show(activity);
  const chip = host.querySelector('a[href="/Place/p1"]')!;
  expect(chip.children[0].textContent).toBe("Place");
  expect(chip.children[1].textContent).toBe("Rome");
});

test("what is nested is laid out the same way, inside a block with its type at the head", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    year: 800,
    statements: [activity],
  });
  const nested = host.querySelectorAll("dl")[1];
  expect(nested).toBeTruthy();
  expect(nested.closest("dd")?.textContent).toContain("Activity");
  expect(nested.textContent).toContain("ceremony");
  // (and one more inside that: the embedded date, which has no block and no type of its own, only its rows indented)
  expect(host.querySelectorAll("dl").length).toBe(3);
  const date = host.querySelectorAll("dl")[2];
  expect(date.parentElement?.className).toContain("pl-4");
  expect(date.parentElement?.textContent).not.toContain("Date");
  expect(date.textContent).toContain("0800-12-25");
});

test("a nested block is marked with its id (for what points at a part: a review comment); an entity is not", () => {
  const host = show({ id: "f1", type: "Factoid", year: 800, statements: [activity] });
  const marked = [...host.querySelectorAll<HTMLElement>("[data-item-id]")].map((e) => e.dataset.itemId);
  expect(marked).toEqual(["a1"]);
  expect(host.querySelector('[data-item-id="a1"]')?.textContent).toContain("A crowning");
});

test("a semantic space is a band round what is in it, in the colour of its model", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    statements: [{ id: "n1", type: "Negative", contents: [activity] }],
  });
  const band = host.querySelector(".bg-rose-400\\/15")!;
  expect(band.textContent).toContain("Negative");
  expect(band.textContent).toContain("A crowning");
  // (the name is above what is in the band, not beside it)
  expect(band.className).toContain("flex-col");
});

test("a reified relation document is laid out like a reified relation, with its label", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    involves: { id: "r1", type: "Claim", label: "A claim", target: place },
  });
  expect(host.textContent).toContain("A claim");
  expect(host.textContent).not.toMatch(/target/i);
  expect([...host.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
    "involves",
  ]);
});

test("what refers to an item from elsewhere follows, as chips", () => {
  const host = show({
    ...place,
    happenedHere: [{ id: "a1", type: "Activity", label: "A crowning" }],
  });
  expect(host.querySelector("dt")?.textContent).toBe("happened here");
  expect(host.querySelector('a[href="/Activity/a1"]')).toBeTruthy();
});

test("a chip for what refers to an item from inside semantic spaces is wrapped in a band for each", () => {
  const host = show({
    ...place,
    happenedHere: [
      {
        id: "a1",
        type: "Activity",
        label: "A crowning",
        meta: {
          path: [
            { kind: "document", type: "Factoid", id: "f9", field: "statements" },
            { kind: "space", type: "Negative", id: "n1", field: "contents" },
            { kind: "space", type: "Hypothetical", id: "h1", field: "contents" },
          ],
        },
      },
      {
        id: "a2",
        type: "Activity",
        label: "A feast",
        meta: { path: [] },
      },
    ],
  });
  const chip = (id: string) => host.querySelector(`a[href="/Activity/${id}"]`)!;
  const bands = (id: string) =>
    [...host.querySelectorAll("span.uppercase")]
      .filter(
        (band) =>
          band.parentElement?.contains(chip(id)) && !chip(id).contains(band),
      )
      .map((band) => band.textContent);
  expect(bands("a1")).toEqual(["Negative", "Hypothetical"]);
  expect(bands("a2")).toEqual([]);
});

test("a reified relation has no key for what it holds: that fills the width of the block", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    involves: { id: "r1", type: "Involves", target: place },
  });
  const keys = [...host.querySelectorAll("dt")].map((dt) => dt.textContent);
  expect(keys).toEqual(["involves"]);
  expect(host.textContent).not.toMatch(/target/i);
  const chip = host.querySelector('a[href="/Place/p1"]')!;
  expect(chip.closest("dd")?.querySelectorAll("dl").length).toBe(1);
});

test("a reified relation shows its own fields, apart from what it holds", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    involves: {
      id: "r1",
      type: "Involves",
      certainty: "high",
      target: [place],
    },
  });
  expect([...host.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual([
    "involves",
    "certainty",
  ]);
  // (what it holds comes first, above what is said of the relation)
  const target = host.querySelector('a[href="/Place/p1"]')!;
  const own = [...host.querySelectorAll("dt")].find((dt) => dt.textContent === "certainty")!;
  expect(target.compareDocumentPosition(own) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("the full trail of a chip: the spaces and documents it is nested in after its head, outermost first", () => {
  const head = { kind: "document", type: "Factoid", id: "f9", field: "statements" };
  const host = show({
    ...place,
    happenedHere: [
      {
        id: "a2",
        type: "Activity",
        label: "A feast",
        meta: {
          path: [
            head,
            { kind: "space", type: "Negative", id: "n1", field: "contents" },
            { kind: "document", type: "Activity", id: "a9", field: "places" },
          ],
        },
      },
      // (nested in the head alone: the head is not a band, a page shows it apart)
      { id: "a3", type: "Activity", label: "A toast", meta: { path: [head] } },
      // (behind a reified relation: the relation is passed over, the document before it is not)
      {
        id: "a4",
        type: "Activity",
        label: "A dance",
        meta: {
          path: [
            head,
            { kind: "document", type: "Factoid", id: "f8", field: "involves" },
            { kind: "reified", type: "Involves", id: "r1", field: "target" },
          ],
        },
      },
    ],
  });
  const bands = (id: string) => {
    const chip = host.querySelector(`a[href="/Activity/${id}"]`)!;
    return [...host.querySelectorAll("span.uppercase")]
      .filter((b) => b.parentElement?.contains(chip) && !chip.contains(b))
      .map((b) => b.textContent);
  };
  expect(bands("a2")).toEqual(["Negative", "Activity"]);
  expect(bands("a3")).toEqual([]);
  expect(bands("a4")).toEqual(["Factoid"]);
});

test("what refers to an item through a reified relation is shown with the field, in its document", () => {
  const host = show({
    ...place,
    happenedHere: [
      {
        id: "f1",
        type: "Factoid",
        meta: {
          path: [
            { kind: "document", type: "Factoid", id: "f0", field: "statements" },
            { kind: "space", type: "Negative", id: "n1", field: "contents" },
          ],
        },
        involves: {
          id: "r1",
          type: "Involves",
          certainty: "high",
          target: place,
        },
      },
    ],
  });
  const dd = host.querySelector("dd")!;
  // (the document is a block, not a chip: its head bar, with its type, is the link to it; its fields are not in the link)
  const link = dd.querySelector('a[href="/Factoid/f1"]')!;
  expect(link.textContent).toBe("Factoid");
  expect(link.querySelector("dl")).toBeNull();
  expect(link.className).not.toContain("underline");
  expect(dd.textContent).toContain("involves");
  expect(dd.textContent).toContain("high");
  expect(dd.textContent).toContain("Negative");
  // (the item itself: where the reader is, not a link)
  expect(dd.querySelector('a[href="/Place/p1"]')).toBeNull();
  expect(dd.querySelector("[aria-current=page]")?.textContent).toBe("Rome");
});

// (a reified relation with a card of its own, which says whether it was told it is in a list of what refers to an item)
const cards = defineModule({
  name: "cards",
  components: {
    Card: async () => ({
      default: (props: { type: string; context: string; incoming?: boolean }) => (
        <p data-testid="own-card" data-context={props.context} data-incoming={props.incoming ? "yes" : "no"}>
          {props.type}
        </p>
      ),
    }),
  },
});
const withCard = {
  ...definitions,
  models: {
    ...definitions.models,
    Factoid: model("Factoid", "Document", [field("described", "described", "relation")]),
    Described: model("Described", "ReifiedRelation", [field("target", "target", "relation")], [], {
      colour: null,
      listPage: null,
      itemPage: null,
      viewCard: { module: "cards", name: "Card" },
      editCard: null,
    }),
  },
};

function showWithCard(item: Record<string, unknown>) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ConsoleMountProvider>
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={withCard}>
            <ModulesProvider modules={[cards]}>
              <ItemContents item={item} />
            </ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      </ConsoleMountProvider>
    ),
    container,
  );
  return container;
}

test("a card a model names is told when it is part of a document in a list of what refers to the item", async () => {
  const described = { id: "r1", type: "Described", target: [place] };
  // (on the page of the place: in what refers to it)
  const there = showWithCard({ ...place, happenedHere: [{ id: "f1", type: "Factoid", described }] });
  await vi.waitFor(() => expect(there.querySelector("[data-testid=own-card]")).not.toBeNull());
  const card = there.querySelector<HTMLElement>("[data-testid=own-card]")!;
  expect([card.dataset.context, card.dataset.incoming]).toEqual(["embedded", "yes"]);
  dispose?.();
  document.body.innerHTML = "";

  // (on the page of its own document: not)
  const own = showWithCard({ id: "f1", type: "Factoid", described });
  await vi.waitFor(() => expect(own.querySelector("[data-testid=own-card]")).not.toBeNull());
  const ownCard = own.querySelector<HTMLElement>("[data-testid=own-card]")!;
  expect([ownCard.dataset.context, ownCard.dataset.incoming]).toEqual(["embedded", "no"]);
});

test("an annotated value is its value, as the field's own, without its type or a key for the value; then what is said of it", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    knownAs: { value: "Karolus Magnus", certainty: 5 },
  });
  expect([...host.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual(["known as", "certainty"]);
  expect(host.textContent).not.toMatch(/WithCertainty|value/);
  const value = [...host.querySelectorAll("span")].find((span) => span.textContent === "Karolus Magnus")!;
  const certainty = [...host.querySelectorAll("dt")].find((dt) => dt.textContent === "certainty")!;
  expect(value.compareDocumentPosition(certainty) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("a list of annotated values shows each, with what is said of it", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    nicknames: [
      { value: "Karl", certainty: 5 },
      { value: "Charles", certainty: 2 },
    ],
  });
  const texts = [...host.querySelectorAll("span")].map((span) => span.textContent);
  expect(texts).toContain("Karl");
  expect(texts).toContain("Charles");
  expect([...host.querySelectorAll("dt")].filter((dt) => dt.textContent === "certainty")).toHaveLength(2);
});

const smith = { id: "p1", type: "Person", label: "Smith", edgeProperties: { probability: 0.9 } };
const jones = { id: "p2", type: "Person", label: "Jones" };
const identified = (people: object[], identifiedBy = "") => ({
  id: "f1",
  type: "Factoid",
  involves: [
    {
      id: "i1",
      type: "Identification",
      identifiedBy,
      target: [{ id: "a1", type: "Alternative", alternatives: people }],
    },
  ],
});

test("a relation that collapses is only the chip of the one it holds, with a marker in its colour", () => {
  const host = show(identified([smith]));
  expect(host.querySelector('a[href="/Person/p1"]')).toBeTruthy();
  expect(host.textContent).toContain("0.9");
  // (no blocks: no head bars, no rows of their own)
  expect(host.querySelectorAll("dl").length).toBe(1);
  expect(host.textContent).not.toContain("Alternative");
  const marker = host.querySelector("button[aria-label='Show the whole Identification']")!;
  expect(marker.className).toContain("bg-violet-200");
  // (the marker of the outer one only: the Alternative inside it is folded into it)
  expect(host.querySelectorAll("button").length).toBe(1);
});

test("its own filled plain fields follow the chip, each with its name", () => {
  const host = show(identified([smith], "Smyth"));
  const chip = host.querySelector('a[href="/Person/p1"]')!;
  const name = [...host.querySelectorAll("span")].find((s) => s.textContent === "identified by")!;
  const text = [...host.querySelectorAll("span")].find((s) => s.textContent === "Smyth")!;
  expect(name.className).toContain("uppercase");
  expect(chip.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(name.compareDocumentPosition(text) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(host.querySelectorAll("dl").length).toBe(1);
});

test("with two alternatives nothing collapses", () => {
  const host = show(identified([smith, jones]));
  expect(host.querySelector("button[aria-label='Show the whole Identification']")).toBeNull();
  expect(host.textContent).toContain("Identification");
  expect(host.textContent).toContain("Alternative");
});

test("the marker shows the whole of it in place, and the fold button on its head collapses it again", () => {
  const host = show(identified([smith], "Smyth"));
  (host.querySelector("button[aria-label='Show the whole Identification']") as HTMLButtonElement).click();
  flush();
  expect(host.textContent).toContain("Identification");
  expect(host.querySelector("button[aria-label='Show the whole Identification']")).toBeNull();
  // (what is inside keeps its own rule: the Alternative stays collapsed, with its own marker)
  expect(host.querySelector("button[aria-label='Show the whole Alternative']")).toBeTruthy();
  expect([...host.querySelectorAll("dt")].map((dt) => dt.textContent)).toEqual(["involves", "identified by"]);
  (host.querySelector("button[aria-label='Fold Identification']") as HTMLButtonElement).click();
  flush();
  expect(host.querySelector("button[aria-label='Show the whole Identification']")).toBeTruthy();
  expect(host.querySelectorAll("dl").length).toBe(1);
});

test("a conjunction that is shown whole can be folded from its head too", () => {
  const host = show({
    id: "f1",
    type: "Factoid",
    involves: [{ id: "a1", type: "Alternative", alternatives: [smith] }],
  });
  (host.querySelector("button[aria-label='Show the whole Alternative']") as HTMLButtonElement).click();
  flush();
  expect(host.textContent).toContain("Alternative");
  (host.querySelector("button[aria-label='Fold Alternative']") as HTMLButtonElement).click();
  flush();
  expect(host.textContent).not.toContain("Alternative");
});

const witness = {
  id: "w1",
  type: "Witness",
  label: "Ada",
  bornReverse: [
    { id: "b1", type: "Birth", label: "Born in Rome", dateSortDay: 2268924, dateText: "1500" },
  ],
  heldReverse: [
    {
      id: "o1",
      type: "Office",
      label: "Bishop",
      dateSortDay: 2268924 + 3700,
      dateEndSortDay: 2268924 + 7400,
      dateText: "1510–1520",
    },
    { id: "o2", type: "Office", label: "Abbot", dateSortDay: 2268000, dateText: "?" },
    { id: "o3", type: "Office", label: "Notary", dateSortDay: 2268924 - 3600, dateText: "1490" },
  ],
  aboutReverse: [{ id: "n1", type: "Note", label: "A note" }],
};

test("a module's view of what refers to an item: offered while it takes some, then it shows that, the rest by field", async () => {
  localStorage.clear();
  let host = show(witness, [offices]);
  // (the module also has a section, which has no boundary of its own: the page is there once its code is)
  await settle();
  flush();
  expect(incoming.offered("offices:Held")).toBe(true);
  expect(incoming.chosen()).toBeUndefined();
  expect(host.querySelector("[data-testid=held]")).toBeNull();
  expect(host.textContent).toContain("held reverse");

  incoming.choose("offices:Held");
  flush();
  await settle();
  flush();
  // (what it takes, given to it after the fields; what it does not take, by field)
  expect(host.querySelector("[data-testid=held]")!.textContent).toBe("Witness/w1: Bishop, Abbot, Notary");
  const facts = host.querySelector("[data-testid=incoming-by-field]")!;
  expect(facts.textContent).not.toContain("held reverse");
  expect(facts.querySelector('a[href="/Note/n1"]')).toBeTruthy();
  expect(facts.querySelector('a[href="/Birth/b1"]')).toBeTruthy();
  // (the choice is remembered from one page to the next)
  expect(localStorage.getItem("pangloss.incomingView")).toBe("offices:Held");
  dispose?.();
  document.body.innerHTML = "";

  // (nothing it takes: not offered, and by field though it is chosen)
  host = show({ ...witness, heldReverse: [] }, [offices]);
  await settle();
  flush();
  expect(incoming.offered("offices:Held")).toBe(false);
  expect(host.querySelector("[data-testid=held]")).toBeNull();
  expect(host.textContent).toContain("born reverse");
  localStorage.clear();
});

test("a module's notice comes before the item's contents, and its section after; a project can disable it", async () => {
  let host = show(witness, [offices]);
  await settle();
  flush();
  const notice = host.querySelector("[data-testid=warned]")!;
  const section = host.querySelector("[data-testid=extra]")!;
  expect(notice.textContent).toBe("Witness w1");
  // (the notice is first in the page, the section last: each kind is drawn only in its own place)
  expect(notice.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(host.firstElementChild).toBe(notice);
  expect(host.querySelectorAll("[data-testid=warned]")).toHaveLength(1);
  expect(host.querySelectorAll("[data-testid=extra]")).toHaveLength(1);
  dispose?.();
  document.body.innerHTML = "";

  host = show(witness, [offices], ["offices:Warned"]);
  await settle();
  flush();
  expect(host.querySelector("[data-testid=warned]")).toBeNull();
  expect(host.querySelector("[data-testid=extra]")).not.toBeNull();
});

test("a module's section follows the item's contents; what the project disables is not there", async () => {
  let host = show(witness, [offices]);
  await settle();
  flush();
  expect(host.querySelector("[data-testid=extra]")!.textContent).toBe("Witness w1");
  dispose?.();
  document.body.innerHTML = "";

  localStorage.setItem("pangloss.incomingView", "offices:Held");
  host = show(witness, [offices], ["offices:Extra", "offices:Held"]);
  await settle();
  flush();
  expect(host.querySelector("[data-testid=extra]")).toBeNull();
  expect(incoming.offered("offices:Held")).toBe(false);
  expect(host.querySelector("[data-testid=held]")).toBeNull();
  localStorage.clear();
});

test("what is only in the database is not shown, and does not make a reference a block", () => {
  const host = show(witness);
  // (the copy of a dateable document's date is a field of its model only in the database)
  expect(host.textContent).not.toContain("date text");
  expect(host.querySelectorAll("[data-block]")).toHaveLength(0);
});

// (an API that answers `getIncoming` from a list of everything that refers by a field)
function incomingApi(all: Record<string, Record<string, unknown>[]>) {
  const asked: [string, unknown][] = [];
  const client = {
    get: async (path: string, query?: Record<string, unknown>) => {
      asked.push([path, query]);
      const field = path.split("/").at(-1)!;
      const size = query!.page_size as number;
      const start = ((query!.page as number) - 1) * size;
      return {
        field,
        count: all[field].length,
        page: query!.page,
        pageSize: size,
        results: all[field].slice(start, start + size),
      };
    },
  } as unknown as ApiClient;
  return { client, asked };
}

function showWithApi(item: Record<string, unknown>, client: ApiClient, modules: ModuleManifest[] = []) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ApiProvider client={client}>
        <ConsoleMountProvider>
          <Probe />
          <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
            <ModelsProvider definitions={definitions}>
              <ModulesProvider modules={modules}>
                <ItemContents item={item} />
              </ModulesProvider>
            </ModelsProvider>
          </ComponentsProvider>
        </ConsoleMountProvider>
      </ApiProvider>
    ),
    container,
  );
  return container;
}

const offices250 = Array.from({ length: 250 }, (_, n) => ({
  id: `o${n}`,
  type: "Office",
  label: `Office ${String(n).padStart(3, "0")}`,
}));

test("an entity read with the first of what refers to it: a row that has more says how many, and reads them when asked", async () => {
  const { client, asked } = incomingApi({ heldReverse: offices250 });
  const host = showWithApi(
    {
      id: "w1",
      type: "Witness",
      label: "A witness",
      heldReverse: offices250.slice(0, 25),
      aboutReverse: [{ id: "n1", type: "Note", label: "A note" }],
      incomingCounts: { heldReverse: 250, aboutReverse: 1 },
    },
    client,
  );
  const links = () => host.querySelectorAll('a[href^="/Office/"]').length;
  expect(links()).toBe(25);
  // (one row has more; the other is all there, and has no button; the counts are not a field)
  const buttons = () => [...host.querySelectorAll<HTMLButtonElement>("[data-testid=incoming-more]")];
  expect(buttons().map((button) => button.textContent)).toEqual(["and 225 more"]);
  expect(host.textContent).not.toContain("incomingCounts");
  expect(asked).toEqual([]);

  // a hundred at a time, whole pages from the start (the 25 are the first of the first page)
  buttons()[0].click();
  await settle();
  flush();
  expect(asked).toEqual([["/Witness/w1/incoming/heldReverse", { page: 1, page_size: 100 }]]);
  expect(links()).toBe(100);
  expect(buttons()[0].textContent).toBe("and 150 more");
  buttons()[0].click();
  await settle();
  flush();
  expect(asked[1]).toEqual(["/Witness/w1/incoming/heldReverse", { page: 2, page_size: 100 }]);
  // (from here it is virtual, which is `lazy`)
  await vi.waitFor(() => expect(links()).toBe(200));
  buttons()[0].click();
  await settle();
  flush();
  expect(links()).toBe(250);
  expect(host.querySelector('a[href="/Office/o249"]')).toBeTruthy();
  // (all read: no button)
  expect(buttons()).toEqual([]);
});

test("an entity read whole (no counts) has no such button, and needs no API", () => {
  const host = show({ id: "w1", type: "Witness", label: "A witness", heldReverse: offices250.slice(0, 30) });
  expect(host.querySelectorAll('a[href^="/Office/"]').length).toBe(30);
  expect(host.querySelector("[data-testid=incoming-more]")).toBeNull();
});

test("a module's view of what refers to an entity says how many it is without, and reads them all when asked", async () => {
  localStorage.clear();
  const { client, asked } = incomingApi({ heldReverse: offices250 });
  const host = showWithApi(
    {
      id: "w1",
      type: "Witness",
      label: "A witness",
      heldReverse: offices250.slice(0, 25),
      incomingCounts: { heldReverse: 250 },
    },
    client,
    [offices],
  );
  await settle();
  flush();
  // (by field: no notice, the row's own button)
  expect(host.querySelector("[data-testid=incoming-not-read]")).toBeNull();
  incoming.choose("offices:Held");
  flush();
  await settle();
  flush();
  const held = () => host.querySelector("[data-testid=held]")!.textContent!;
  expect(held().split(", ")).toHaveLength(25);
  const notice = host.querySelector("[data-testid=incoming-not-read]")!;
  expect(notice.textContent).toContain("225 more refer to this and are not read yet");
  notice.querySelector("button")!.click();
  await settle();
  flush();
  // (every page of the field, five hundred at a time, and the view has them all)
  expect(asked).toEqual([["/Witness/w1/incoming/heldReverse", { page: 1, page_size: 500 }]]);
  expect(held().split(", ")).toHaveLength(250);
  expect(host.querySelector("[data-testid=incoming-not-read]")).toBeNull();
  localStorage.clear();
});

test("an entity read without what refers to it (the counts null) reads the first of each field, and shows them as if they had come with it", async () => {
  const asked: [string, unknown][] = [];
  const client = {
    get: async (path: string, query?: Record<string, unknown>) => {
      asked.push([path, query]);
      if (path.endsWith("/incoming")) {
        return {
          limit: 25,
          counts: { heldReverse: 250, aboutReverse: 1 },
          fields: { heldReverse: offices250.slice(0, 25), aboutReverse: [{ id: "n1", type: "Note", label: "A note" }] },
        };
      }
      return { field: "heldReverse", count: 250, page: 1, pageSize: 100, results: offices250.slice(0, 100) };
    },
  } as unknown as ApiClient;
  const host = showWithApi({ id: "w1", type: "Witness", label: "A witness", incomingCounts: null }, client);
  // (while they are read, a word; the item's own contents are there already)
  expect(host.querySelector("[data-testid=incoming-loading]")).toBeTruthy();
  expect(host.querySelector('a[href^="/Office/"]')).toBeNull();
  await settle();
  flush();
  expect(asked).toEqual([["/Witness/w1/incoming", { limit: 25 }]]);
  expect(host.querySelector("[data-testid=incoming-loading]")).toBeNull();
  expect(host.querySelectorAll('a[href^="/Office/"]').length).toBe(25);
  expect(host.querySelector('a[href="/Note/n1"]')).toBeTruthy();
  // (and the rest is read as it is for an item read with its first few)
  const more = host.querySelector<HTMLButtonElement>("[data-testid=incoming-more]")!;
  expect(more.textContent).toBe("and 225 more");
  more.click();
  await settle();
  flush();
  expect(asked[1]).toEqual(["/Witness/w1/incoming/heldReverse", { page: 1, page_size: 100 }]);
  expect(host.querySelectorAll('a[href^="/Office/"]').length).toBe(100);
});

test("many that refer to an entity: only the rows on show are rendered", () => {
  // (thirty fields of ten each: more than `INCOMING_VIRTUAL_FROM`)
  const incoming = Array.from({ length: 30 }, (_, n) => ({
    name: `field_${n}_reverse`,
    key: `field${n}Reverse`,
    sources: [],
  }));
  const hub = {
    id: "h1",
    type: "Hub",
    label: "A hub",
    ...Object.fromEntries(
      incoming.map((field, n) => [
        field.key,
        Array.from({ length: 10 }, (_, i) => ({ id: `d${n}-${i}`, type: "Note", label: `Note ${n}-${i}` })),
      ]),
    ),
  };
  // (a row is as tall as it is estimated to be: the browser's measure is not happy-dom's)
  // (a row is as tall as it is estimated to be: happy-dom lays nothing out, and the virtualizer measures `offsetHeight`)
  Object.defineProperty(HTMLElement.prototype, "offsetHeight", { get: () => 80, configurable: true });
  // (happy-dom's resize observer reports no sizes: the rows keep the size they were measured at)
  // (on the window itself: the virtualizer takes it from there, and `vi.stubGlobal` does not reach it)
  const resizeObserver = window.ResizeObserver;
  Object.defineProperty(window, "ResizeObserver", {
    value: class { observe() {} unobserve() {} disconnect() {} },
    configurable: true,
    writable: true,
  });
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
        <ModelsProvider definitions={{ ...definitions, models: { ...definitions.models, Hub: model("Hub", "Entity", [], incoming) } }}>
          <ItemContents item={hub} />
        </ModelsProvider>
      </ComponentsProvider>
    ),
    container,
  );
  flush();
  const list = container.querySelector("[data-testid=incoming-by-field] [data-virtual]")!;
  expect(list).toBeTruthy();
  // (as many rows as fill a window, and a few beyond; the first is the first field)
  const rows = list.querySelectorAll("[data-index]").length;
  expect(rows).toBeGreaterThan(5);
  expect(rows).toBeLessThan(30);
  expect(list.querySelector("[data-index='0'] dt")!.textContent).toBe("field 0 reverse");
  expect(container.querySelectorAll('a[href^="/Note/"]').length).toBe(rows * 10);
  delete (HTMLElement.prototype as { offsetHeight?: number }).offsetHeight;
  Object.defineProperty(window, "ResizeObserver", { value: resizeObserver, configurable: true, writable: true });
});

// (a claim of a claim of a claim ...: a document nested `depth` deep, each with a label saying which it is)
const claims = (depth: number): Record<string, unknown> => {
  let inner: Record<string, unknown> = { id: `c${depth}`, type: "Claim", label: `claim ${depth}`, target: [] };
  for (let n = depth - 1; n >= 0; n--) {
    inner = { id: `c${n}`, type: "Claim", label: `claim ${n}`, target: [inner] };
  }
  return { id: "f1", type: "Factoid", statements: [inner] };
};

test("a document nested five deep starts folded, and what it holds is not made until it is unfolded", () => {
  const host = show(claims(12));
  const shown = () => [...host.querySelectorAll("span.truncate")].map((s) => s.textContent);
  // (the sixth claim is five blocks deep: its head is there, folded; the rest are not made)
  expect(shown()).toEqual(["claim 0", "claim 1", "claim 2", "claim 3", "claim 4", "claim 5"]);
  const toggles = () => [...host.querySelectorAll<HTMLButtonElement>("button[aria-label='Fold or unfold Claim']")];
  expect(toggles().length).toBe(1);
  expect(toggles()[0]!.getAttribute("aria-expanded")).toBe("false");
  toggles()[0]!.click();
  flush();
  // (unfolded: the next five, and the one after them starts folded again)
  expect(shown()).toEqual([...Array(12).keys()].map((n) => `claim ${n}`).slice(0, 11));
  expect(toggles().length).toBe(2);
  expect(toggles()[0]!.getAttribute("aria-expanded")).toBe("true");
  expect(toggles()[1]!.getAttribute("aria-expanded")).toBe("false");
  toggles()[0]!.click();
  flush();
  expect(shown().length).toBe(6);
});

test("the head of a document inside the item is a link to it, and its fold button is beside the link", () => {
  let inner: Record<string, unknown> = { id: "f7", type: "Factoid", label: "deepest", statements: [] };
  for (let n = 6; n >= 2; n--) inner = { id: `f${n}`, type: "Factoid", label: `factoid ${n}`, statements: [inner] };
  const host = show({ id: "f1", type: "Factoid", statements: [inner] });
  expect(host.querySelector<HTMLAnchorElement>('a:has([data-type-info="Factoid"])')!.getAttribute("href")).toBe("/Factoid/f2");
  const toggle = host.querySelector<HTMLButtonElement>("button[aria-label='Fold or unfold Factoid']")!;
  expect(toggle.closest("a")).toBeNull();
});

test("the rows of the fields measure themselves by what they are in: the grid stacks the name above the field in a narrow place", () => {
  const host = show(claims(1));
  // (the contents are a container for the rows, and so is what each block's fields are in)
  expect(host.firstElementChild!.className).toContain("@container");
  const nested = host.querySelector("dl dd div.border-l-2")!;
  expect(nested.className).toContain("@container");
  expect(host.querySelector("dl")!.className).toContain("@max-md:grid-cols-1");
});

test("the URIs of an entity are at the top of its page, each a link that says it opens in a new tab", () => {
  const host = show({ id: "p1", type: "Person", label: "Ada", urls: ["http://example.org/a", "http://example.org/b"] });
  expect(host.querySelector("dt")?.textContent).toBe("URIs");
  const links = [...host.querySelectorAll<HTMLAnchorElement>('dd a[target="_blank"]')];
  expect(links.map((link) => link.getAttribute("href"))).toEqual(["http://example.org/a", "http://example.org/b"]);
  expect(links[0]!.rel).toContain("noopener");
  expect(links[0]!.querySelector("svg")).not.toBeNull();
  expect(links[0]!.textContent).toContain("opens in a new tab");
});

test("an entity with no URIs has no row for them", () => {
  const host = show({ id: "p1", type: "Person", label: "Ada", urls: [] });
  expect(host.querySelector("dt")).toBeNull();
});

test("a value of a URL field is a link only if the browser can go to it", () => {
  const url = { ...field("site", "site"), kind: "literal", type: { type: "str", format: "url" } } as FieldDefinition;
  const original = definitions.models.Person!.fields;
  definitions.models.Person!.fields = [url];
  try {
    const host = show({ id: "p1", type: "Person", label: "Ada", site: "https://example.org/" });
    expect(host.querySelector('a[target="_blank"]')?.getAttribute("href")).toBe("https://example.org/");
    dispose?.();
    host.remove();
    const other = show({ id: "p1", type: "Person", label: "Ada", site: "javascript:alert(1)" });
    expect(other.querySelector("dd a")).toBeNull();
  } finally {
    definitions.models.Person!.fields = original;
  }
});

test("what refers to other entities included with the item is in the same rows, each marked with whom it is said of", async () => {
  localStorage.clear();
  const office = (n: number) => ({ id: `o${n}`, type: "Office", label: `Office ${n}` });
  // (w2 has 3 offices, of which 2 are read; the first is the item's too. w4 cannot be read)
  const read: Record<string, unknown> = {
    "/Witness/w2/incoming": { fields: { heldReverse: [office(1), office(2)] }, counts: { heldReverse: 3 } },
    "/Witness/w3/incoming": { fields: { heldReverse: [office(2)] }, counts: { heldReverse: 1 } },
    "/Witness/w2/incoming/heldReverse": { field: "heldReverse", count: 3, page: 1, pageSize: 100, results: [office(1), office(2), office(3)] },
  };
  const client = {
    get: async (path: string) => {
      if (!(path in read)) throw new Error("down");
      return read[path];
    },
  } as unknown as ApiClient;
  const item = { id: "w1", type: "Witness", label: "A witness", heldReverse: [office(1)], incomingCounts: { heldReverse: 1 } };
  const host = showWithApi(item, client, [offices]);
  const entity = (id: string) => ({ type: "Witness", id, label: `Witness ${id}` });
  const later = async () => {
    await settle();
    flush();
    await settle();
    flush();
  };
  const links = () => [...host.querySelectorAll('a[href^="/Office/"]')].map((a) => a.getAttribute("href"));
  const marked = () =>
    [...host.querySelectorAll("[data-testid=incoming-of-other]")].map((one) => [
      one.querySelector('a[href^="/Office/"]')?.getAttribute("href"),
      ...[...one.querySelectorAll("[data-testid=said-of] a")].map((a) => a.getAttribute("href")),
    ]);
  // (for another item: nothing)
  const elsewhere = incoming.include("w9", [entity("w2")]);
  await later();
  expect(links()).toEqual(["/Office/o1"]);
  elsewhere();

  const done = incoming.include("w1", [entity("w2"), entity("w3"), entity("w4")]);
  await later();
  expect(host.querySelectorAll("[data-testid=incoming-by-field] dt")).toHaveLength(1);
  // (the item's own first, unmarked though w2 has it too; one said of two is there once, with both)
  expect(links()).toEqual(["/Office/o1", "/Office/o2"]);
  expect(marked()).toEqual([["/Office/o2", "/Witness/w2", "/Witness/w3"]]);
  expect(host.querySelector("[role=alert]")?.textContent).toContain("Witness w4");
  // (more of the others is read with the row)
  const more = host.querySelector<HTMLButtonElement>("[data-testid=incoming-more]")!;
  expect(more.textContent).toBe("and 1 more");
  more.click();
  await later();
  expect(marked()).toEqual([
    ["/Office/o2", "/Witness/w2", "/Witness/w3"],
    ["/Office/o3", "/Witness/w2"],
  ]);
  // (a module's view has them as well)
  incoming.choose("offices:Held");
  await vi.waitFor(() => expect(host.querySelector("[data-testid=held]")?.textContent).toBe("Witness/w1: Office 1, Office 2, Office 3"));
  incoming.choose(undefined);
  await later();
  done();
  await later();
  expect(links()).toEqual(["/Office/o1"]);
  expect(marked()).toEqual([]);
});

test("in what refers to an entity, a chip for the entity itself is marked, and not a link; others are links", () => {
  const host = show({
    id: "w1",
    type: "Witness",
    label: "Alice",
    aboutReverse: [
      {
        id: "a9",
        type: "Activity",
        label: "A meeting",
        places: [
          { id: "w1", type: "Witness", label: "Alice" },
          { id: "w2", type: "Witness", label: "Bob" },
        ],
      },
    ],
  });
  expect([...host.querySelectorAll("[aria-current=page]")].map((each) => each.textContent)).toEqual(["Alice"]);
  expect(host.querySelector('a[href="/Witness/w1"]')).toBeNull();
  expect(host.querySelector('a[href="/Witness/w2"]')).not.toBeNull();
});

test("in an item's own fields a chip is a link, whatever it is for", () => {
  const host = show({ ...activity, id: "p1" });
  expect(host.querySelector('a[href="/Place/p1"]')).not.toBeNull();
  expect(host.querySelector("[aria-current=page]")).toBeNull();
});

test("a relation shown without its head is not folded as well: there is no marker, and its fields are rows", () => {
  const atPage = (id: string) => ({ id, type: "AtPage", page: "12", target: [smith] });
  const host = show({ id: "g1", type: "Gloss", label: "A gloss", source: atPage("s1"), cites: [] });
  expect(host.querySelector("button[aria-label='Show the whole AtPage']")).toBeNull();
  expect(host.querySelector('a[href="/Person/p1"]')).toBeTruthy();
  expect(host.textContent).toContain("12");
  // (where it has its head, in a list, it folds as it says)
  const listed = show({ id: "g2", type: "Gloss", label: "A gloss", source: atPage("s2"), cites: [atPage("s3")] });
  expect(listed.querySelectorAll("button[aria-label='Show the whole AtPage']").length).toBe(1);
});

// (a relation with an edge model to a document and to a reified relation: the edge's rows under the part)
const withEdges: ModelDefinitions = {
  ...definitions,
  models: {
    ...definitions.models,
    Likelihood: model("Likelihood", "EdgeModel", [field("probability", "probability")]),
    Report: model("Report", "Document", [
      {
        ...field("grounds", "grounds", "relation"),
        many: true,
        options: [
          { kind: "document", type: "Activity", edgeModel: "Likelihood", params: {} },
          { kind: "reifiedRelation", type: "Involves", edgeModel: "Likelihood", params: {} },
          { kind: "entity", type: "Person", edgeModel: "Likelihood", params: {} },
        ],
      } as unknown as FieldDefinition,
    ]),
  },
};

function showWithEdges(item: Record<string, unknown>) {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ConsoleMountProvider>
        <ComponentsProvider components={{ ReferenceChip } as ComponentMap}>
          <ModelsProvider definitions={withEdges}>
            <ModulesProvider modules={[]}>
              <ItemContents item={item} />
            </ModulesProvider>
          </ModelsProvider>
        </ComponentsProvider>
      </ConsoleMountProvider>
    ),
    container,
  );
  return container;
}

test("the properties of the edge to a document or a reified relation are its edge model's rows under the part; an entity's stay on its chip", () => {
  const host = showWithEdges({
    id: "r1",
    type: "Report",
    grounds: [
      { id: "a1", type: "Activity", label: "A crowning", note: "at Aachen", edgeProperties: { probability: 0.7 } },
      { id: "i1", type: "Involves", target: [jones], edgeProperties: { probability: 0.4 } },
      { ...smith, edgeProperties: { probability: 0.9 } },
      // (an edge with nothing said on it: no rows)
      { id: "a2", type: "Activity", label: "A burial", note: "at Rome", edgeProperties: { probability: null } },
    ],
  });
  const edged = [...host.querySelectorAll<HTMLElement>("[data-edge-of]")];
  expect(edged.map((each) => each.dataset.edgeOf)).toEqual(["Activity", "Involves"]);
  // (the part first, then the edge's row, named by its field, under it)
  const [crowning, involves] = edged;
  const rows = (each: HTMLElement) =>
    [...each.querySelectorAll(":scope > div:last-child dt")].map((dt) => [dt.textContent, dt.nextElementSibling?.textContent]);
  expect(rows(crowning!)).toEqual([["probability", "0.7"]]);
  expect(crowning!.firstElementChild!.textContent).toContain("A crowning");
  expect(rows(involves!)).toEqual([["probability", "0.4"]]);
  // (the entity's, on its chip as before, not as a row)
  const chip = host.querySelector('a[href="/Person/p1"]')!.parentElement!;
  expect(chip.textContent).toContain("probability 0.9");
  expect(host.textContent).toContain("A burial");
});
