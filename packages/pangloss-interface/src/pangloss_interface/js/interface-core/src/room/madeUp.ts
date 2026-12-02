// What the tests of the room share: models, and a made-up API
import { ApiError } from "../api/client";
import type { HeadState } from "../api/fetch";
import type { HeadView, ItemBody } from "../api/types";
import type { FormData } from "../schema/formValue";
import type { ModelDefinition, ModelDefinitions } from "../types";
import type { RoomApi } from "./room";

const model = (name: string, extra: Partial<ModelDefinition> = {}) =>
  ({ name, kind: "Document", parent: null, abstract: false, concreteTypes: [name], fields: [], incoming: [], ...extra }) as ModelDefinition;
const field = (key: string, kind: string, extra: object = {}) => ({ name: key, key, kind, readOnly: false, ...extra }) as never;
export const definitions = {
  models: {
    Factoid: model("Factoid", {
      fields: [field("text", "literal"), field("note", "literal"), field("zoteroKey", "literal", { readOnly: true }), field("statements", "relation")],
    }),
    Activity: model("Activity", { fields: [field("place", "literal"), field("people", "relation")] }),
  },
  enums: {},
} as unknown as ModelDefinitions;

export const activity = (id: string, place: string): FormData => ({ type: "Activity", id, place });

// A made-up API with one item: it keeps versions as the real one does (an update must be based on the version there
// is, 412 otherwise), says who updated it, and counts what it is asked
export function madeUpApi() {
  let view: HeadView = {
    type: "Factoid",
    id: "f1",
    label: "A factoid",
    text: "one",
    note: "",
    statements: [activity("a1", "York"), activity("a2", "Leeds")],
    meta: { version: 1, updatedBy: null } as HeadView["meta"],
  };
  let state: Partial<HeadState> = {};
  const asked = { editView: 0, headState: 0, update: 0 };
  const refusing = new Map<string, ApiError>();
  const write = (user: string, body: ItemBody) => {
    view = { ...structuredClone(body), id: "f1", type: "Factoid", meta: { ...view.meta, version: view.meta.version + 1, updatedBy: user } } as HeadView;
  };
  const as = (user: string): RoomApi => ({
    editView: async () => {
      asked.editView += 1;
      const refusal = refusing.get(user);
      if (refusal) throw refusal;
      return structuredClone(view);
    },
    headState: async () => {
      asked.headState += 1;
      const refusal = refusing.get(user);
      if (refusal) throw refusal;
      return { type: view.type, version: view.meta.version, updatedBy: view.meta.updatedBy, updatedWhen: null, deleted: false, mergedInto: null, ...state };
    },
    update: async (body, version) => {
      asked.update += 1;
      if (typeof body.text === "string" && body.text.includes("REFUSE")) throw new ApiError(422, "refused");
      if (version !== view.meta.version) throw new ApiError(412, "stale", { currentVersion: view.meta.version });
      write(user, body);
      return { id: "f1", type: "Factoid", label: String(body.label) } as never;
    },
  });
  return {
    as,
    asked,
    view: () => view,
    /** A write from outside the room: a worker, an API client */
    outside: (user: string, change: FormData) => write(user, { ...view, ...change }),
    become: (next: Partial<HeadState>) => (state = next),
    refuse: (user: string, error?: ApiError) => (error ? refusing.set(user, error) : refusing.delete(user)),
  };
}
