/**
 * Companion documents in the interface (implementation_docs/companion-documents.md): which are offered where an entity is
 * made, what each starts with (its parts, the new entity in each, what is copied from the document behind), and what
 * of it is sent: the parts that were changed, without the entity, which the server puts in them.
 */
import type { CompanionDefinition, CompanionOffer, ModelDefinitions, RelationField } from "../types";
import { copyOf } from "./binding";
import { blankItem, getAt, removeAt, setAt } from "./formValue";
import type { FormData, Path } from "./formValue";
import { getModel } from "./lookup";
import { reachedEntities, wrapEntity } from "./relationLayout";
import type { Wrapper } from "./relationLayout";
import { ancestry, inSpaces, optionFor, resolveOptions } from "./typeChoices";

/** The id the new entity has in a companion's form, until the server gives it one */
export const NEW_ENTITY_ID = "(new)";

/** The entity being made, as a companion's parts show it (`id`: one that exists already, for which a companion is made) */
export interface NewEntity {
  type: string;
  label: string;
  id?: string;
}

/**
 * Where an entity is being made: in the form of a document (its head, as it is now; the type of the item whose
 * relation it is made from, and the relation's key). None, `null`, where it is made on its own
 */
export interface CreationContext {
  head: { type: string; value: FormData };
  holder: string;
  field: string;
}

const isObject = (value: unknown): value is FormData =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** A type's own name, those of the types above it, and its traits: what the names of an offer are matched against */
function namesOf(definitions: ModelDefinitions, type: string): Set<string> {
  return new Set([...ancestry(definitions, type), ...(getModel(definitions, type)?.traits ?? [])]);
}

const among = (names: Set<string>, wanted: string[]) => wanted.length === 0 || wanted.some((name) => names.has(name));

function fits(definitions: ModelDefinitions, offer: CompanionOffer, context: CreationContext | null): boolean {
  if (offer.kind === "standalone") return context === null;
  if (context === null) return false;
  if (!among(namesOf(definitions, context.head.type), offer.heads)) return false;
  const holder = namesOf(definitions, context.holder);
  if (!among(holder, offer.holders)) return false;
  if (offer.fields.length === 0) return true;
  // (the relation it is made from, or one it stands for: `carriedOutBy` of an activity is `involves` of a statement)
  const field = [...ancestry(definitions, context.holder)]
    .reverse()
    .flatMap((name) => getModel(definitions, name)?.fields ?? [])
    .find((f) => f.key === context.field);
  if (!field) return false;
  const names = new Set([field.name, ...(field.kind === "relation" ? ((field as RelationField).subclasses ?? []) : [])]);
  return offer.fields.some((wanted) => holder.has(wanted.model) && names.has(wanted.name));
}

/** The companions of an entity of `type` offered where it is being made (`context`; `null`: on its own) */
export function offeredCompanions(
  definitions: ModelDefinitions,
  type: string,
  context: CreationContext | null,
): CompanionDefinition[] {
  return (getModel(definitions, type)?.companions ?? []).filter(
    (companion) => companion.offered.length === 0 || companion.offered.some((offer) => fits(definitions, offer, context)),
  );
}

function reference(entity: NewEntity): FormData {
  return { type: entity.type, id: entity.id ?? NEW_ENTITY_ID, label: entity.label };
}

function relationOf(definitions: ModelDefinitions, type: string, key: string): RelationField | undefined {
  const field = getModel(definitions, type)?.fields.find((f) => f.key === key);
  return field?.kind === "relation" ? (field as RelationField) : undefined;
}

/**
 * Where the new entity goes in an item that holds it (a part, or the companion that is its own part), from the item:
 * the relation (`key`); the wrappers it is put in on the way, outermost first (`through`, as the export names them:
 * an `InRole`, an `Identification` of a `OneOf`), found as the relation's search finds them (`reachedEntities`); the
 * path to the entity's reference; the path to the key that holds it (what is left out when the item is sent: the
 * server puts it there); and the relations on the way, which the form does not let be changed
 */
interface EntityPlace {
  key: string;
  wrappers: Wrapper[];
  entity: Path;
  holding: Path;
  fixed: Path[];
}

function placeIn(definitions: ModelDefinitions, holder: string, key: string, through: string[] = []): EntityPlace {
  const field = relationOf(definitions, holder, key);
  let wrappers: Wrapper[] = [];
  if (through.length > 0 && field) {
    const option = optionFor(resolveOptions(field.options, {}), through[0]!);
    const reach = option
      ? reachedEntities(definitions, option, {}).find(
          (found) => found.wrappers.map((wrapper) => wrapper.type).join(" ") === through.join(" "),
        )
      : undefined;
    wrappers = reach?.wrappers ?? [];
  }
  let path: Path = [key];
  const fixed: Path[] = [[key]];
  let holding: Path = [key];
  if (field?.many) path = [...path, 0];
  for (const wrapper of wrappers) {
    holding = [...path, wrapper.key];
    fixed.push(holding);
    path = wrapper.many ? [...holding, 0] : holding;
  }
  return { key, wrappers, entity: path, holding, fixed };
}

/** `item` with the new entity in its place: in the wrappers there are already (their own fields kept), or new ones */
function putEntity(definitions: ModelDefinitions, item: FormData, place: EntityPlace, entity: NewEntity): FormData {
  const value = reference(entity);
  const put = structuredClone(item);
  const outer = getAt(put, [place.key]);
  const there = place.wrappers.length > 0 && isObject(Array.isArray(outer) ? outer[0] : outer);
  if (there) {
    setAt(put, place.entity, value);
    return put;
  }
  const many = relationOf(definitions, String(item.type), place.key)?.many ?? false;
  const wrapped = place.wrappers.length > 0 ? wrapEntity(definitions, { type: entity.type, wrappers: place.wrappers }, value) : value;
  put[place.key] = many ? [wrapped] : wrapped;
  return put;
}

/** A part of a companion as it is in the document: the part itself, where it is, and how it is declared */
interface PartAt {
  item: FormData;
  /** Its path in the companion's document (`[]`: the document itself, its own part) */
  at: Path;
  /** The relation of a semantic space it is held in, which the form does not let be changed (none: not in one) */
  space?: Path;
  isCompanion: boolean;
  place?: EntityPlace;
}

/** The parts of a companion's document (the document itself, if it is its own part), each unwrapped from its space */
function partsOf(definitions: ModelDefinitions, companion: CompanionDefinition, document: FormData): PartAt[] {
  if (companion.field === null) {
    const place = companion.entityField
      ? placeIn(definitions, companion.document, companion.entityField.key, companion.entityThrough)
      : undefined;
    return [{ item: document, at: [], isCompanion: true, place }];
  }
  const field = companion.field.key;
  const parts = document[field];
  return (Array.isArray(parts) ? parts : []).flatMap((given, index): PartAt[] => {
    if (!isObject(given)) return [];
    let item = given;
    let at: Path = [field, index];
    let space: Path | undefined;
    const spaced = companion.parts.some((part) => part.space && part.space === given.type);
    if (spaced) {
      const contents = given.contents;
      const inner = Array.isArray(contents) ? contents[0] : contents;
      if (isObject(inner)) {
        space = [field, index, "contents"];
        at = Array.isArray(contents) ? [...space, 0] : space;
        item = inner;
      }
    }
    const declared = companion.parts.find(
      (part) => part.type === item.type && (part.space ?? null) === (space ? given.type : null),
    );
    const place = declared ? placeIn(definitions, declared.type, declared.entityField.key, declared.through) : undefined;
    return [{ item, at, space, isCompanion: false, place }];
  });
}

/**
 * A companion as its form starts: a blank document of its type with its parts added (each blank, in its semantic
 * space if it is held in one), the new entity in each part's place for it (in the wrappers the place has), and what it
 * copies from the head of the document behind (a relation as a value of its own, as a binding copies)
 */
export function startCompanion(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  entity: NewEntity,
  context: CreationContext | null,
): FormData {
  let document = blankItem(definitions, companion.document);
  for (const copy of companion.copies) {
    const value = context?.head.value[copy.field.key];
    if (value !== undefined && value !== null && value !== "") document[copy.to.key] = copyOf(definitions, value);
  }
  if (companion.field === null) {
    if (companion.entityField) {
      const place = placeIn(definitions, companion.document, companion.entityField.key, companion.entityThrough);
      document = putEntity(definitions, document, place, entity);
    }
    return document;
  }
  document[companion.field.key] = companion.parts.map((part) => {
    const place = placeIn(definitions, part.type, part.entityField.key, part.through);
    const item = putEntity(definitions, blankItem(definitions, part.type), place, entity);
    return part.space ? inSpaces(definitions, [part.space], item) : item;
  });
  return document;
}

/** The companion's document with the entity as it is now (its type, its label as typed), in each of its places */
export function withNewEntity(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  document: FormData,
  entity: NewEntity,
): FormData {
  const next = structuredClone(document);
  for (const part of partsOf(definitions, companion, document)) {
    if (part.place) setAt(next, [...part.at, ...part.place.entity], reference(entity));
  }
  return next;
}

const samePath = (a: Path, b: Path) => a.length === b.length && a.every((key, index) => key === b[index]);

/**
 * Whether `path` (in the companion's document, read by `get`) is given and not to be changed: the entity's place in a
 * part, a wrapper it is in, the relation of the semantic space a part is held in. Shown as given, not a search
 */
export function isEntitySlot(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  get: (path: Path) => unknown,
  path: Path,
): boolean {
  const document = get([]);
  if (!isObject(document)) return false;
  return partsOf(definitions, companion, document).some(
    (part) =>
      (part.space !== undefined && samePath(part.space, path)) ||
      (part.place?.fixed ?? []).some((fixed) => samePath([...part.at, ...fixed], path)),
  );
}

/** The places of the entity's reference in a companion's document as it is */
export function entitySlotPaths(definitions: ModelDefinitions, companion: CompanionDefinition, document: FormData): Path[] {
  return partsOf(definitions, companion, document).flatMap((part) =>
    part.place ? [[...part.at, ...part.place.entity]] : [],
  );
}

/** `item` without the new entity (the key that holds it, in the innermost wrapper if there is one) */
function withoutEntity(item: FormData, place: EntityPlace | undefined): FormData {
  const left = structuredClone(item);
  if (place) removeAt(left, place.holding);
  return left;
}

/** What an item is, to say whether it was changed: without what the companion gave it, its label and its ids */
function changeable(companion: CompanionDefinition, part: PartAt): string {
  const left = new Set(["label", "labelAuto", "id", "meta"]);
  if (part.isCompanion) for (const copy of companion.copies) left.add(copy.to.key);
  const item = withoutEntity(part.item, part.place);
  const plain = (value: unknown): unknown =>
    Array.isArray(value)
      ? value.map(plain)
      : isObject(value)
        ? Object.fromEntries(
            Object.keys(value)
              .sort()
              .map((key) => [key, plain(value[key])]),
          )
        : value;
  return JSON.stringify(
    plain(Object.fromEntries(Object.entries(item).filter(([key, value]) => !left.has(key) && value !== undefined))),
  );
}

/** Whether each part (the document, if it is its own part) has been changed since the companion `started` */
export function touchedParts(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  started: FormData,
  now: FormData,
): boolean[] {
  const before = partsOf(definitions, companion, started);
  return partsOf(definitions, companion, now).map(
    (part, index) => before[index] === undefined || changeable(companion, part) !== changeable(companion, before[index]!),
  );
}

/**
 * The companion as it is sent, or `null` if no part of it has been changed: the parts that have (in their semantic
 * spaces), each without the entity (the server puts it in, in the wrappers sent, with their own fields), and the rest
 * of the document as it is
 */
export function companionToSend(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  started: FormData,
  now: FormData,
  options: { keepEntity?: boolean } = {},
): FormData | null {
  const touched = touchedParts(definitions, companion, started, now);
  if (!touched.some(Boolean)) return null;
  const parts = partsOf(definitions, companion, now);
  const without = (part: PartAt) => (options.keepEntity ? part.item : withoutEntity(part.item, part.place));
  if (companion.field === null) return without(parts[0]!);
  const field = companion.field.key;
  return {
    ...now,
    [field]: parts
      .filter((_, index) => touched[index])
      .map((part) => {
        if (part.space === undefined) return without(part);
        const held = structuredClone(getAt(now, part.at.slice(0, 2))) as FormData;
        setAt(held, part.at.slice(2), without(part));
        return held;
      }),
  };
}

/** The places in the form of the parts that are sent, in the order they are sent (`companionToSend`) */
export function sentPartIndexes(
  definitions: ModelDefinitions,
  companion: CompanionDefinition,
  started: FormData,
  now: FormData,
): number[] {
  return touchedParts(definitions, companion, started, now).flatMap((touched, index) => (touched ? [index] : []));
}

/** Where a place in what was sent (`[field, 0, ...]`, the first part sent) is in the companion's form */
export function formPathOf(companion: CompanionDefinition, sent: number[], path: Path): Path {
  if (companion.field === null || path[0] !== companion.field.key || typeof path[1] !== "number") return path;
  return [path[0], sent[path[1]] ?? path[1], ...path.slice(2)];
}

/** What was sent of each companion: its declaration, and the places in its form of the parts sent */
export interface CompanionSent {
  companion: CompanionDefinition;
  parts: number[];
}

/**
 * A 422 of `POST /api/NAME/with-companions` (its `detail`), as one for each form: the entity's first, then each
 * companion sent, in order (`null`: nothing about it), each with the places in its own form, as a 422 of its own
 * route would have them (`["body", ...]`). A refusal that is not about a field is the entity's
 */
export function refusalsByForm(detail: string, sending: CompanionSent[]): (string | null)[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(detail);
  } catch {
    parsed = undefined;
  }
  if (!Array.isArray(parsed)) return [detail, ...sending.map(() => null)];
  const forms: unknown[][] = [[], ...sending.map(() => [])];
  for (const problem of parsed as { loc?: unknown[] }[]) {
    const loc = Array.isArray(problem.loc) ? problem.loc : [];
    if (loc[1] === "companions" && typeof loc[2] === "number" && loc[3] === "document" && sending[loc[2]]) {
      const sent = sending[loc[2]]!;
      const path = formPathOf(sent.companion, sent.parts, loc.slice(4) as Path);
      forms[loc[2] + 1]!.push({ ...problem, loc: ["body", ...path] });
    } else {
      forms[0]!.push({ ...problem, loc: ["body", ...loc.slice(loc[1] === "item" ? 2 : 1)] });
    }
  }
  return forms.map((problems) => (problems.length > 0 ? JSON.stringify(problems) : null));
}

/**
 * Where an entity made from the relation at `path` of a form's item (`root`) is made: the head is the item, the holder
 * the nearest object with a type that the relation is a field of. `null` if the item has no type
 */
export function creationContext(root: FormData, path: Path): CreationContext | null {
  if (typeof root.type !== "string") return null;
  let value: unknown = root;
  let holder = root.type;
  let field: string | undefined;
  for (const key of path) {
    if (typeof key === "string" && isObject(value) && typeof value.type === "string") {
      holder = value.type;
      field = key;
    }
    value = isObject(value) || Array.isArray(value) ? (value as Record<string | number, unknown>)[key] : undefined;
  }
  return field === undefined ? null : { head: { type: root.type, value: root }, holder, field };
}

// --- a companion for an entity that exists (on its page) --------------------------------------------------------------

/**
 * The companions that can be made for an entity of `type` that exists, from its page: those offered where an entity is
 * made on its own (`Standalone`, or offered everywhere), of a document that can be made on its own page. A companion
 * offered only in the form of a document (`Within`) is not: there is no document behind its page
 */
export function companionsForExisting(definitions: ModelDefinitions, type: string): CompanionDefinition[] {
  return offeredCompanions(definitions, type, null).filter((companion) => {
    // (as `canCreate` says, which is in the index of this layer, above this file)
    const model = getModel(definitions, companion.document);
    return !!model && !model.abstract && model.createDirectly && model.writtenByPeople !== false;
  });
}

/** The address of the new form of a companion for an entity that exists: `/Factoid/new?companion=...&for=Person&id=...` */
export function companionHref(companion: CompanionDefinition, entity: { type: string; id: string }): string {
  const query = new URLSearchParams({ companion: companion.name, for: entity.type, id: entity.id });
  return `/${encodeURIComponent(companion.document)}/new?${query.toString()}`;
}

/**
 * What the new form of a document of `document` starts with as the companion `name` of the entity `entity` (from the
 * address `companionHref` makes): its parts, the entity in each by its id (its label as given: the page asks the API
 * for it). `undefined` if the entity's class has no such companion of that document, or offers it nowhere but in a
 * document's form
 */
export function startCompanionFor(
  definitions: ModelDefinitions,
  document: string,
  name: string,
  entity: { type: string; id: string; label?: string },
): FormData | undefined {
  const companion = companionsForExisting(definitions, entity.type).find(
    (each) => each.name === name && each.document === document,
  );
  if (!companion) return undefined;
  return startCompanion(definitions, companion, { type: entity.type, id: entity.id, label: entity.label ?? "" }, null);
}
