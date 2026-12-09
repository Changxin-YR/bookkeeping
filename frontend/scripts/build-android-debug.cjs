/**
 * Build the web assets for a local Android debug APK.
 *
 * Debug builds need HTTP access to the emulator host (10.0.2.2) or a LAN
 * server.  Production builds stay HTTPS-only.  This script deliberately sets
 * the two build-time switches, builds the web assets, and synchronizes the
 * Capacitor Android project.
 *
 * Usage: npm run build:android:debug
 * Then:  cd android && ./gradlew assembleDebug
 */
const { spawnSync } = require("node:child_process");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const env = {
  ...process.env,
  VITE_ALLOW_CLEARTEXT_HTTP: "true",
  CAPACITOR_CLEARTEXT: "true",
};

function run(command, args) {
  const result = spawnSync(command, args, { cwd: root, env, stdio: "inherit" });
  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}

run(process.execPath, [path.join(root, "node_modules", "vite", "bin", "vite.js"), "build"]);
run(process.execPath, [path.join(root, "node_modules", "@capacitor", "cli", "bin", "capacitor"), "sync", "android"]);
