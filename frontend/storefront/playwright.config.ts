import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:4180";
export default defineConfig({
  testDir: "./tests",
  testMatch: "**/*.spec.ts",
  use: {baseURL, channel: "chrome"},
  webServer: {
    command: "npm run preview:local", url: baseURL,
    env: {
      PORT: "4180", ORFATE_PREVIEW_BAG_ENABLED:"true",
      ORFATE_PREVIEW_CHECKOUT_ENABLED:"true", ORFATE_PREVIEW_ORDERS_ENABLED:"true",
      ORFATE_PREVIEW_HOLDINGS_ENABLED:"true", ORFATE_PREVIEW_AFTERSALES_ENABLED:"true",
      ORFATE_PREVIEW_ELEMENT_EMAIL_ENABLED:"true",
    },
  },
});
