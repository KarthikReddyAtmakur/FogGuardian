import { spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
export default async function setup() {
  const child = spawn(
    process.platform === "win32"
      ? ".venv/Scripts/python.exe"
      : ".venv/bin/python",
    ["-m", "scripts.local"],
    {
      env: { ...process.env, DEMO_ONLY: "1", FG_DB: "browser-test.db" },
      stdio: ["ignore", "pipe", "inherit"],
    },
  );
  const urls = [];
  for await (const line of createInterface({ input: child.stdout })) {
    const match = line.match(/http:\/\/127\.0\.0\.1:\d+/);
    if (match) urls.push(match[0]);
    if (urls.length === 2) break;
  }
  const stop = async () => {
    if (child.exitCode === null && child.signalCode === null) {
      const done = once(child, "exit");
      child.kill("SIGTERM");
      await done;
    }
  };
  try {
    if (urls.length !== 2 || urls[0] === urls[1])
      throw Error("Expected two different ports");
    process.env.FG_BROWSER_URL = urls[0];
    process.env.FG_API_URL = urls[1];
    for (const url of [urls[0], urls[1] + "/api/v1/health"]) {
      const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
      if (!res.ok) throw Error("Server did not become ready");
    }
    console.log("Test services", ...urls);
    return stop;
  } catch (error) {
    await stop();
    throw error;
  }
}
