import { deployment } from "./config.js";

// Authentication secrets and first-login challenges exist only in this tab's memory.
export const auth = {
  ...deployment,
  token: null,
  user: null,
  pending: {},
  target: "",
};
export const guest = () => !!auth.domain && !auth.token;
let timer, refresh;
const cognito = "https://cognito-idp.us-east-1.amazonaws.com/";
export async function identity(operation, args) {
  if (!auth.domain || !auth.client)
    throw Error("Use the hosted website for account services.");
  let response;
  try {
    response = await fetch(cognito, {
      method: "POST",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      headers: {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": "AWSCognitoIdentityProviderService." + operation,
      },
      signal: AbortSignal.timeout(16000),
      body: JSON.stringify(args),
    });
  } catch {
    throw Error(
      "Could not reach account services. Check your connection and retry.",
    );
  }
  const data = await response.json().catch(() => null);
  if (!data) throw Error("Account services are temporarily unavailable.");
  if (!response.ok) {
    const code = String(data.__type || "")
      .split("#")
      .pop();
    const messages = {
      CodeMismatchException:
        "That code did not match. Check the digits and try again.",
      ExpiredCodeException: "This code has expired. Request a new code.",
      InvalidPasswordException:
        "Choose a stronger password that meets all four requirements.",
      PasswordHistoryPolicyViolationException: "Select a different password.",
      TooManyRequestsException:
        "Too many attempts. Wait a few minutes before retrying.",
      TooManyFailedAttemptsException:
        "Too many attempts. Please wait before trying again.",
      LimitExceededException:
        "The request limit was reached. Please try again later.",
      CodeDeliveryFailureException:
        "Email delivery is unavailable. Please try again later.",
      UsernameExistsException:
        "Registration could not finish. Try another username or sign in.",
      AliasExistsException:
        "This address could not be verified. Try signing in or use a different address.",
      UserNotConfirmedException: "Verify your account before signing in.",
      PasswordResetRequiredException: "Reset your password before continuing.",
    };
    const e = Error(
      messages[code] ||
        (operation === "InitiateAuth"
          ? "Check your username or verified email and password."
          : "Unable to complete this request. Check your details or try again later."),
    );
    e.code = code;
    throw e;
  }
  return data;
}
export const asClient = (name, data) =>
  identity(name, { ClientId: auth.client, ...data });
export const asUser = (name, data = {}) =>
  identity(name, { AccessToken: auth.token, ...data });
export async function userInfo() {
  const info = await asUser("GetUser");
  const attrs = Object.fromEntries(
    info.UserAttributes.map((a) => [a.Name, a.Value]),
  );
  auth.user = {
    username: info.Username,
    name: attrs.name || info.Username,
    email: attrs.email,
    verified: attrs.email_verified === "true",
  };
  return auth.user;
}
export function endSession(expired = false) {
  clearTimeout(timer);
  auth.token = null;
  auth.user = null;
  auth.pending = {};
  refresh = null;
  sessionStorage.removeItem("live");
  sessionStorage.removeItem("demo");
  if (expired) location.replace("/login?expired=1");
}
export async function establish(result) {
  if (!result?.AccessToken || !result.ExpiresIn)
    throw Error("This sign-in method needs additional verification.");
  auth.token = result.AccessToken;
  refresh = result.RefreshToken;
  try {
    await userInfo();
  } catch (e) {
    endSession();
    throw e;
  }
  auth.pending = {};
  clearTimeout(timer);
  auth.until = Date.now() + result.ExpiresIn * 1000;
  timer = setTimeout(() => endSession(true), result.ExpiresIn * 1000);
}
export async function logout() {
  const token = refresh;
  endSession();
  if (token) await asClient("RevokeToken", { Token: token }).catch(() => {});
  location.replace("/");
}
export async function exchange() {
  // Accept an already-started hosted PKCE flow during the migration.
  const q = new URLSearchParams(location.search);
  if (!auth.domain || !q.has("code")) return;
  const { state, verifier } = JSON.parse(sessionStorage.pkce || "{}");
  delete sessionStorage.pkce;
  history.replaceState(null, "", "/");
  if (!state || state !== q.get("state")) throw Error("Sign-in state mismatch");
  const r = await fetch(auth.domain + "/oauth2/token", {
    method: "POST",
    body: new URLSearchParams({
      client_id: auth.client,
      grant_type: "authorization_code",
      code: q.get("code"),
      redirect_uri: location.origin + "/",
      code_verifier: verifier,
    }),
  });
  if (!r.ok) throw Error("Sign-in failed");
  const data = await r.json();
  // Hosted OAuth sessions may have only openid/email scopes. The API still checks JWT.
  auth.token = data.access_token;
  refresh = data.refresh_token;
  auth.user = { name: "Traveller", username: "" };
  auth.until = Date.now() + data.expires_in * 1000;
  timer = setTimeout(() => endSession(true), data.expires_in * 1000);
  history.replaceState(null, "", "/plan");
}
