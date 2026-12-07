// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { expect, test, vi } from "vitest";
import type { ModelDefinitions, ModuleManifest } from "../types";
import { ModelsProvider } from "./models";
import { ModulesProvider, useModules } from "./modules";
import type { LoadedListFilter } from "./modules";

// `listFilters`: the controls the modules add to the console of a list, each with the parameters it sets

const loader = () => Promise.resolve({ default: () => null });

function asked(modules: ModuleManifest[], disabled: string[] = []) {
  let found: LoadedListFilter[] = [];
  let again: LoadedListFilter[] = [];
  const definitions = { models: {}, enums: {}, disabled } as unknown as ModelDefinitions;
  function Probe() {
    const { listFilters } = useModules();
    found = listFilters();
    again = listFilters();
    return null;
  }
  render(
    () => (
      <ModelsProvider definitions={definitions}>
        <ModulesProvider modules={modules}>
          <Probe />
        </ModulesProvider>
      </ModelsProvider>
    ),
    document.createElement("div"),
  );
  return { found, again };
}

const review: ModuleManifest = {
  name: "review",
  components: {},
  listFilters: { Status: { params: ["review_status"], loggedIn: true, component: loader } },
};
const users: ModuleManifest = {
  name: "users",
  components: {},
  listFilters: { By: { params: ["by"], component: loader } },
};

test("the controls are the modules', in order, the same each time; without modules there are none", () => {
  expect(asked([]).found).toEqual([]);
  const { found, again } = asked([review, users]);
  expect(found.map((control) => [control.name, control.params, control.loggedIn])).toEqual([
    ["review:Status", ["review_status"], true],
    ["users:By", ["by"], false],
  ]);
  expect(again).toBe(found);
  expect(asked([review, users], ["review:Status"]).found.map((control) => control.name)).toEqual(["users:By"]);
});

test("a parameter that is the list page's own, or that an earlier control sets, is left out and said", () => {
  const said = vi.spyOn(console, "error").mockImplementation(() => {});
  const greedy: ModuleManifest = {
    name: "greedy",
    components: {},
    listFilters: { All: { params: ["by", "q", "order", "mine"], component: loader } },
  };
  const { found } = asked([users, greedy]);
  expect(found.map((control) => control.params)).toEqual([["by"], ["mine"]]);
  expect(said).toHaveBeenCalledTimes(3);
  said.mockRestore();
});
