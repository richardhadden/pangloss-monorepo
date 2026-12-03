import { FieldRow, ModelFields, useTranslations } from "@pangloss/interface-core";
import type { EditCardProps } from "@pangloss/interface-core";
import { sealLabel } from "../seal";

// The edit card of a seal (`InterfaceMeta(edit_card="demo_app:SealEditor")` on `Seal`): the seal's fields, edited as
// the form edits any, under a row that says the label the seal will be given (`sealLabel`, the formatter the server
// uses too) as they are filled in.
export default function SealEditor(props: EditCardProps) {
  const { t } = useTranslations();
  return (
    <ModelFields
      model={props.model}
      path={() => props.path}
      env={{}}
      before={
        <FieldRow name={t("demo_seal_label", "Label")}>
          <span class="pt-1 text-sm text-slate-700" data-testid="seal-label">
            {sealLabel(props.value) ?? t("demo_seal_label_none", "(once its material is chosen)")}
          </span>
        </FieldRow>
      }
    />
  );
}
