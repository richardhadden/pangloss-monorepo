import { expect, test } from "vitest";
import { sealLabel } from "./seal";

// (the same as `seal_label` in models.py gives: the server labels a seal with that one)
test("a seal is said by its material, its legend and whether it is broken, as the Python formatter says it", () => {
  expect(sealLabel({ type: "Seal", material: "wax", legend: "+KAROLUS", intact: false })).toBe(
    "wax seal, +KAROLUS (broken)",
  );
  expect(sealLabel({ type: "Seal", material: "lead", intact: true, diameterMm: 40 })).toBe("lead seal");
  expect(sealLabel({ type: "Seal", material: "gold", legend: "" })).toBe("gold seal");
  // (whole unless it says it is not)
  expect(sealLabel({ type: "Seal", material: "wax", legend: "+HLUDOWICUS" })).toBe("wax seal, +HLUDOWICUS");
});

test("a seal with no material yet has no label", () => {
  expect(sealLabel({ type: "Seal" })).toBeUndefined();
  expect(sealLabel({ type: "Seal", material: "", legend: "+KAROLUS" })).toBeUndefined();
});
