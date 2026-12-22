import { execFileSync } from "node:child_process";
import { test, expect } from "@playwright/test";
import type { Results, Status } from "../src/api";
type Replay = { submitted: Status; status: Status; results: Results };

for (const [mode, limit, loop, traffic, difficulty] of [
  ["quick", 20, true, "low", "moderate"],
  ["standard", 60, false, "very low", "easy"],
  ["thorough", 100, false, "moderate", "very hard"],
] as const) {
  test("FastAPI and optimizer · " + mode, async ({ page: p }) => {
    let replay: Replay | undefined;
    await p.route("**/*", (route) => {
      const req = route.request(),
        url = new URL(req.url());
      if (url.pathname === "/searches" && req.method() === "POST") {
        replay = JSON.parse(
          execFileSync(
            ".venv/bin/python",
            ["-m", "backend.tests.browser_search"],
            { cwd: "..", input: req.postData()!, encoding: "utf8" },
          ),
        ) as Replay;
        return route.fulfill({ status: 202, json: replay.submitted });
      }
      if (url.pathname.startsWith("/searches/") && replay) {
        expect(url.pathname).toContain(replay.submitted.id);
        return route.fulfill({
          json: url.pathname.endsWith("/results")
            ? replay.results
            : replay.status,
        });
      }
      return url.port === "5173" ? route.continue() : route.abort();
    });
    await p.goto("/");
    await p.getByLabel("Start radius miles").fill(loop ? "0" : "1");
    await p.getByLabel("Ride distance miles").fill("1.2");
    await p.getByLabel("Loop ride").setChecked(loop);
    await p.getByLabel("Traffic preference").selectOption(traffic);
    await p.getByLabel("Terrain difficulty").selectOption(difficulty);
    await p.locator(".modes button").filter({ hasText: mode }).click();
    await p.getByRole("button", { name: "Generate routes" }).click();
    await expect(p.locator(".ride").first()).toBeVisible({ timeout: 12000 });
    const { search, routes } = replay!.results;
    expect(search.request_budget).toBe(limit);
    expect(search.status).toBe("completed");
    await expect(p.locator(".start")).toHaveCount(routes.length);
    const ride = routes[0],
      card = p.locator(".ride").first();
    expect(ride.actual_start).toEqual(ride.geometry.coordinates[0].slice(0, 2));
    expect(ride.geometry.coordinates.length).toBe(loop ? 4 : 3);
    await expect(card).toContainText("1.2 mi");
    await expect(card).toContainText("66 ft");
    await expect(card).toContainText("0h 9m");
    await expect(card).toContainText("50%");
    await expect(card).toContainText(
      Math.round(ride.scoring.desirability) + " match",
    );
    await expect(card).toContainText(ride.scoring.J.toFixed(3));
    await expect(p.locator(".profile-stats")).toContainText(
      loop ? "Loss 66 ft" : "Loss 49 ft",
    );
  });
}
