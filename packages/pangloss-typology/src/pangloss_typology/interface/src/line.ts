import type { ApiClient } from "@pangloss/interface-core";
import { getTree } from "./api";
import type { TreeNode } from "./api";

/** The ids of the types above and below the type `id` in the tree (not the type itself); none if it is not there */
export function lineOf(tree: TreeNode[], id: string): string[] {
  const below = (node: TreeNode): string[] => node.children.flatMap((child) => [child.id, ...below(child)]);
  const find = (nodes: TreeNode[], above: string[]): string[] | undefined => {
    for (const node of nodes) {
      if (node.id === id) return [...above, ...below(node)];
      const found = find(node.children, [...above, node.id]);
      if (found) return found;
    }
    return undefined;
  };
  return find(tree, []) ?? [];
}

/**
 * What the form of a type does not offer as its type: the types above and below it. A type that is a kind of clerk
 * is not also of the type clerk, nor a clerk of the type of one of its kinds (the typology refuses the save, too).
 */
export async function typesInLine(api: ApiClient, type: string, id: string): Promise<string[]> {
  return lineOf(await getTree(api, type), id);
}
