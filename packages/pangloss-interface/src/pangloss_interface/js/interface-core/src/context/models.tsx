import { createContext, useContext } from "solid-js";
import type { ParentProps } from "solid-js";
import { getModel, itemName } from "../schema";
import { useTranslations } from "./translations";
import type { ModelDefinition, ModelDefinitions } from "../types";

const ModelsContext = createContext<ModelDefinitions>();

/** Makes the definitions of the models (generated from the project's) available below */
export function ModelsProvider(props: ParentProps<{ definitions: ModelDefinitions }>) {
  return <ModelsContext value={props.definitions}>{props.children}</ModelsContext>;
}

export function useModels(): ModelDefinitions {
  const definitions = useContext(ModelsContext);
  if (!definitions) {
    throw new Error("useModels(): there is no <ModelsProvider> above");
  }
  return definitions;
}

/** The definition of a model, or undefined if there is no such model */
export function useModel(name: string): ModelDefinition | undefined {
  return getModel(useModels(), name);
}

/**
 * What to call an item wherever it is shown to a person: `itemName` with the page's models and words (its label, the
 * start of its first text, or its class's name; never its id). `const name = useItemName()`, then `name(item)`
 */
export function useItemName(): <Item extends { type: string; label?: unknown }>(item: Item, length?: number) => string {
  const definitions = useModels();
  const { modelName } = useTranslations();
  return (item, length) => itemName(definitions, (model) => modelName(model), item, length);
}
