import { createSignal, lazy, Loading, Show } from "solid-js";
import { useTranslations } from "../../context";
import { ConsoleButton } from "../../primitives";

// (only someone who presses Delete needs the dialog)
const DeleteDialog = lazy(() => import("./DeleteDialog"));

/**
 * The dialog that asks before deleting an item (`/deletable` first, then "are you sure", or why it cannot be), for an
 * interface module that deletes something from a row of its own and not from the console (a judgement on
 * comparison's page): lazy, as it is here, so that a page that does not open it does not load it. Draw it inside a
 * `Loading`
 */
export const DeleteItemDialog = DeleteDialog;

/**
 * Delete, for the right of the console (of an item's page, and of its edit form): a bin that opens the
 * `DeleteDialog`, which asks first, or says why the item cannot be deleted
 */
export function DeleteButton(props: {
  type: string;
  id: string;
  label: string | undefined;
  /** The `meta.version` the page has of the item: the delete is refused if it has been saved since (`DeleteDialog`) */
  version?: number;
  onDeleted: () => void;
}) {
  const { t } = useTranslations();
  const [asking, setAsking] = createSignal(false);
  return (
    <>
      <ConsoleButton label={t("delete", "Delete")} onClick={() => setAsking(true)} tone="danger">
        <svg
          viewBox="0 0 24 24"
          class="size-5 select-none fill-none stroke-current stroke-[1.5]"
          stroke-linecap="square"
          aria-hidden="true"
        >
          <path d="M4 7h16M10 11v6M14 11v6M5.5 7l1 12.5h11l1-12.5M9 7V4.5h6V7" />
        </svg>
      </ConsoleButton>
      <Show when={asking()}>
       <Loading fallback={null}>
        <DeleteDialog
          type={props.type}
          id={props.id}
          label={props.label}
          version={props.version}
          onDeleted={() => {
            setAsking(false);
            props.onDeleted();
          }}
          onClose={() => setAsking(false)}
        />
       </Loading>
      </Show>
    </>
  );
}
