/* Tests for the Product Craft (Ads Flow) frontend module.
   Node-runnable via the UMD factory: no DOM is present, so every call must
   degrade to a safe no-op. Run: node tests/studioAdsFlow.test.js */
const assert = require("assert");
const StudioAdsFlow = require("../js/studioAdsFlow.js");

const ok = (name, fn) => {
  try {
    fn();
    console.log("  ok - " + name);
  } catch (err) {
    console.error("  FAIL - " + name + ": " + err.message);
    process.exitCode = 1;
  }
};

ok("module exports the workspace-facing API", () => {
  for (const key of ["init", "show", "refresh", "setTab", "startPolling", "stopPolling"]) {
    assert.strictEqual(typeof StudioAdsFlow[key], "function", key + " missing");
  }
});

ok("setTab without DOM is a safe no-op", () => {
  StudioAdsFlow.setTab("products");
  StudioAdsFlow.setTab("does-not-exist");
});

ok("show/refresh without DOM are safe no-ops", () => {
  StudioAdsFlow.show();
  StudioAdsFlow.refresh();
});

ok("polling timers start and stop cleanly", () => {
  StudioAdsFlow.startPolling();
  StudioAdsFlow.startPolling(); // idempotent
  StudioAdsFlow.stopPolling();
  StudioAdsFlow.stopPolling(); // idempotent
});
