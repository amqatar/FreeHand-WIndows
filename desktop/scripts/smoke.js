// `npm run smoke` on every OS: npm runs scripts through cmd.exe on Windows, which cannot set VAR=1 inline.
const { spawnSync } = require("node:child_process");
const electron = require("electron");
const run = spawnSync(electron, ["."], { stdio: "inherit", env: { ...process.env, FREEHAND_DESKTOP_SMOKE: "1" } });
process.exit(run.status === null ? 1 : run.status);
