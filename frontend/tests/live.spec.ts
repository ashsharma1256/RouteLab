import { test, expect } from "@playwright/test";
import sample from "../src/demo.json" with { type: "json" };
const done = sample.search;
const queued = {
  ...done,
  status: "queued",
  phase: "queued",
  requests_used: 0,
  message: null,
};
const submit = "Generate routes";
test.beforeEach(async ({ page: p }) => {
  await p.route("**/*", (r) =>
    new URL(r.request().url()).port === "5173" ? r.continue() : r.abort(),
  );
  await p.goto("/");
  await expect(p.locator(".ride")).toHaveCount(0);
});
test("lookup, mapped preferences, actual phase and completed full-budget rides", async ({
  page: p,
}) => {
  const calls: string[] = [];
  let body;
  await p.route("**/geocode", (r) =>
    r.fulfill({
      json: {
        geocoding_requests: 1,
        places: [
          {
            label: "Berlin, Germany",
            longitude: 13.405,
            latitude: 52.52,
          },
          { label: "Berlin, NH", longitude: -78.8, latitude: 43 },
        ],
      },
    }),
  );
  await p.route("**/searches**", (r) => {
    const method = r.request().method();
    calls.push(method);
    if (method === "POST") {
      body = r.request().postDataJSON();
      return r.fulfill({ status: 202, json: queued });
    }
    return r.fulfill({
      json: r.request().url().endsWith("/results")
        ? sample
        : calls.length === 2
          ? { ...queued, status: "running", phase: "refine", requests_used: 9 }
          : done,
    });
  });
  await p.locator("#location").fill("Berlin");
  await p.getByLabel("Look up location").click();
  await p.getByRole("button", { name: "Berlin, Germany", exact: true }).click();
  await p.getByLabel("Start radius miles").fill("15");
  await p.getByLabel("Ride distance miles").fill("20");
  await p.getByLabel("Traffic preference").selectOption("unrestricted");
  await p.getByLabel("Terrain difficulty").selectOption("no preference");
  await p.getByLabel("Loop ride").uncheck();
  await p.getByRole("button", { name: submit }).click();
  await expect(p.getByText("Queued")).toBeVisible();
  await expect(p.getByText("Refining routes")).toBeVisible();
  await expect(p.getByText("9 / 20 requests")).toBeVisible();
  await expect(p.locator(".ride")).toHaveCount(5);
  expect(body).toEqual({
    current_lon: 13.405,
    current_lat: 52.52,
    start_radius_m: 15 * 1609.344,
    distance_m: 20 * 1609.344,
    traffic: "unrestricted",
    difficulty: "no preference",
    loop: false,
    mode: "quick",
  });
  expect(calls).toEqual(["POST", "GET", "GET", "GET"]);
  await expect(p.locator(".start")).toHaveCount(5);
  await expect(p.locator(".active")).toContainText("20.0 mi");
  await expect(p.locator(".active")).toContainText("795 ft");
  await expect(p.locator(".active")).toContainText("82 match");
  await expect(p.locator(".profile")).toContainText("Route 1");
});
test("cancel before submission returns deletes once and retains available rides", async ({
  page: p,
}) => {
  const cancelled = { ...done, status: "cancelled", requests_used: 4 };
  const calls: string[] = [];
  let release!: () => void;
  const pending = new Promise<void>((resolve) => (release = resolve));
  await p.route("**/searches**", async (r) => {
    const method = r.request().method();
    calls.push(method);
    if (method === "POST") await pending;
    return r.fulfill({
      json:
        method === "POST"
          ? queued
          : method === "DELETE"
            ? cancelled
            : {
                ...sample,
                search: cancelled,
                routes: sample.routes.slice(0, 1),
              },
    });
  });
  await p.getByRole("button", { name: submit }).click();
  await p
    .locator("form")
    .evaluate((f) => (f as HTMLFormElement).requestSubmit());
  await p.getByText("Cancel search").last().click();
  release();
  await expect(p.getByText("Search cancelled.")).toBeVisible();
  await expect(p.locator(".ride")).toHaveCount(1);
  expect(calls).toEqual(["POST", "DELETE", "GET"]);
});
for (const [code, text] of [
  [429, "Request limit"],
  [500, "Server error"],
  [422, "Check the location"],
  [0, "Cannot reach"],
] as const) {
  test("submission failure " + code, async ({ page: p }) => {
    await p.route("**/searches", (r) =>
      code
        ? r.fulfill({ status: code, body: "private diagnostic" })
        : r.abort(),
    );
    await p.getByRole("button", { name: submit }).click();
    await expect(p.locator(".results")).toContainText(text);
    await expect(p.locator("body")).not.toContainText("private diagnostic");
  });
}
test("partial open ride with missing elevation", async ({ page: p }) => {
  const partial = {
    ...done,
    status: "partial",
    message: "Service unavailable",
  };
  const ride = sample.routes[0];
  const geometry = {
    ...ride.geometry,
    coordinates: ride.geometry.coordinates
      .slice(0, -5)
      .map((c) => c.slice(0, 2)),
  };
  await p.route("**/searches**", (r) =>
    r.fulfill({
      json:
        r.request().method() === "POST"
          ? partial
          : {
              ...sample,
              search: partial,
              routes: [
                {
                  ...ride,
                  geometry,
                  ascent_m: null,
                  scoring: {
                    ...ride.scoring,
                    terrain: { ...ride.scoring.terrain, K: null },
                  },
                },
              ],
            },
    }),
  );
  await p.getByLabel("Loop ride").uncheck();
  await p.getByRole("button", { name: submit }).click();
  await expect(p.locator(".results")).toContainText("Search interrupted");
  await expect(p.locator(".ride")).toContainText("Unknown");
  await expect(p.locator(".profile")).toHaveCount(0);
});
test("edited location supersedes stale geocoding", async ({ page: p }) => {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => (release = resolve));
  await p.route("**/geocode", async (r) => {
    await wait;
    await r.fulfill({
      json: {
        geocoding_requests: 1,
        places: [{ label: "Old", longitude: 1, latitude: 2 }],
      },
    });
  });
  await p.locator("#location").fill("Old town");
  await p.getByLabel("Look up location").click();
  await p.locator("#location").fill("New town");
  const response = p.waitForResponse("**/geocode");
  release();
  await response;
  await expect(p.locator("#location")).toHaveValue("New town");
});
test("timeout unlocks search without retrying", async ({ page: p }) => {
  await p.evaluate(() => {
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    AbortSignal.timeout = () => timeout(30);
  });
  await p.route("**/searches", async (r) => {
    await new Promise((resolve) => setTimeout(resolve, 200));
    await r.abort();
  });
  await p.getByRole("button", { name: submit }).click();
  await expect(p.locator(".results")).toContainText("timed out");
  await expect(p.getByRole("button", { name: submit })).toBeEnabled();
});
test("route guide, optional address, links and exact GPX", async ({
  page: p,
}) => {
  const ride = {
    ...sample.routes[0],
    steps: [
      { road: "Main St", instruction: "Head west", distance_m: 1609.344 },
      { road: "Park St", instruction: "Turn right", distance_m: 500 },
    ],
  };
  await p.route("**/searches**", (r) =>
    r.fulfill({
      json:
        r.request().method() === "POST" ? done : { ...sample, routes: [ride] },
    }),
  );
  let lookups = 0;
  await p.route("**/reverse", (r) => {
    lookups++;
    expect(r.request().postDataJSON()).toEqual({
      longitude: ride.actual_start[0],
      latitude: ride.actual_start[1],
    });
    return r.fulfill({
      json: { places: [{ label: "Example Road" }], geocoding_requests: 1 },
    });
  });
  await p.getByRole("button", { name: submit }).click();
  await p.getByText("Ride details").click();
  await expect(p.locator(".guide")).toContainText("Sample A → Sample B");
  await p.getByText(/Turn-by-turn/).click();
  await expect(p.locator(".guide ol")).toContainText("1.00 mi Turn right");
  expect(lookups).toBe(0);
  await p.getByText("Find nearby address").click();
  await expect(p.getByText("Example Road")).toBeVisible();
  expect(lookups).toBe(1);
  const url = new URL(
    (await p.getByText("Open in Google Maps").getAttribute("href"))!,
  );
  expect(url.searchParams.get("origin")).toBe(
    [...ride.actual_start].reverse().join(","),
  );
  expect(url.searchParams.get("travelmode")).toBe("bicycling");
  expect(url.searchParams.get("waypoints")!.split("|")).toHaveLength(3);
  await expect(p.getByText("Open in Google Maps (approx.)")).toBeVisible();
  const startURL = new URL(
    (await p.getByText("Navigate to start").getAttribute("href"))!,
  );
  expect(startURL.searchParams.get("destination")).toBe(
    url.searchParams.get("origin"),
  );
  await p.getByRole("button", { name: "Save", exact: true }).click();
  let regenerated = false;
  await p.route("**/searches**", (r) => {
    regenerated = true;
    return r.abort();
  });
  await p.reload();
  await p.getByText("Saved rides (1)").click();
  await p.locator(".favorites button").first().click();
  await p.getByText("Ride details").click();
  await p.getByText(/Turn-by-turn/).click();
  await expect(p.locator(".guide ol")).toContainText("Turn right");
  expect(lookups).toBe(1);
  expect(regenerated).toBe(false);
  const ready = p.waitForEvent("download");
  await p.getByText("Download GPX").click();
  const download = await ready;
  const { readFile } = await import("node:fs/promises");
  const text = await readFile(await download.path(), "utf8");
  const points = await p.evaluate(
    (xml) =>
      Array.from(
        new DOMParser()
          .parseFromString(xml, "application/xml")
          .querySelectorAll("trkpt"),
        (node) => [
          Number(node.getAttribute("lon")),
          Number(node.getAttribute("lat")),
          Number(node.querySelector("ele")?.textContent),
        ],
      ),
    text,
  );
  expect(points).toEqual(ride.geometry.coordinates);
});

test("Enter in location resolves a place without spending a search budget", async ({
  page: p,
}) => {
  let jobs = 0;
  await p.route("**/searches", (r) => {
    jobs++;
    return r.abort();
  });
  await p.route("**/geocode", (r) =>
    r.fulfill({
      json: {
        places: [
          { longitude: 9.9937, latitude: 53.5511, label: "Hamburg, Germany" },
        ],
        geocoding_requests: 1,
      },
    }),
  );
  await p.locator("#location").fill("Hamburg");
  await p.locator("#location").press("Enter");
  await expect(p.locator("#location")).toHaveValue("Hamburg, Germany");
  await expect(p.getByRole("button", { name: submit })).toBeEnabled();
  expect(jobs).toBe(0);
});
test("malformed browser data does not prevent a fresh search", async ({
  page: p,
}) => {
  await p.evaluate(() => {
    localStorage.setItem(
      "routelab.rides.v1",
      JSON.stringify([
        {
          ride: {
            geometry: {
              coordinates: [
                [1, 2],
                [3, 4],
              ],
            },
          },
          preferences: {},
        },
      ]),
    );
    const key = "routelab.preferences.v1";
    localStorage.setItem(
      key,
      JSON.stringify({
        ...JSON.parse(localStorage.getItem(key)!),
        start_radius_m: 1e10,
      }),
    );
  });
  await p.reload();
  await expect(p.getByText("Saved rides (0)")).toBeVisible();
  await expect(p.getByLabel("Start radius miles")).toHaveValue("6.2");
});
