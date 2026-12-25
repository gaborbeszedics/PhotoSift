/**
 * Cross-platform launcher for the E2E demo backend (tests/e2e/serve_demo.py).
 *
 * Resolves a Python interpreter — ``SPMANAGER_PYTHON`` if set, otherwise
 * ``python`` on Windows and ``python3`` elsewhere — and starts the server.
 * Used by web/playwright.config.ts as one of the webServer entries.
 */

import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "..", "..");
const script = path.join(repoRoot, "tests", "e2e", "serve_demo.py");
const srcDir = path.join(repoRoot, "src");
const python =
  process.env.SPMANAGER_PYTHON ?? (process.platform === "win32" ? "python" : "python3");

// Make the package importable even without an editable install.
const env = { ...process.env };
env.PYTHONPATH = env.PYTHONPATH ? `${srcDir}${path.delimiter}${env.PYTHONPATH}` : srcDir;

const child = spawn(python, [script], { stdio: "inherit", env });
child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exit(code ?? 0);
});