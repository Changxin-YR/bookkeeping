import type { CapacitorConfig } from "@capacitor/cli";

// Debug APKs may talk to an HTTP emulator/LAN server.  The production build
// never sets this flag, so release assets remain HTTPS-only.
const allowCleartext = process.env.CAPACITOR_CLEARTEXT === "true";

const config: CapacitorConfig = {
  appId: "com.selfhost.bookkeeping",
  appName: "极简记账",
  webDir: "dist",
  server: {
    androidScheme: allowCleartext ? "http" : "https",
    cleartext: allowCleartext,
  },
  plugins: {
    Keyboard: {
      resize: "body",
      resizeOnFullScreen: true,
    },
    StatusBar: {
      overlaysWebView: false,
      style: "LIGHT",
      backgroundColor: "#FFFFFF",
    },
  },
};

export default config;
