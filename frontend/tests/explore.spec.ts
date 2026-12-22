import { test, expect, type Page } from "@playwright/test";
const button = (p: Page, name: string) =>
  p.getByRole("button", { name, exact: true });
test.beforeEach(async ({ page }) => {
  await page.route("**/*", (r) =>
    new URL(r.request().url()).port === "5173" ? r.continue() : r.abort(),
  );
  await page.goto("/?demo=1");
  await expect(page.locator(".start")).toHaveCount(5);
});
test("map and cards stay in sync", async ({ page: p }) => {
  await expect(p.locator(".select").first()).toContainText("20.0 mi");
  await p.locator(".select").nth(1).click();
  await expect(p.locator(".profile")).toContainText("Route 2");
  await p.getByTitle("Select route 3", { exact: true }).click();
  await expect(p.locator(".active .number")).toHaveText("3");
  await button(p, "Hide route 3").click();
  await expect(p.locator(".start")).toHaveCount(4);
  await button(p, "Show route 3").click();
  await expect(p.locator(".start")).toHaveCount(5);
  await p.locator(".ride summary").first().click();
  await expect(p.locator(".ride details").first()).toContainText(
    "Road access missing",
  );
  await expect(p.locator(".ride details").first()).toContainText("63%");
  await p.locator(".map-label").click();
  await expect(p.locator("[stroke-dasharray]")).toHaveCount(0);
  await button(p, "Zoom in").click();
  await button(p, "Fit routes").click();
});
test("reset, location, preferences, budget and cancellation", async ({
  page: p,
}) => {
  await button(p, "Reset search").click();
  await expect(p.getByText("Ready to ride?")).toBeVisible();
  await p
    .getByLabel("Current location", { exact: true })
    .first()
    .fill("Brandenburg");
  await button(p, "Look up location").click();
  await expect(p.locator("#location")).toHaveValue("Brandenburg Gate");
  await p.getByLabel("Start radius miles").fill("4");
  await p.getByLabel("Ride distance miles").fill("20");
  await p.getByLabel("Loop ride").uncheck();
  await p.getByLabel("Traffic preference").selectOption("very low");
  await p.getByLabel("Terrain difficulty").selectOption("hard");
  await p.locator(".modes button").last().click();
  await button(p, "Generate routes").click();
  await expect(p.locator(".empty")).toContainText("/ 100 requests");
  await button(p, "Cancel search").last().click();
  await expect(p.getByText("Search cancelled.")).toBeVisible();
  await p.waitForTimeout(500);
  await expect(p.locator(".ride")).toHaveCount(0);
});
for (const [scenario, message, n] of [
  ["Success", "20/20 requests", 5],
  ["Partial", "Search interrupted", 2],
  ["No routes", "No matching rides", 0],
  ["Rate limit", "Request limit reached", 0],
  ["Server error", "temporarily unavailable", 0],
] as const) {
  test(scenario, async ({ page: p }) => {
    await p.getByLabel("Demo response").selectOption(scenario);
    await button(p, "Generate routes").click();
    await expect(p.locator(".results")).toContainText(message, {
      timeout: 8000,
    });
    await expect(p.locator(".ride")).toHaveCount(n);
  });
}
test("mobile navigation, map pick and methodology", async ({ page: p }) => {
  await p.setViewportSize({ width: 375, height: 812 });
  await expect(p.locator(".map")).toBeVisible();
  await button(p, "Rides").click();
  await p.locator(".select").nth(2).click();
  await expect(p.locator(".profile")).toContainText("Route 3");
  await button(p, "Plan").click();
  await button(p, "Pick on map").click();
  await p.locator(".map").click({ position: { x: 104, y: 200 } });
  await expect(p.locator(".pin.confirmed")).toBeVisible();
  await expect(p.getByText("✓ Location set")).toBeVisible();
  await expect(p.locator("#location")).toBeVisible();
  await expect(p.locator("#location")).toHaveValue(/^52\./);
  await p.getByText("Methodology", { exact: true }).click();
  await expect(p.locator(".method h1")).toBeVisible();

  await expect(p.locator(".katex").first()).toBeVisible();
  await expect(p.locator(".method h2")).toHaveCount(2);
  await expect(p.locator(".katex-error")).toHaveCount(0);
  expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
});
test("GPS and zero radius", async ({ page: p, context }) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 52.53, longitude: 13.4 });
  await button(p, "Use GPS").click();
  await expect(p.locator("#location")).toHaveValue("52.53000, 13.40000");
  await p.getByLabel("Start radius miles").fill("0");
  await button(p, "Generate routes").click();
  await expect(p.getByText("No matching rides")).toBeVisible({ timeout: 8000 });
});
test("selecting a route line and filtering the sample by start distance", async ({
  page: p,
}) => {
  await p
    .locator('.leaflet-overlay-pane path[stroke="#7653cf"]')
    .dispatchEvent("click");
  await expect(p.locator(".profile")).toContainText("Route 2");
  await p.getByLabel("Start radius miles").fill("3.5");
  await button(p, "Generate routes").click();
  await expect(p.locator(".ride")).toHaveCount(3, { timeout: 8000 });
  await expect(p.locator(".select").first()).toContainText("20.0 mi");
});
test("small-screen layouts keep controls on screen", async ({ page: p }) => {
  for (const width of [320, 390, 768]) {
    await p.setViewportSize({ width, height: 760 });
    for (const tab of ["Rides", "Plan", "Map"]) {
      await button(p, tab).click();
      expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBe(
        width,
      );
      expect(
        await p
          .locator(".workspace section:visible")
          .evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBe(true);
    }
  }
});
test("a failed lookup clears stale rides and Hamburg has no sample starts within 15 miles", async ({
  page: p,
}) => {
  await p.locator("#location").fill("Missing town");
  await button(p, "Look up location").click();
  await expect(p.locator(".ride")).toHaveCount(0);
  await expect(p.locator(".start")).toHaveCount(0);
  await p.locator("#location").fill("Hamburg");
  await p.getByLabel("Start radius miles").fill("15");
  await p.getByLabel("Traffic preference").selectOption("unrestricted");
  await p.getByLabel("Terrain difficulty").selectOption("no preference");
  await p.getByLabel("Loop ride").uncheck();
  await button(p, "Generate routes").click();
  await expect(p.locator("#location")).toHaveValue("Hamburg, Germany");
  await expect(p.getByText("No matching rides")).toBeVisible({ timeout: 8000 });
  await expect(p.locator(".ride")).toHaveCount(0);
});
test("small wheel gestures zoom around the pointer", async ({ page: p }) => {
  const circle = p.locator("path[stroke-dasharray]");
  const before = await circle.boundingBox();
  await p.locator(".map").hover();
  await p.mouse.wheel(0, -12);
  await expect
    .poll(async () => (await circle.boundingBox())!.width)
    .toBeGreaterThan(before!.width * 1.3);
});
test("profile tracks map position and comparison selects rides", async ({
  page: p,
}) => {
  const graph = p.locator(".chart svg");
  await expect(p.locator(".profile-stats")).toContainText("Gain 795 ft");
  await graph.hover({ position: { x: 70, y: 30 } });
  await expect(p.locator(".probe")).toBeVisible();
  const start = await p.locator(".probe").boundingBox();
  await graph.press("End");
  await expect(p.locator(".chart output")).toContainText("20.0 mi");
  expect(await p.locator(".probe").boundingBox()).not.toEqual(start);
  await p.getByText("Compare rides").click();
  await expect(p.locator(".compare tbody tr")).toHaveCount(7);
  await button(p, "Select ride 3").click();
  await expect(p.locator(".profile")).toContainText("Route 3");
  await expect(p.locator(".probe")).toHaveCount(0);
});
test("mobile saved rides survive reload without persisting reference location", async ({
  page: p,
}) => {
  await p.setViewportSize({ width: 375, height: 812 });
  await button(p, "Rides").click();
  await button(p, "Save").first().click();
  await button(p, "Plan").click();
  await p.getByLabel("Traffic preference").selectOption("very low");
  await p.getByLabel("Ride distance miles").fill("25");
  await p.locator("#location").fill("Hamburg, Germany");
  await p.reload();
  await button(p, "Plan").click();
  await expect(p.locator("#location")).toHaveValue("Berlin, Germany");
  await expect(p.getByLabel("Ride distance miles")).toHaveValue("25");
  await expect(p.getByLabel("Traffic preference")).toHaveValue("very low");
  expect(await p.evaluate(() => JSON.stringify(localStorage))).not.toContain(
    "current_lon",
  );
  await button(p, "Rides").click();
  await p.getByText("Saved rides (1)").click();
  await p.locator(".favorites button").first().click();
  await expect(p.locator(".start")).toHaveCount(1);
  await expect(p.locator(".pin")).toHaveCount(0);
  await expect(p.locator(".profile")).toBeVisible();
  await button(p, "Rides").click();
  await expect(p.locator(".results")).toContainText("Original search");
  await p.getByText("Saved rides (1)").click();
  p.once("dialog", (d) => d.accept());
  await button(p, "Delete").click();
  await p.reload();
  await button(p, "Rides").click();
  await expect(p.getByText("Saved rides (0)")).toBeVisible();
});

test("short windows leave search modes and map accessible", async ({
  page: p,
}) => {
  await p.setViewportSize({ width: 1280, height: 768 });
  const modes = await p.locator(".modes").boundingBox();
  const submit = await p.locator(".primary").boundingBox();
  expect(modes!.y + modes!.height).toBeLessThan(submit!.y);
  await p.setViewportSize({ width: 667, height: 375 });
  await expect(p.locator(".profile button")).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  await p.locator(".profile button").click();
  await expect(p.locator(".chart")).toBeVisible();
  await expect
    .poll(async () =>
      p.locator(".start").evaluateAll((markers) => {
        const left = document
          .querySelector(".profile")!
          .getBoundingClientRect().left;
        return markers.every((el) => el.getBoundingClientRect().right < left);
      }),
    )
    .toBe(true);
});
