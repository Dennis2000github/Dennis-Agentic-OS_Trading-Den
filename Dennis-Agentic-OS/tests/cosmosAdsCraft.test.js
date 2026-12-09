/* Tests for the COSMOS Ads division Product Craft module.
   Node-runnable via the UMD factory: no DOM is present, so every call must
   degrade to a safe no-op. Run: node tests/cosmosAdsCraft.test.js */
const assert = require("assert");
const CosmosAdsCraft = require("../js/cosmosAdsCraft.js");

const ok = (name, fn) => {
  try {
    fn();
    console.log("  ok - " + name);
  } catch (err) {
    console.error("  FAIL - " + name + ": " + err.message);
    process.exitCode = 1;
  }
};

ok("module exports the CosmosGenesis-style API", () => {
  for (const key of ["init", "render", "refresh", "setTab", "activeCount",
    "startPolling", "stopPolling"]) {
    assert.strictEqual(typeof CosmosAdsCraft[key], "function", key + " missing");
  }
});

ok("render/refresh/setTab without DOM are safe no-ops", () => {
  CosmosAdsCraft.render(null);
  CosmosAdsCraft.render("cosmos-agent");
  CosmosAdsCraft.refresh();
  CosmosAdsCraft.setTab("products");
  CosmosAdsCraft.setTab("does-not-exist");
});

ok("activeCount reports zero with no queue state", () => {
  assert.strictEqual(CosmosAdsCraft.activeCount(), 0);
});

ok("polling timers start and stop cleanly", () => {
  CosmosAdsCraft.startPolling();
  CosmosAdsCraft.startPolling(); // idempotent
  CosmosAdsCraft.stopPolling();
  CosmosAdsCraft.stopPolling(); // idempotent
});
