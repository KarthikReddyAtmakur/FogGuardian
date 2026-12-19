import { $, esc, icon, icons, view, state, api, toast, go } from "./core.js";
import { auth, asClient, asUser, establish, userInfo } from "./auth.js";

const mask = (email) =>
  email?.includes("@")
    ? email[0] + "•••@" + email.split("@").pop()
    : "your email";
const field = (
  key,
  label,
  placeholder,
  symbol,
  kind = "text",
  autocomplete = "off",
  attrs = "",
) =>
  `<div class="auth-field"><label for="a-${key}">${label}</label><div>${icon(symbol)}<input id="a-${key}" name="${key}" type="${kind}" placeholder="${placeholder}" autocomplete="${autocomplete}" required ${attrs}>${kind === "password" ? `<button type="button" class="eye" aria-label="Show password" aria-pressed="false">${icon("eye")}</button>` : ""}</div></div>`;
const username = () =>
  field(
    "username",
    "Username or verified email",
    "Enter your username or email",
    "user-round",
    "text",
    "username",
    'maxlength="128" autocapitalize="none" spellcheck="false"',
  );
const pass = (current = false, label = current ? "Password" : "New password") =>
  field(
    current ? "password" : "newPass",
    label,
    current ? "Enter your password" : "At least 12 characters",
    "lock-keyhole",
    "password",
    current ? "current-password" : "new-password",
    'maxlength="256"',
  );
const passwords = (first = false) =>
  pass(false, first ? "Password" : "New password") +
  `<div class="quality"><meter id="strength" aria-label="Password strength" min="0" max="5" value="0"></meter><small id="rules" aria-live="polite">12+ characters, upper and lower case, number and symbol.</small></div>` +
  field(
    "confirm",
    "Confirm password",
    "Type it again",
    "lock-keyhole",
    "password",
    "new-password",
    'maxlength="256"',
  );
const code = () =>
  field(
    "code",
    "Verification code",
    "6-digit code",
    "key-round",
    "text",
    "one-time-code",
    'inputmode="numeric" pattern="[0-9]{6}" maxlength="6"',
  );
const email = () =>
  field(
    "email",
    "Email address",
    "you@example.com",
    "mail",
    "email",
    "email",
    'maxlength="254" autocapitalize="none"',
  );
const join = `New to FogGuardian? <a href="/register">Create Free Account</a>`;
const returning = `Already have an account? <a href="/login">Sign In</a>`;
const rescue =
  "Only verified email addresses can receive a code. If you signed up without email, use your username or contact your administrator.";
const dest = "https://main.d2joak1ogp9890.amplifyapp.com";
const waitKey = "fgResendAfter";
function wait() {
  sessionStorage[waitKey] = String(Date.now() + 60000);
}
function cooldown(button) {
  if (!button?.isConnected) return;
  const s = Math.max(
    0,
    Math.ceil(((+sessionStorage[waitKey] || 0) - Date.now()) / 1000),
  );
  button.disabled = s > 0;
  button.textContent = s ? "Resend in " + s + "s" : "Resend verification code";
  if (s) setTimeout(() => cooldown(button), 1000);
}
function display(page) {
  const p = auth.pending;
  const user = p.username ? "" : username();
  switch (page) {
    case "register":
      return [
        "Start your journey with FogGuardian",
        "Create your free account to save routes, revisit journeys and personalise your experience.",
        "Create Free Account",
        `<div class="pair">${field("fullName", "Full name", "Your name", "user-round", "text", "name", 'maxlength="70"')}${field("username", "Username", "Username", "at-sign", "text", "username", 'maxlength="64" pattern="[a-zA-Z0-9_.]{3,64}" title="Use 3–64 letters, numbers, underscores or periods" autocapitalize="none"')}</div>` +
          email() +
          passwords(true) +
          `<label class="agree"><input type="checkbox" name="terms" required><span>I agree to the <a href="/privacy" target="_blank" rel="noopener">terms and privacy notice</a>.</span></label>`,
        returning,
      ];
    case "verify":
      return [
        p.add ? "Verify your email" : "Verify your account",
        "Enter the code sent to " + mask(p.email) + ".",
        "Verify Account",
        user + code(),
        returning,
        "mail-check",
      ];
    case "forgot-password":
      return [
        "Forgot your password?",
        "Enter your username or verified email to request a recovery code.",
        "Send recovery code",
        username() + `<small>${rescue}</small>`,
        returning,
        "key-round",
      ];
    case "reset-password":
      return [
        "Reset your password",
        "If your account has verified email, check your inbox for a recovery code.",
        "Reset password",
        user + code() + passwords() + `<small>${rescue}</small>`,
        returning,
        "key-round",
      ];
    case "first-login":
      return [
        "Choose your password",
        "Replace the temporary password you received from your administrator.",
        "Set password and sign in",
        passwords(),
        "",
        "shield-check",
      ];
    case "change-password":
      return [
        "Change password",
        "Use a unique password that you do not use elsewhere.",
        "Change password",
        pass(true, "Current password") + passwords(),
        '<a href="/profile">Return to profile</a>',
        "key-round",
      ];
    case "add-email":
      return [
        "Add a verified email",
        "Verify an address for recovery and email sign-in. Your username stays the same.",
        "Send verification code",
        email(),
        '<a href="/profile">Return to profile</a>',
        "mail-plus",
      ];
    default:
      return [
        "Welcome back",
        "Sign in to continue planning your journeys.",
        "Sign In",
        username() +
          pass(true) +
          '<a class="forgot" href="/forgot-password">Forgot Password?</a>',
        join,
      ];
  }
}
export function access(page) {
  if (page === "first-login" && !auth.pending.challenge) {
    go("login", true);
    return;
  }
  const [title, hint, submit, inputs, note, symbol] = display(page);
  const hosted = !!auth.domain;
  const signed = !!auth.token;
  view.innerHTML = `<div class="access-layout">
 <section class="journey-art"><div class="mist"></div><div class="snow"></div>${$(".brand").outerHTML}
 <div class="art-copy"><h2>See Beyond<br>the <em>Fog.</em></h2><p>Plan smarter journeys with visibility forecasts, weather insights and intelligent departure recommendations.</p>
 <ul>${[
   ["cloud-fog", "Route-based visibility forecasts"],
   ["sunrise", "Intelligent departure recommendations"],
   ["route", "Personalised journey planning"],
 ]
   .map(([ic, text]) => `<li>${icon(ic)}${text}</li>`)
   .join("")}</ul></div></section>
 <div class="form-wrap"><div class="auth-card ${page === "register" ? "enrol" : ""}">
 <div class="auth-top"><span>${icon(symbol || "mountain-snow")}</span><a href="/">${icon("arrow-left")} Back to Home</a></div>
 <h1>${title}</h1><p>${esc(hint)}</p>
 <form id="access" method="post" autocomplete="on"><div id="auth-inputs">${inputs}</div>
 <div class="form-error" role="alert">${location.search.includes("expired=1") ? "Your session expired. Sign in again." : ""}</div>
 <button class="btn primary" type="submit">${submit} ${icon("arrow-right")}</button>
 ${["verify", "reset-password"].includes(page) ? '<button id="resend" type="button"></button>' : ""}
 </form><div class="auth-note">${note}</div>
 ${signed ? "" : `<div class="separator">or</div><a href="/plan" class="btn outline guest-link">${icon("compass")} Continue as Guest</a>`}
 <small class="secure">${icon("shield-check")} Secure access with Amazon Cognito</small>
 </div></div></div>`;
  icons();
  const form = $("#access"),
    f = form.elements,
    status = form.querySelector(".form-error"),
    button = form.querySelector(".primary");
  if (!hosted) {
    form.replaceWith(
      Object.assign(document.createElement("a"), {
        className: "btn",
        href: dest + "/" + page,
        textContent: "Open secure account services",
      }),
    );
    return;
  }
  if (f.username && page === "login" && auth.pending.username)
    f.username.value = auth.pending.username;
  form.querySelectorAll(".eye").forEach(
    (b) =>
      (b.onclick = () => {
        const input = b.previousElementSibling,
          reveal = input.type === "password";
        input.type = reveal ? "text" : "password";
        b.setAttribute("aria-pressed", String(reveal));
        b.setAttribute(
          "aria-label",
          reveal ? "Hide password" : "Show password",
        );
        b.innerHTML = icon(reveal ? "eye-off" : "eye");
        icons();
      }),
  );
  form.oninput = () => {
    status.textContent = "";
    if (!f.newPass) return;
    const v = f.newPass.value;
    const score = [
      v.length >= 12,
      /[a-z]/.test(v),
      /[A-Z]/.test(v),
      /[0-9]/.test(v),
      /[^A-Za-z0-9\s]/.test(v),
    ].filter(Boolean).length;
    $("#strength").value = score;
    const valid = score === 5 && !/\s/.test(v);
    f.newPass.setCustomValidity(
      valid
        ? ""
        : "Use 12+ characters with uppercase, lowercase, a number and a symbol, without spaces.",
    );
    f.confirm.setCustomValidity(
      f.confirm.value === v ? "" : "The passwords must match.",
    );
    $("#rules").textContent = valid
      ? f.confirm.value && f.confirm.value !== v
        ? "The passwords must match."
        : "Password meets all requirements."
      : "Use 12+ characters, upper and lower case, a number and a symbol. No spaces.";
  };
  const done = (title, msg, link = "login") => {
    if (!form.isConnected) return;
    $(".auth-card").innerHTML =
      `<div class="success-mark">${icon("check")}</div><h1>${title}</h1><p>${msg}</p><a class="btn" href="/${link}">${link === "login" ? "Return to Sign In" : "Return to profile"}</a>`;
    icons();
  };
  async function signedIn(data) {
    if (!form.isConnected) return;
    await establish(data.AuthenticationResult);
    state.journey = null;
    state.trip = null;
    state.messages = [];
    state.explanation = null;
    const target = auth.target || "overview";
    auth.target = "";
    try {
      const prefs = await api("profile");
      if (prefs.language) state.lang = localStorage.lang = prefs.language;
    } catch {
      toast("Preferences unavailable. You can update them in Profile.");
    }
    if (form.isConnected) go(target, true);
  }
  const report = (e) => {
    status.textContent = e.message;
    if (e.code === "UserNotConfirmedException")
      status.append(
        Object.assign(document.createElement("a"), {
          href: "/verify",
          textContent: " Enter a verification code",
        }),
      );
  };
  const resend = $("#resend");
  if (resend) {
    cooldown(resend);
    resend.onclick = async () => {
      if (f.username && !f.username.reportValidity()) return;
      resend.disabled = true;
      try {
        if (auth.pending.add)
          await asUser("GetUserAttributeVerificationCode", {
            AttributeName: "email",
          });
        else
          await asClient(
            page === "verify" ? "ResendConfirmationCode" : "ForgotPassword",
            { Username: auth.pending.username || f.username.value.trim() },
          );
        status.textContent = "Check your inbox if an email is available.";
      } catch (e) {
        report(e);
      } finally {
        wait();
        cooldown(resend);
      }
    };
  }
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    button.classList.add("sending");
    status.textContent = "";
    const p = auth.pending,
      Username = f.username?.value.trim() || p.username;
    try {
      if (page === "login") {
        auth.pending = { username: Username };
        const result = await asClient("InitiateAuth", {
          AuthFlow: "USER_PASSWORD_AUTH",
          AuthParameters: { USERNAME: Username, PASSWORD: f.password.value },
        });
        if (!form.isConnected) return;
        if (result.ChallengeName === "NEW_PASSWORD_REQUIRED") {
          auth.pending = {
            username: result.ChallengeParameters?.USER_ID_FOR_SRP || Username,
            challenge: result.Session,
          };
          go("first-login");
          return;
        }
        await signedIn(result);
      } else if (page === "first-login") {
        await signedIn(
          await asClient("RespondToAuthChallenge", {
            ChallengeName: "NEW_PASSWORD_REQUIRED",
            Session: p.challenge,
            ChallengeResponses: {
              USERNAME: Username,
              NEW_PASSWORD: f.newPass.value,
            },
          }),
        );
      } else if (page === "register") {
        const address = f.email.value.trim();
        const r = await asClient("SignUp", {
          Username,
          Password: f.newPass.value,
          UserAttributes: [
            { Name: "email", Value: address },
            { Name: "name", Value: f.fullName.value.trim() },
          ],
        });
        if (!form.isConnected) return;
        auth.pending = { username: Username, email: address };
        wait();
        if (r.UserConfirmed) done("Account created", "You can now sign in.");
        else go("verify");
      } else if (page === "verify") {
        if (p.add) {
          await asUser("VerifyUserAttribute", {
            AttributeName: "email",
            Code: f.code.value,
          });
          await userInfo();
          auth.pending = {};
          done(
            "Email verified",
            "Your address is ready for account recovery.",
            "profile",
          );
        } else {
          await asClient("ConfirmSignUp", {
            Username,
            ConfirmationCode: f.code.value,
            ForceAliasCreation: false,
          });
          auth.pending = { username: Username };
          done(
            "Account verified",
            "Your account is ready. Sign in to save your journeys.",
          );
        }
      } else if (page === "forgot-password") {
        try {
          await asClient("ForgotPassword", { Username });
        } catch (err) {
          if (
            ![
              "InvalidParameterException",
              "UserNotFoundException",
              "NotAuthorizedException",
            ].includes(err.code)
          )
            throw err;
        }
        if (form.isConnected) {
          auth.pending = { username: Username };
          wait();
          go("reset-password");
        }
      } else if (page === "reset-password") {
        await asClient("ConfirmForgotPassword", {
          Username,
          ConfirmationCode: f.code.value,
          Password: f.newPass.value,
        });
        auth.pending = { username: Username };
        done(
          "Password updated",
          "Use your new password the next time you sign in.",
        );
      } else if (page === "change-password") {
        await asUser("ChangePassword", {
          PreviousPassword: f.password.value,
          ProposedPassword: f.newPass.value,
        });
        done("Password changed", "Your new password is ready.", "profile");
      } else if (page === "add-email") {
        const address = f.email.value.trim();
        await asUser("UpdateUserAttributes", {
          UserAttributes: [{ Name: "email", Value: address }],
        });
        if (form.isConnected) {
          auth.pending = {
            username: auth.user.username,
            email: address,
            add: true,
          };
          wait();
          go("verify");
        }
      }
    } catch (err) {
      report(err);
    } finally {
      button.disabled = false;
      button.classList.remove("sending");
    }
  };
}
