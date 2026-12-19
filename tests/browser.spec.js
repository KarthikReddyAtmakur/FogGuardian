import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test.use({ baseURL: async ({}, use) => await use(process.env.FG_BROWSER_URL) });
const widths = [1440, 360, 390, 768, 1024, 1920];
for (const width of widths)
  test("Journey at " + width, async ({ page }) => {
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(msg.text());
    });
    await page.setViewportSize({ width, height: width < 500 ? 844 : 1000 });
    const click = async (a) =>
      page
        .locator('[data-act="' + a + '"]')
        .first()
        .click();
    const go = async (name) => {
      await page.evaluate((n) => (location.hash = n), name);
      await expect(page.locator("aside a.active")).toHaveAttribute(
        "href",
        "#" + name,
      );
    };
    const shot = async (name) => {
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(180);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
        name + " overflow",
      ).toBeLessThanOrEqual(1);
      if (process.env.CAPTURE)
        await page.screenshot({
          path: "docs/screenshots/" + name + "-" + width + ".png",
          fullPage: name !== "landing",
          animations: "disabled",
        });
    };
    await page.goto("/");
    await expect(page.locator(".features article")).toHaveCount(8);
    await shot("landing");
    await page.getByText("Explore Demo", { exact: true }).click();
    await expect(page.locator("#plan")).toBeVisible();
    await shot("planner");
    await click("swap");
    await expect(page.locator("[name=source]")).toHaveValue("Vijayawada");
    await click("swap");
    await page.locator("#plan .btn").click();
    await expect(page.locator(".metrics")).toContainText("80 m");
    await expect(page.locator(".advice h2")).toHaveText(/9:00/);
    await expect(page.locator(".leaflet-marker-icon")).toHaveCount(19);
    await shot("dashboard");
    if (width === 1440) {
      const a = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa"])
        .analyze();
      console.log(
        "axe",
        JSON.stringify(
          a.violations.map((v) => [
            v.id,
            v.nodes.slice(0, 2).map((n) => n.target),
          ]),
        ),
      );
    }
    if (![1440, 390].includes(width)) {
      expect(errors).toEqual([]);
      return;
    }
    await page.locator(".leaflet-marker-icon").first().click({ force: true });
    await expect(page.locator(".leaflet-popup")).toBeVisible();
    await page.locator("#metric").selectOption({ label: "Fog exposure" });
    await page.locator("[data-act=window]").last().click();
    await expect(page.locator(".metrics")).toContainText("1,500 m");
    await page.locator("[data-act=route]").last().click();
    await expect(page.locator(".metrics")).toContainText("308.0");
    await page.locator("[data-act=route]").first().click();
    await expect(page.locator(".metrics")).toContainText("275.0");
    await page.locator(".advice a").first().click();
    await page.locator("#chat input").fill("Why is my journey high risk?");
    await page.locator("#chat button").first().click();
    await expect(page.locator("#messages")).toContainText("Rule-based");
    await shot("assistant");
    await go("monitoring");
    await page.locator("#consent").check();
    await click("start");
    await expect(page.locator(".pulse")).toBeVisible();
    await click("improve");
    await expect(page.locator("#view")).toContainText("Improvement");
    await shot("monitoring");
    await click("pause");
    await click("resume");
    await click("cancel");
    await expect(page.locator("#consent")).toBeVisible();
    await go("notifications");
    await expect(page.locator(".list")).toContainText("Improvement");
    await click("read");
    await shot("notifications");
    await go("family");
    await page.locator("[name=name]").fill("Demo sibling");
    await page.locator("[name=consent]").check();
    await page.locator("#contact button").click();
    await page.locator("#allow").check();
    await click("enable");
    await click("depart");
    await expect(page.locator("#view")).toContainText("In transit");
    await shot("family");
    await click("missed");
    await expect(page.locator(".list")).toContainText("Missed check-in");
    await go("history");
    await expect(page.locator(".list")).toContainText("Hyderabad");
    await shot("history");
    await page.locator("#language").selectOption("te");
    await expect(page.locator("aside nav")).toContainText("చరిత్ర");
    await page.locator("#language").selectOption("hi");
    await expect(page.locator("aside nav")).toContainText("इतिहास");
    await page.locator("#language").selectOption("en");
    await go("settings");
    await expect(page.locator("#view")).toContainText("Operating mode");
    await shot("settings");
    await page.locator('[href="#login"]').click();
    await expect(page.locator("#view")).toContainText("Cognito");
    await shot("login");
    expect(errors).toEqual([]);
  });
test("Validation, loading, failure and empty state", async ({ page }) => {
  await page.goto("/#history");
  await expect(page.locator("#view")).toContainText("No matching");
  await page.locator("#view a").click();
  await page.locator("[name=source]").fill("Hyderabad");
  await page.locator("[name=destination]").fill("Hyderabad");
  await page.locator("#plan .btn").click();
  await expect(page.locator(".error")).toContainText("different");
  await page.locator("[name=destination]").fill("Vijayawada");
  await page.route("**/journeys/analyse", async (route) => {
    await new Promise((r) => setTimeout(r, 400));
    await route.fulfill({ status: 502, json: { detail: "Weather offline" } });
  });
  await page.locator("#plan .btn").click();
  await expect(page.locator("#plan .btn")).toBeDisabled();
  await expect(page.locator(".error")).toHaveText("Weather offline");
  await expect(page.locator("body")).toHaveClass(/still/);
});

test("Mobile menu, partial coverage, language and report", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 820 });
  await page.goto("/");
  await page.locator("header .menu").click();
  await page.locator("header nav a[href='/how-it-works']").click();
  await expect(page.locator("header nav")).toBeHidden();
  await page.locator(".hero .btn[href='/plan']").click();
  await page.locator(".real-note a").click();
  await page.locator("[name=scenario]").selectOption("4");
  await page.locator("#plan .btn").click();
  await expect(page.locator(".advice h2")).toHaveText("No eligible window");
  await expect(page.locator("#view")).toContainText("Incomplete forecast");
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".metrics")).toBeVisible();
  await expect(page.locator(".bar")).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  await page.locator(".bar .menu").click();
  await page.locator('aside [href="#history"]').click();
  await page.locator("#search").fill("Hyderabad");
  await page.locator("[data-act=repeat]").click();
  await expect(page.locator("[name=scenario]")).toHaveValue("4");
  await page.locator(".bar .menu").click();
  await page.locator('aside [href="#history"]').click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.locator("[data-act=delete]").click();
  await expect(page.locator(".list")).toContainText("No matching");
});
test("Landing keyboard, motion and privacy", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  await expect(page.locator(".features article")).toHaveCount(8);
  await page.locator(".motion").click();
  await expect(page.locator("body")).toHaveClass(/still/);
  await page.locator('footer a[href="#privacy"]').click();
  await expect(page.locator("#privacy")).toHaveAttribute("open", "");
  await page.keyboard.press("Escape");
  await page.goto("/#register");
  await expect(page.locator("#view")).toContainText("Cognito");
});

test("Credentialed CORS between reserved frontend and API ports", async ({
  page,
}) => {
  await page.goto("/");
  const api = process.env.FG_API_URL;
  const response = await page.evaluate(async (url) => {
    const result = await fetch(url + "/api/v1/demo/scenarios", {
      headers: { "X-Mode": "demo" },
      credentials: "include",
    });
    return result.json();
  }, api);
  expect(response).toHaveLength(7);
  expect(new URL(page.url()).origin).not.toEqual(api);
});

for (const width of widths)
  test("Fresh real planner " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript(() => {
      sessionStorage.mode = "demo";
      localStorage.mode = "demo";
    });
    await page.goto("/");
    await page.locator(".hero .btn[href='/plan']").click();
    await expect(page.locator("#source")).toHaveValue("");
    await expect(page.locator("#destination")).toHaveValue("");
    await expect(page.locator("#exit-demo")).toBeHidden();
    const delay = await page.evaluate(
      () =>
        Date.parse(
          document.querySelector("[name=date]").value +
            "T" +
            document.querySelector("[name=time]").value +
            ":00+05:30",
        ) - Date.now(),
    );
    expect(delay).toBeGreaterThan(0);
    expect(delay).toBeLessThanOrEqual(2700000);
    await page.reload();
    await expect(page.locator("#source")).toHaveValue("");
    await expect(page.locator("#mode")).not.toContainText("Demo");
    await page.route("**/locations/search?*", (route) =>
      route.fulfill({
        json: [
          "Central, Goa",
          "Central, Punjab",
          "<img src=x onerror=alert(1)>",
        ],
      }),
    );
    const input = page.locator("#source");
    await input.fill("Central");
    await expect(page.locator("#sourceChoices li")).toHaveCount(3);
    expect(await page.locator("#sourceChoices img").count()).toEqual(0);
    await input.press("ArrowDown");
    await input.press("ArrowDown");
    await input.press("Enter");
    await expect(input).toHaveValue("Central, Punjab");
    await page.locator("[data-act=swap]").click();
    await expect(page.locator("#destination")).toHaveValue("Central, Punjab");
    await input.fill("Central, Goa");
    await page.locator("#plan button.btn").click();
    await expect(page.locator(".error")).toContainText("unavailable");
    await expect(input).toHaveValue("Central, Goa");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      ),
    ).toBeLessThanOrEqual(1);
    await page.locator(".real-note a").click();
    await expect(page.locator("#mode")).toContainText("Simulated Data");
    await page.locator("#exit-demo").click();
    await expect(input).toHaveValue("");
    await expect(page.locator("#mode")).not.toContainText("Demo");
  });
test("localhost keeps the API same-site", async ({ page, baseURL }) => {
  await page.goto(baseURL.replace("127.0.0.1", "localhost") + "/#demo");
  await page.locator("#plan button.btn").click();
  await expect(page.locator(".metrics")).toContainText("80 m");
});
test("Public account form and guest planner render without private API requests", async ({
  page,
}) => {
  const outside = [];
  await page.route("**/js/config.js", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `export const deployment={domain:"https://example.auth.us-east-1.amazoncognito.com",client:"examplepublicclient",api:"https://example.execute-api.us-east-1.amazonaws.com",selfSignup:true};`,
    }),
  );
  await page.route("https://**/*", (route) => {
    outside.push(new URL(route.request().url()).hostname);
    return route.abort();
  });
  await page.goto("/#register");
  await expect(
    page.locator('#a-fullName'),
  ).toBeVisible();
  await expect(page.locator("[data-act=signup]")).toHaveCount(0);
  await page.goto("/#planner");
  await expect(page.locator("#source")).toHaveValue("");
  await expect(page.locator("#mode")).not.toContainText("Demo");
  expect(outside).toEqual([]);
});

test("Cloud simulation respects the worker cadence and disabled schedule", async ({
  page,
}) => {
  let enabled = true;
  await page.route("**/api/v1/config", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        cloud: true,
        scheduler: enabled,
        interval: 15,
      },
    });
  });
  await page.goto("/#demo");
  await page.locator("#plan .btn").click();
  await expect(page.locator(".metrics")).toContainText("80 m");
  await page.locator('aside [href="#monitoring"]').click();
  await expect(page.locator("#view")).toContainText(
    "AWS Scheduler · 15 minutes",
  );
  await expect(page.locator("#consent")).toBeVisible();
  enabled = false;
  await page.locator('aside [href="#history"]').click();
  await expect(page.locator(".list")).toContainText("Hyderabad");
  await page.locator('aside [href="#monitoring"]').click();
  const view = page.locator("#view");
  await expect(view).toContainText("schedule disabled");
  await expect(view).not.toContainText("60 seconds");
  await expect(
    page.locator("#consent,[data-act=start],[data-act=resume]"),
  ).toHaveCount(0);
  await page.locator("[data-act=refresh]").click();
  await expect(view).not.toContainText("No checks yet.");
  await expect(view).toContainText("Automatic alerts are off.");
});
