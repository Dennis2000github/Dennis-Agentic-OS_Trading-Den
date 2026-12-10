/* Tests for the COSMOS Ads division Product Craft block module.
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

ok("module exports the division-block API", () => {
  for (const key of ["init", "divisionBlock", "refresh", "activeCount",
    "startPolling", "stopPolling"]) {
    assert.strictEqual(typeof CosmosAdsCraft[key], "function", key + " missing");
  }
});

ok("divisionBlock returns the open config-panel markup", () => {
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(html.includes('id="cosmos-craft-panel"'), "panel root missing");
  assert.ok(html.includes("cosmos-config-head"), "must match the config-panel chrome it replaces");
  assert.ok(!html.includes("<details"), "panel must be open, not collapsed");
  assert.ok(html.includes("cosmos-craft-links"), "link input missing");
  assert.ok(html.includes("cosmos-craft-direction"), "3-level creative-direction dropdown missing");
  assert.ok(html.includes("cosmos-craft-format-search"), "format search missing");
  assert.ok(html.includes("data-adsflow-mode="), "subject mode toggle missing");
  assert.ok(html.includes("cosmos-craft-character"), "character dropdown missing");
  assert.ok(html.includes("cosmos-craft-upload-char"), "character upload missing");
  assert.ok(html.includes('data-adsflow-open="formats"'), "formats library entry missing");
  assert.ok(html.includes('data-adsflow-open="storage"'), "storage entry missing");
  assert.ok(html.includes("cosmos-craft-char-file"), "hidden file input missing");
  // character/subject controls must sit BELOW the input box, before the queue
  const inputAt = html.indexOf("cosmos-craft-links");
  const charRowAt = html.indexOf("cosmos-craft-charrow");
  const queueAt = html.indexOf("cosmos-craft-queue\"");
  assert.ok(inputAt !== -1 && charRowAt > inputAt && charRowAt < queueAt, "character row must be between input and queue");
  assert.ok(!html.includes("Start Video Production"), "production must only exist in modals");
});

ok("divisionBlock states craft never auto-produces video", () => {
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(html.includes("Craft never starts video production"), "rule must be visible");
});

ok("refresh/activeCount without DOM are safe no-ops", () => {
  CosmosAdsCraft.refresh();
  assert.strictEqual(CosmosAdsCraft.activeCount(), 0);
});

ok("polling timers start and stop cleanly", () => {
  CosmosAdsCraft.startPolling();
  CosmosAdsCraft.startPolling(); // idempotent
  CosmosAdsCraft.stopPolling();
  CosmosAdsCraft.stopPolling(); // idempotent
});
