// @vitest-environment happy-dom
import { NavExpandedProvider, SessionProvider } from "@pangloss/interface-core";
import type { User } from "@pangloss/interface-core";
import { Loading } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import { byTestId, cleanUp, fakeApi, settle, show } from "../testing";
import BrokenNavLink from "./BrokenNavLink";

afterEach(cleanUp);

const admin = { username: "root", admin: true } as unknown as User;
const editor = { username: "ann", admin: false } as unknown as User;

function draw(user: User | undefined, count: number) {
  const api = fakeApi(() => ({ count, page: 1, pageSize: 1, results: [] }));
  show(api.client, () => (
    <SessionProvider user={() => user}>
      <NavExpandedProvider>
        <Loading fallback={null}>
          <BrokenNavLink />
        </Loading>
      </NavExpandedProvider>
    </SessionProvider>
  ));
  return api.asked;
}

test("for an admin, while a description is out of date: a link to the page of them, with how many", async () => {
  const asked = draw(admin, 3);
  await vi.waitFor(() => expect(byTestId("nav-criteria-broken")).not.toBeNull());
  const link = byTestId("nav-criteria-broken")!.querySelector("a")!;
  expect(link.getAttribute("href")).toBe("/criteria/broken");
  expect(link.textContent).toBe("Descriptions out of date3");
  // (the count alone: one row asked for)
  expect(asked).toEqual([{ path: "/criteria/broken", body: { page: 1, page_size: 1 } }]);
});

test("for an admin, with nothing out of date: nothing", async () => {
  const asked = draw(admin, 0);
  await vi.waitFor(() => expect(asked).toHaveLength(1));
  await settle(5);
  expect(document.body.textContent).toBe("");
});

test("for someone who is not an admin, or no one: nothing, and nothing asked", async () => {
  for (const user of [editor, undefined]) {
    const asked = draw(user, 3);
    await settle(5);
    expect(asked).toHaveLength(0);
    expect(document.body.textContent).toBe("");
    cleanUp();
  }
});
