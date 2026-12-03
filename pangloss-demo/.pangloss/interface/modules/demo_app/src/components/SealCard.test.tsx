// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { afterEach, expect, test } from "vitest";
import SealCard from "./SealCard";

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
});

function show(item: Record<string, unknown>) {
  const host = document.createElement("div");
  document.body.append(host);
  dispose = render(() => <SealCard type="Seal" label="wax seal" item={item} context="embedded" />, host);
  return host;
}

test("a seal is one line: its material, legend, size, and that it is broken", () => {
  const host = show({ type: "Seal", material: "wax", legend: "+KAROLUS", diameterMm: 32, intact: false });
  expect(host.textContent).toBe("Wax seal+KAROLUS32 mm acrossBroken");
});

test("a whole seal says nothing of being whole, nor of what is not known of it", () => {
  const host = show({ type: "Seal", material: "lead", intact: true });
  expect(host.textContent).toBe("Lead seal");
});
