/**
 * Questions of the definitions of the models, that need no components: what can be
 * shown or related to.
 */
import { firstParam, getModel, itemHref, itemName, itemTitle, pluralNameOf, readableTime, shortenLabel, urlsField } from "./lookup";

export { firstParam, getModel, itemHref, itemName, itemTitle, pluralNameOf, readableTime, shortenLabel, urlsField };
export * from "./typeInfo";
export * from "./listOrder";
import type {
  FieldDefinition,
  ModelDefinition,
  ModelDefinitions,
  RelationField,
} from "../types";

/** The models that have a page of their own: Documents and Entities that can be made */
export function headModels(definitions: ModelDefinitions): ModelDefinition[] {
  return Object.values(definitions.models)
    .filter((model) => (model.kind === "Document" || model.kind === "Entity") && !model.abstract)
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** Whether a new one can be made on its own page (`/TYPE/new`): not an abstract class, nor a document
 * that is only ever part of another (`create_directly=False`) */
export function canCreate(model: ModelDefinition): boolean {
  return !model.abstract && model.createDirectly && model.writtenByPeople !== false;
}

/**
 * Whether people change and delete items of the type: not those of a class that something else writes
 * (`writtenByPeople: false`, a derived document). A type that is not a model is not decided here
 */
export function canEdit(definitions: ModelDefinitions, type: string): boolean {
  return getModel(definitions, type)?.writtenByPeople !== false;
}

/**
 * Whether an item of the type, once made, may be changed: one people write (`canEdit`) of a class not said to be
 * never updated (`updatable: false`, `hooks.not_updated`: a judgement of `pangloss_compare`, which a new one
 * replaces). Such an item can still be deleted
 */
export function canUpdate(definitions: ModelDefinitions, type: string): boolean {
  return canEdit(definitions, type) && getModel(definitions, type)?.updatable !== false;
}

/**
 * Whether a structured search for the type can find anything: what it finds is documents of their own, so a
 * document class that is only ever part of another (`create_directly=False` for it and every class below it) is
 * not searched (the API refuses it, and says what holds it); an entity always is
 */
export function canBeSearched(definitions: ModelDefinitions, type: string): boolean {
  const model = getModel(definitions, type);
  if (!model) return false;
  if (model.kind !== "Document") return true;
  return [model.name, ...model.concreteTypes].some((name) => {
    const concrete = getModel(definitions, name);
    // (a document of its own, whoever writes it: a derived document is searched as any other)
    return concrete !== undefined && !concrete.abstract && concrete.createDirectly;
  });
}

export function isRelation(field: FieldDefinition): field is RelationField {
  return field.kind === "relation";
}

/** The names of the models that a relation can be to (those that have a page of their own) */
export function relatedModelNames(field: RelationField): string[] {
  return [
    ...new Set(
      field.options.flatMap((option) =>
        option.kind === "document" || option.kind === "entity" ? [option.type] : [],
      ),
    ),
  ].sort();
}
export * from "./modules";
export * from "./moduleShape";
export * from "./nav";
export * from "./hierarchy";
export * from "./typeChoices";
export * from "./formValue";
export * from "./binding";
export * from "./companions";
export * from "./share";
export * from "./sharing";
export * from "./relationLayout";
export * from "./clipboard";
export * from "./cite";
export * from "./stash";
export * from "./retype";
export * from "./validation";
export * from "./collapse";
export * from "./labelTemplate";
export * from "./headless";
export * from "./negation";
export * from "./spaces";
export * from "./searchForm";
export * from "./whereToForm";

export * from "./globalSearch";
export * from "./pageFiles";
// (rows lined up: by their own names, which are general ones)
export { align, changedRows, mergeOrder, partKeys, isEmpty as isEmptyValue, sameValue as sameAlignedValue } from "./align";
export type { AlignedRow, AlignOptions, Cell as AlignedCellOf, Mark as AlignMark, Step as AlignStep } from "./align";
export { alike as textsAlike, wordDiff } from "./wordDiff";
export type { Piece as WordPiece } from "./wordDiff";

export { anchorPath, findAnchored, mergeVersions } from "./merge";
export type { AnchoredStep, MergeConflict, Merged, SetAside } from "./merge";

export {
  addressInside,
  addressOf,
  applyChange,
  applyChanges,
  changeFor,
  changesBetween,
  checkChange,
  draftKeys,
  findNode,
  isDraftAddress,
  isDraftChange,
  isKeyed,
  newKey,
  withKeys,
  partIds,
} from "./draftChange";
export type { AppliedChanges, DraftAddress, DraftChange, DraftEdit, DraftRefusal, KeyStep } from "./draftChange";
