// A seal said as a person would: the formatter `demo_app:seal` of `Seal`'s label (`Formatter("demo_app:seal")` in
// models.py). It must give what the Python function of the same name, `seal_label`, gives: the server writes the label
// with that one, and a form shows this one while the seal is being edited. Both are in English, as stored labels are.

export function sealLabel(value: Record<string, unknown>): string | undefined {
  const material = value.material;
  if (!material) return undefined;
  let text = `${String(material)} seal`;
  if (value.legend) text += `, ${String(value.legend)}`;
  if (value.intact === false) text += " (broken)";
  return text;
}
