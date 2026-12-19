import { test, expect } from "@playwright/test";
import { randomBytes } from "node:crypto";

// The fixture never contacts a live user pool. Fail closed for every remote request.
test.use({ baseURL: async ({}, use) => use(process.env.FG_BROWSER_URL) });
async function fixture(page) {
  const calls = [];
  const token = randomBytes(24).toString("hex");
  await page.route("**/*", async (route) => {
    const r = route.request(),
      url = new URL(r.url());
    if (url.origin === process.env.FG_BROWSER_URL) {
      if (url.pathname === "/js/config.js")
        return route.fulfill({
          contentType: "text/javascript",
          body: 'export const deployment={domain:"https://example.invalid",client:"exampleclient",api:"https://example.invalid"}',
        });
      if (r.resourceType() === "document") {
        const response = await route.fetch();
        return route.fulfill({
          response,
          headers: {
            ...response.headers(),
            "content-security-policy":
              "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src https://example.invalid https://cognito-idp.us-east-1.amazonaws.com",
          },
        });
      }
      return route.continue();
    }
    const headers = {
      "Access-Control-Allow-Origin": process.env.FG_BROWSER_URL,
    };
    if (url.hostname === "cognito-idp.us-east-1.amazonaws.com") {
      const op = r.headers()["x-amz-target"].split(".").pop();
      calls.push(op);
      const body = r.postDataJSON();
      const reply = (json, status = 200) =>
        route.fulfill({ json, status, headers });
      if (op === "InitiateAuth")
        return reply({
          ChallengeName: "NEW_PASSWORD_REQUIRED",
          Session: token,
        });
      if (op === "RespondToAuthChallenge") {
        if (body.Session !== token) return reply({}, 400);
        return reply({
          AuthenticationResult: { AccessToken: token, ExpiresIn: 120 },
        });
      }
      if (op === "GetUser")
        return reply({ Username: "Traveller", UserAttributes: [] });
      if (op === "ConfirmSignUp") {
        expect(body.ForceAliasCreation).toBe(false);
        if (calls.filter((v) => v === op).length === 1)
          return reply({ __type: "CodeMismatchException" }, 400);
      }
      if (op === "ForgotPassword")
        return reply({ __type: "InvalidParameterException" }, 400);
      return reply({});
    }
    if (url.hostname === "example.invalid") {
      const key = url.pathname.split("/").pop();
      if (r.headers().authorization !== "Bearer " + token)
        return route.fulfill({ status: 401, headers, json: {} });
      return route.fulfill({
        headers,
        json:
          {
            config: { live: true, cloud: true },
            profile: {},
            favourites: [],
            journeys: [],
            notifications: [],
          }[key] || {},
      });
    }
    return route.abort();
  });
  return calls;
}
async function enterPassword(page) {
  const password = randomBytes(18).toString("hex") + "aA2!";
  await page.locator("#a-newPass").fill(password);
  await page.locator("#a-confirm").fill(password);
}
const shot = async (page, name) => {
  if (process.env.CAPTURE_ACCOUNTS)
    await page.screenshot({
      path: ".aws-sam/" + name + ".png",
      animations: "disabled",
      fullPage: true,
    });
};
test("Synthetic account creation, code correction and recovery without confirmed email", async ({
  page,
}) => {
  const calls = await fixture(page);
  await page.goto("/register");
  const submit = () => page.locator("#access .primary").click();
  await page.locator("#a-fullName").fill("Test Traveller");
  await page.locator("#a-username").fill("Traveller");
  await page.locator("#a-email").fill("sample@example.invalid");
  await enterPassword(page);
  await submit();
  expect(calls.length).toBe(0);
  await page.locator("[name=terms]").check();
  await submit();
  await expect(page.locator(".auth-card")).toContainText(
    "s•••@example.invalid",
  );
  await expect(page.locator("#resend")).toBeDisabled();
  const fill = () =>
    page
      .locator("#a-code")
      .fill(String(100000 + Math.floor(Math.random() * 899999)));
  await fill();
  await submit();
  await expect(page.locator(".form-error")).toContainText("did not match");
  await fill();
  await submit();
  await expect(page.locator(".success-mark")).toBeVisible();
  await page.goto("/forgot-password");
  await page.locator("#a-username").fill("Traveller");
  await submit();
  await expect(page.locator(".auth-card")).toContainText(
    "If your account has verified email",
  );
  await fill();
  await enterPassword(page);
  await submit();
  await expect(page.locator(".success-mark")).toBeVisible();
  expect(calls).toContain("ConfirmForgotPassword");
});
test("Synthetic temporary password challenge and access expiry", async ({
  page,
}) => {
  await page.clock.install();
  const calls = await fixture(page);
  await page.goto("/login");
  await page.locator("#a-username").fill("Traveller");
  await page.locator("#a-password").fill(randomBytes(16).toString("hex"));
  await page.locator(".eye").click();
  await expect(page.locator("#a-password")).toHaveAttribute("type", "text");
  await page.locator(".eye").click();
  await page.locator(".primary").click();
  await expect(page.locator("h1:visible")).toContainText(
    "Choose your password",
  );
  await enterPassword(page);
  await page.locator(".primary").click();
  await expect(page.locator(".welcome")).toContainText("Traveller");
  expect(calls).toContain("RespondToAuthChallenge");
  await page.clock.fastForward(121000);
  await expect(page.locator(".form-error")).toContainText("session expired");
});
test("Phone to desktop public routes fit, including refresh and back navigation", async ({
  page,
}) => {
  test.setTimeout(110000);
  await fixture(page);
  for (const width of [1440, 360, 390, 430, 768, 1024, 1920]) {
    await page.setViewportSize({ width, height: width < 500 ? 844 : 960 });
    for (const name of [
      "login",
      "register",
      "plan",
      "forgot-password",
      "reset-password",
      "verify",
      "history",
    ]) {
      await page.goto("/" + name);
      await expect(page.locator("h1:visible")).toHaveCount(1);
      await page.evaluate(() => document.fonts.ready);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
        name + " overflow " + width,
      ).toBeLessThanOrEqual(1);
      expect(
        await page.evaluate(
          () =>
            Array.from(
              document.querySelectorAll("#view button,#view input,#view a.btn"),
            ).filter(
              (b) =>
                b.offsetWidth &&
                (b.getBoundingClientRect().right > innerWidth + 1 ||
                  b.getBoundingClientRect().left < 0),
            ).length,
        ),
      ).toBe(0);
      if ([390, 1440, 1024].includes(width)) await shot(page, name + width);
    }
  }
  await page.locator(".invitation a[href='#login']").click();
  await page.reload();
  await expect(page.locator("#a-username")).toBeVisible();
  await page.locator(".auth-note a").click();
  await expect(page.locator("#a-fullName")).toBeVisible();
  await page.goBack();
  await expect(page.locator("#a-username")).toBeVisible();
  await page.goForward();
  await expect(page.locator("#a-fullName")).toBeVisible();
});
