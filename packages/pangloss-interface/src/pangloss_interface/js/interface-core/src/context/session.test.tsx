// @vitest-environment happy-dom
import { render } from "@solidjs/web";
import { createMemo, createSignal, isPending, Loading, Show } from "solid-js";
import { afterEach, expect, test } from "vitest";
import type { User } from "../api";
import { NavExpandedProvider, PageFrame } from "./navbar";
import {
  NavigationPendingProvider,
  SessionProvider,
  useCurrentUser,
  userIsLoggedIn,
  useSessionKey,
  usePagePending,
  useSessionPending,
} from "./session";

const demo = { username: "demo", email: "d@example.org", fullName: null, admin: false } as User;

let cleanup: (() => void) | undefined;
afterEach(() => cleanup?.());

function mount(view: () => any) {
  const container = document.createElement("div");
  document.body.append(container);
  const dispose = render(view, container);
  cleanup = () => {
    dispose();
    container.remove();
  };
  return container;
}

function Shown() {
  return (
    <Show when={userIsLoggedIn()} fallback={<p>out</p>}>
      <p>in {useCurrentUser()?.username}</p>
    </Show>
  );
}

test("userIsLoggedIn is true for a user and false for none", () => {
  const yes = mount(() => (
    <SessionProvider user={() => demo}>
      <Shown />
    </SessionProvider>
  ));
  expect(yes.textContent).toBe("in demo");
  cleanup?.();
  const no = mount(() => (
    <SessionProvider user={() => undefined}>
      <Shown />
    </SessionProvider>
  ));
  expect(no.textContent).toBe("out");
});

test("what shows follows the user when it changes (logging in and out)", async () => {
  const [user, setUser] = createSignal<User | undefined>(undefined);
  const container = mount(() => (
    <SessionProvider user={user}>
      <Shown />
    </SessionProvider>
  ));
  expect(container.textContent).toBe("out");
  setUser(demo);
  await new Promise((resolve) => setTimeout(resolve));
  expect(container.textContent).toBe("in demo");
  setUser(undefined);
  await new Promise((resolve) => setTimeout(resolve));
  expect(container.textContent).toBe("out");
});

test("what reads the session key is read again on logging in and out, not when the same user is asked for again", async () => {
  const [user, setUser] = createSignal<User | undefined>(undefined);
  let reads = 0;
  function Reader() {
    const session = useSessionKey();
    const read = createMemo(() => {
      session();
      reads += 1;
      return reads;
    });
    return <p>{read()}</p>;
  }
  mount(() => (
    <SessionProvider user={user}>
      <Reader />
    </SessionProvider>
  ));
  const settle = () => new Promise((resolve) => setTimeout(resolve));
  expect(reads).toBe(1);
  setUser(demo);
  await settle();
  expect(reads).toBe(2);
  // (the session asked for again, as after a save: a new object, the same user)
  setUser({ ...demo });
  await settle();
  expect(reads).toBe(2);
  setUser(undefined);
  await settle();
  expect(reads).toBe(3);
});

test("it is an error to ask without a SessionProvider (Solid 2.0 says so itself)", () => {
  expect(() => mount(() => <Shown />)).toThrow(/no provider/);
});

test("a page is greyed and busy while the session is read again, the page before still on show, and not before", async () => {
  const [asked, setAsked] = createSignal(0);
  let answer!: (user: User | undefined) => void;
  // (who is logged in, asked of the server again each time `asked` changes, as after a login)
  const user = createMemo(() => {
    asked();
    return new Promise<User | undefined>((resolve) => (answer = resolve));
  });
  const container = mount(() => (
    <SessionProvider user={user}>
      <NavExpandedProvider>
        <Loading fallback={<p>loading</p>}>
          <PageFrame>
            <Shown />
          </PageFrame>
        </Loading>
      </NavExpandedProvider>
    </SessionProvider>
  ));
  const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
  const main = () => container.querySelector("main");
  await settle();
  // (the first answer is a load, not a wait over what is on show: nothing greyed)
  answer(undefined);
  await settle();
  expect(main()?.textContent).toBe("out");
  expect(main()?.getAttribute("aria-busy")).toBeNull();
  expect(main()?.className).not.toContain("opacity-50");
  // (logged in: read again, the page before on show meanwhile, greyed and said to be busy)
  setAsked(1);
  await settle();
  expect(main()?.textContent).toBe("out");
  expect(main()?.getAttribute("aria-busy")).toBe("true");
  expect(main()?.className).toContain("opacity-50");
  answer(demo);
  await settle();
  expect(main()?.textContent).toBe("in demo");
  expect(main()?.getAttribute("aria-busy")).toBeNull();
  expect(main()?.className).not.toContain("opacity-50");
});

test("with no SessionProvider nothing is pending", () => {
  let pending: boolean | undefined;
  function Reader() {
    const reading = useSessionPending();
    pending = reading();
    return null;
  }
  mount(() => <Reader />);
  expect(pending).toBe(false);
});

test("a page is greyed and busy while a navigation to another page is held, the page before still on show", async () => {
  // (as the router does: the page read for an address, and whether that read is held, given by the application)
  const [address, setAddress] = createSignal("/a");
  const answers = new Map<string, (text: string) => void>();
  const page = createMemo(() => {
    const at = address();
    return new Promise<string>((resolve) => answers.set(at, resolve));
  });
  const navigating = () => isPending(page);
  function Page() {
    return <p>{page()}</p>;
  }
  const container = mount(() => (
    <SessionProvider user={() => demo}>
      <NavigationPendingProvider pending={navigating}>
        <NavExpandedProvider>
          <Loading fallback={<p>loading</p>}>
            <PageFrame>
              <Page />
            </PageFrame>
          </Loading>
        </NavExpandedProvider>
      </NavigationPendingProvider>
    </SessionProvider>
  ));
  const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
  const main = () => container.querySelector("main");
  await settle();
  answers.get("/a")!("page a");
  await settle();
  expect(main()?.textContent).toBe("page a");
  expect(main()?.getAttribute("aria-busy")).toBeNull();
  // (a link followed: the page before on show while the next is read, greyed and said to be busy)
  setAddress("/b");
  await settle();
  expect(main()?.textContent).toBe("page a");
  expect(main()?.getAttribute("aria-busy")).toBe("true");
  expect(main()?.className).toContain("opacity-50");
  answers.get("/b")!("page b");
  await settle();
  expect(main()?.textContent).toBe("page b");
  expect(main()?.getAttribute("aria-busy")).toBeNull();
  expect(main()?.className).not.toContain("opacity-50");
});

test("with no NavigationPendingProvider a page is pending only while the session is", () => {
  let pending: boolean | undefined;
  function Reader() {
    const reading = usePagePending();
    pending = reading();
    return null;
  }
  mount(() => (
    <SessionProvider user={() => demo}>
      <Reader />
    </SessionProvider>
  ));
  expect(pending).toBe(false);
});
