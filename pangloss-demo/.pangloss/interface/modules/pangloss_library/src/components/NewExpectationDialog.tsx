/**
 * The form of a new expectation, in a chunk of its own (`ExpectationsSection` loads it lazily, when "+" is pressed):
 * the dialog is core's form, which a page read by someone logged out never fetches (`e2e/test_code_splitting.py`).
 */
import { NewEntityDialog } from "@pangloss/interface-core";

export default NewEntityDialog;
