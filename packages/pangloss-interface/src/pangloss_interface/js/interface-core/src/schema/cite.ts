/**
 * "Cite": a citation of a document or of a part of one, made on its read page and put on the clipboard, to be pasted
 * into a `Cites[T]` field of a form (implementation_docs/entity-identity.md, "Cite from the cited document's page").
 * No components.
 */
import type { CiteTarget, ModelDefinitions, RelationOption } from "../types";
import { getModel } from "./lookup";
import { CITATION } from "./typeChoices";
import type { FormData } from "./formValue";

/** The classes `cites` allows (as a `Cites` field's option names them): each with the classes below it */
export function citedClasses(definitions: ModelDefinitions, cites: readonly string[]): Set<string> {
  const found = new Set<string>();
  for (const name of cites) {
    found.add(name);
    for (const concrete of getModel(definitions, name)?.concreteTypes ?? []) found.add(concrete);
  }
  return found;
}

/**
 * The classes some `Cites` field of the models may cite (a protecting citation, `PGCitation`; not a derived
 * document's sources): what a read page offers to cite. Empty where no field cites anything
 */
export function citeTargets(definitions: ModelDefinitions): Set<string> {
  const cites: string[] = [];
  const visit = (options: readonly RelationOption[]) => {
    for (const option of options) {
      if (option.kind === "document" && option.type === CITATION) cites.push(...(option.cites ?? []));
      if ("params" in option) for (const param of Object.values(option.params ?? {})) visit(param.options ?? []);
    }
  };
  for (const model of Object.values(definitions.models)) {
    for (const field of model.fields) if (field.kind === "relation") visit(field.options ?? []);
  }
  return citedClasses(definitions, cites);
}

/** A citation of `target`, as the citation picker of a form makes one: what the clipboard keeps, and pastes */
export function citationOf(target: CiteTarget): FormData {
  return {
    type: CITATION,
    targetId: target.part.id,
    targetType: target.part.type,
    targetLabel: target.part.label,
    targetHeadId: target.head.id,
    targetHeadType: target.head.type,
    targetHeadLabel: target.head.label,
    targetSpaces: target.part.spaces,
    targetState: "there",
    changedSinceCited: false,
  };
}

/** Where a citation would be put, for what the save would refuse */
export interface CitationPlace {
  /** What the part that would hold it cites already, in any of its fields (`citedIn`) */
  cited?: ReadonlySet<string>;
  /** The document of the form (none for one not yet made): what is in it is not cited from it */
  headId?: string;
}

/**
 * Whether the citation `value` may be put in a relation whose option for citations is `option`: it names what it
 * cites, of a class the option's `cites` allows (or one below it), as the server checks; and, given `place`, not what
 * the part cites already, nor anything of the form's own document (both refused by the save)
 */
export function citationFits(
  definitions: ModelDefinitions,
  value: FormData,
  option: RelationOption,
  place: CitationPlace = {},
): boolean {
  if (option.kind !== "document" || option.type !== value.type) return false;
  const target = value.targetType;
  if (typeof target !== "string" || typeof value.targetId !== "string" || typeof value.targetHeadId !== "string")
    return false;
  if (place.cited?.has(value.targetId)) return false;
  if (place.headId !== undefined && (value.targetHeadId === place.headId || value.targetId === place.headId)) return false;
  return citedClasses(definitions, option.cites ?? []).has(target);
}
