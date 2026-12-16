// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { DEV } from "solid-js";
import { expect, test, vi } from "vitest";
import type { ModelDefinitions, ModuleManifest } from "../types";
import { ModelsProvider } from "./models";
import { ModulesProvider, useModules } from "./modules";

// `slot(name)`: in the development build, a place read that neither core nor any module declares (`places`) is said

const loader = () => Promise.resolve({ default: () => null });

function read(modules: ModuleManifest[], places: string[]) {
  const definitions = { models: {}, enums: {} } as unknown as ModelDefinitions;
  const counts: number[] = [];
  function Probe() {
    const { slot } = useModules();
    for (const place of places) counts.push(slot(place).length);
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
  return counts;
}

const admin: ModuleManifest = { name: "admin", components: {}, places: ["admin"], slots: { admin: { Jobs: loader } } };
const users: ModuleManifest = { name: "users", components: {}, slots: { admin: { Users: loader }, nav: { Me: loader } } };

test("a place read that core or a module declares is not said; one no module declares is, once", () => {
  // (the tests run Solid's development build)
  expect(DEV).toBeDefined();
  const said = vi.spyOn(console, "warn").mockImplementation(() => {});
  expect(read([admin, users], ["admin", "nav"])).toEqual([2, 1]);
  expect(said).not.toHaveBeenCalled();
  // (the parts of a place no module declares are still given: the warning is all)
  expect(read([users], ["admin", "admin"])).toEqual([1, 1]);
  expect(said.mock.calls).toEqual([["The place 'admin' is read, but no interface module declares it in its manifest's places"]]);
  said.mockRestore();
});
