// @vitest-environment happy-dom
import {
  ApiProvider,
  ComponentsProvider,
  ConsoleMountProvider,
  defaultComponents,
  ModelsProvider,
  NavExpandedProvider,
  SessionProvider,
} from "@pangloss/interface-core";
import type { ApiClient, ModelDefinitions } from "@pangloss/interface-core";
import { render } from "@solidjs/web";
import { flush } from "solid-js";
import { afterEach, expect, test, vi } from "vitest";
import type { YearsReport } from "../api";

// (the address's search parameters, as a signal this test sets: the page reads them with `useSearchParams`)
const address = vi.hoisted(() => ({ set: (_next: Record<string, string | undefined>) => {} }));
vi.mock("@solidjs/router", async (original) => {
  const { createSignal } = await import("solid-js");
  const [params, setParams] = createSignal<Record<string, string | undefined>>({});
  address.set = (next) => setParams({ ...params(), ...next });
  const search = new Proxy({}, { get: (_target, key) => params()[key as string] });
  return {
    ...(await original<typeof import("@solidjs/router")>()),
    useSearchParams: () => [search, (next: Record<string, string | undefined>) => address.set(next)],
    useLocation: () => ({ pathname: "/calendar", hash: "", search: "", query: {} }),
  };
});

const { default: YearsPage, YearsTable } = await import("./YearsPage");

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.innerHTML = "";
  address.set({ calendar: undefined });
});

test("each year is a row with its count and its months, each a link to the month", () => {
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <YearsTable
        report={{
          calendar: "julian",
          first_year: 1499,
          last_year: 1502,
          years: [
            { year: 1499, count: 0 },
            { year: 1500, count: 12 },
            { year: 1501, count: 3 },
            { year: 1502, count: 1 },
          ],
          truncated: false,
        }}
      />
    ),
    container,
  );
  const rows = [...document.body.querySelectorAll<HTMLElement>('[data-testid="calendar-year"]')];
  expect(rows.length).toBe(4);
  expect(rows[3]!.querySelector('[data-testid="calendar-year-count"]')!.textContent).toBe("1event");
  expect(rows[1]!.querySelector("th a")!.getAttribute("href")).toBe("/calendar/julian/1500/1");
  // (the count at the end: a number in a circle, then the word)
  expect(rows[1]!.querySelector('[data-testid="calendar-year-count"]')!.textContent).toBe("12events");
  expect(rows[2]!.querySelector('[data-testid="calendar-year-count"]')!.textContent).toBe("3events");
  expect(rows[1]!.id).toBe("year-1500");
  expect(rows.every((row) => row.getAttribute("aria-current") === null)).toBe(true);
  const months = [...rows[1]!.querySelectorAll<HTMLAnchorElement>("td a")];
  expect(months.length).toBe(12);
  expect(months[2]!.getAttribute("href")).toBe("/calendar/julian/1500/3");
  expect(months[2]!.textContent).toBe("Mar");
  expect(months[2]!.getAttribute("aria-label")).toBe("March 1500");
  // (a year with nothing in it is greyed)
  expect(rows[0]!.className).toContain("text-slate-400");
  expect(rows[1]!.className).not.toContain("text-slate-400");
});

test("while the years in the other calendar (`?calendar=`) are read, those on show are greyed and said to be busy", async () => {
  const years = (calendar: "julian" | "gregorian"): YearsReport => ({
    calendar,
    first_year: 1500,
    last_year: 1501,
    years: [
      { year: 1500, count: 2 },
      { year: 1501, count: 0 },
    ],
    truncated: false,
  });
  let answer: (report: YearsReport) => void = () => {};
  const api = {
    baseUrl: "/api",
    get: vi.fn(async (path: string) => {
      if (path === "/calendar/settings")
        return { calendar: "julian", first_year: 1500, last_year: 1501, narrow_days: 0, extend_margin_years: 0 };
      if (path === "/calendar/years/julian") return years("julian");
      if (path === "/calendar/years/gregorian") return new Promise<YearsReport>((resolve) => (answer = resolve));
      throw new Error(`not expected: ${path}`);
    }),
  } as unknown as ApiClient;
  const container = document.createElement("div");
  document.body.append(container);
  dispose = render(
    () => (
      <ComponentsProvider components={defaultComponents}>
        <SessionProvider user={() => undefined}>
          <ModelsProvider definitions={{ models: {}, enums: {} } as ModelDefinitions}>
            <ApiProvider client={api}>
              <NavExpandedProvider>
                <ConsoleMountProvider>
                  <YearsPage />
                </ConsoleMountProvider>
              </NavExpandedProvider>
            </ApiProvider>
          </ModelsProvider>
        </SessionProvider>
      </ComponentsProvider>
    ),
    container,
  );
  const settle = async () => {
    for (let n = 0; n < 5; n++) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      flush();
    }
  };
  await settle();
  const read = () => document.body.querySelector<HTMLElement>('[data-testid="calendar-years-read"]')!;
  expect(read().getAttribute("aria-busy")).toBeNull();
  expect(document.body.querySelectorAll('[data-testid="calendar-year"]').length).toBe(2);

  address.set({ calendar: "gregorian" });
  await settle();
  expect(read().getAttribute("aria-busy")).toBe("true");
  expect(read().className).toContain("opacity-50");
  // (the Julian years still on show meanwhile)
  expect(document.body.querySelector("th a")!.getAttribute("href")).toBe("/calendar/julian/1500/1");

  answer(years("gregorian"));
  await settle();
  expect(read().getAttribute("aria-busy")).toBeNull();
  expect(read().className).not.toContain("opacity-50");
  expect(document.body.querySelector("th a")!.getAttribute("href")).toBe("/calendar/gregorian/1500/1");
});
