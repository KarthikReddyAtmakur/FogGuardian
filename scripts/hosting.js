import { writeFileSync } from "node:fs";
const { FG_API: api, FG_DOMAIN: domain, FG_CLIENT: client } = process.env;
if (
  !/^https:\/\/[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com$/.test(api) ||
  !/^https:\/\/[a-z0-9-]+\.auth\.us-east-1\.amazoncognito\.com$/.test(domain) ||
  !/^[a-z0-9]{12,64}$/.test(client)
)
  throw Error("Review stack outputs first");
writeFileSync(
  "frontend/js/config.js",
  "export const deployment=" +
    JSON.stringify({ api, domain, client, selfSignup: true }),
);
