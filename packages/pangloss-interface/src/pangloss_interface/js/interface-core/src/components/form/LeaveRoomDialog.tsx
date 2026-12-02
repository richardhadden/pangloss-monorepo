import { useComponent, useTranslations } from "../../context";
import { buttonClass } from "../../primitives";

const footerButtonClass = buttonClass("ordinary", "md");
const dangerButtonClass = buttonClass("danger", "md");
const leaveButtonClass = buttonClass("primary", "md");

/**
 * Asks the last person out of a form that several people may edit (the item's room) what to do with changes that
 * are not saved: Stay, leave them in the form (the room keeps them for `keepMs`, for whoever opens it next) or
 * discard them. It is not shown while someone else is in the form: the changes then stay with them
 */
export function LeaveRoomDialog(props: { keepMs: number; onLeave: () => void; onDiscard: () => void; onClose: () => void }) {
  const Modal = useComponent("Modal");
  const { t } = useTranslations();
  return (
    <Modal title={t("leave_title", "Leave without saving?")} onClose={props.onClose} size="fit">
      <div class="flex flex-col gap-4 p-4 text-sm" data-testid="leave-room">
        {/* (the text wraps at the width of the buttons, and does not set it) */}
        <p class="w-0 min-w-full">
          {t(
            "leave_room",
            "The changes in this form are not saved. Left here, they are kept for {minutes} minutes, and whoever opens the form in that time finds them. Or discard them.",
            { minutes: String(Math.max(1, Math.round(props.keepMs / 60_000))) },
          )}
        </p>
        <div class="flex flex-wrap justify-end gap-2">
          <button type="button" class={footerButtonClass} onClick={props.onClose} autofocus>
            {t("leave_stay", "Stay")}
          </button>
          <button type="button" class={dangerButtonClass} onClick={props.onDiscard}>
            {t("discard_changes", "Discard changes")}
          </button>
          <button type="button" class={leaveButtonClass} onClick={props.onLeave}>
            {t("leave_keep", "Leave them here")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
