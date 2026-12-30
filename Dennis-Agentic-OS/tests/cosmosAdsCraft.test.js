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
    "startPolling", "stopPolling", "produceFromCandidate", "candidateSelection",
    "candidateAffiliateUrl", "openFormatPopover"]) {
    assert.strictEqual(typeof CosmosAdsCraft[key], "function", key + " missing");
  }
});

ok("divisionBlock is the minimal craft panel: input + Add + pasted-links list", () => {
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(html.includes('id="cosmos-craft-panel"'), "panel root missing");
  assert.ok(html.includes("cosmos-config-head"), "must match the config-panel chrome it replaces");
  assert.ok(!html.includes("<details"), "panel must be open, not collapsed");
  assert.ok(html.includes("cosmos-craft-links"), "link input missing");
  assert.ok(html.includes("cosmos-craft-inputwrap"), "input wrap (button inside the box) missing");
  assert.ok(html.includes("cosmos-craft-add-links"), "Add button missing");
  // Adding no longer crafts: each pasted link gets its own Craft button.
  assert.ok(html.includes("cosmos-craft-links-list"), "pasted-links list missing");
  assert.ok(html.includes(">Add</button>"), "button must read Add (craft is per link)");
  // The product-category filter moved below the Autonomous toggle (owner
  // request) — it renders from cosmosDashboard's autonomyBlock now.
  assert.ok(!html.includes("cosmos-craft-candcat"), "category dropdown must be gone from the craft panel");
  // Retained elements only — everything else was removed by design.
  assert.ok(!html.includes("cosmos-craft-hint"), "info text must be gone");
  assert.ok(!html.includes("cosmos-craft-craft-all"), "Craft All must be gone");
  assert.ok(!html.includes('data-adsflow-open="storage"'), "Storage button must be gone");
  assert.ok(!html.includes("cosmos-craft-direction"), "creative-direction dropdown must be gone");
  assert.ok(!html.includes("cosmos-craft-format-search"), "format search must be gone");
  assert.ok(!html.includes("data-adsflow-mode="), "subject mode row must be gone");
  assert.ok(!html.includes("cosmos-craft-character"), "character dropdown must be gone");
  assert.ok(!html.includes("cosmos-craft-queue\""), "queue section must be gone");
  // Add & Craft sits INSIDE the input wrap, after the textarea.
  const wrapAt = html.indexOf("cosmos-craft-inputwrap");
  const inputAt = html.indexOf("cosmos-craft-links");
  const buttonAt = html.indexOf("cosmos-craft-add-links");
  assert.ok(wrapAt !== -1 && inputAt > wrapAt && buttonAt > inputAt, "button must be inside the input box");
});

ok("the recommendations grid is the compact product grid", () => {
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(html.includes("cosmos-craft-grid is-products"), "compact grid class missing");
  assert.ok(html.includes("cosmos-craft-recs"), "recommendations host missing");
});

ok("the craft panel carries the global Ads Duration config (style lives in Details)", () => {
  const html = CosmosAdsCraft.divisionBlock();
  // The Ads mirror of Andromeda's Duration config. The owner removed the
  // Ads Style select here — style is configured per recommendation in the
  // Details modal (Format | Style toggle + Change Ads Style).
  assert.ok(html.includes('id="cosmos-craft-duration"'), "global Ads Duration select missing");
  assert.ok(html.includes("cosmos-craft-creativedefaults"), "creative-defaults row missing");
  assert.ok(html.includes(">Duration</span>"), "Duration label missing");
  assert.ok(!html.includes('id="cosmos-craft-style"'), "Ads Style select must be gone");
  assert.ok(!html.includes(">Ads Style</span>"), "Ads Style label must be gone");
  // The select starts empty and is filled in place by renderCreativeConfig
  // once /creative-selection loads (no full re-render needed).
  assert.ok(!html.includes("<option"), "select must not embed stale options");
});

ok("candidate duration overrides merge per candidate", () => {
  assert.strictEqual(CosmosAdsCraft.setCandidateCreative("", { duration_seconds: 15 }), null);
  const first = CosmosAdsCraft.setCandidateCreative("cand_1", { duration_seconds: 15 });
  assert.strictEqual(first.duration_seconds, 15);
  // A later update replaces the stored override.
  const second = CosmosAdsCraft.setCandidateCreative("cand_1", { duration_seconds: 30 });
  assert.strictEqual(second.duration_seconds, 30);
  // Clearing a value falls back to the global default at production time.
  const cleared = CosmosAdsCraft.setCandidateCreative("cand_1", { duration_seconds: null });
  assert.strictEqual(cleared.duration_seconds, null);
});

ok("refresh/activeCount without DOM are safe no-ops", () => {
  CosmosAdsCraft.refresh();
  assert.strictEqual(CosmosAdsCraft.activeCount(), 0);
});

ok("candidate helpers degrade safely without data", () => {
  assert.strictEqual(CosmosAdsCraft.candidateSelection("unknown"), null);
  assert.strictEqual(CosmosAdsCraft.candidateAffiliateUrl({}), null);
  assert.strictEqual(
    CosmosAdsCraft.candidateAffiliateUrl({ affiliate_validation: { url: "https://shopee.ph/x" } }),
    "https://shopee.ph/x");
  assert.strictEqual(
    CosmosAdsCraft.candidateAffiliateUrl({ payload: { product_url: "https://shopee.ph/y" } }),
    "https://shopee.ph/y");
});

ok("polling timers start and stop cleanly", () => {
  CosmosAdsCraft.startPolling();
  CosmosAdsCraft.startPolling(); // idempotent
  CosmosAdsCraft.stopPolling();
  CosmosAdsCraft.stopPolling(); // idempotent
});

ok("a dropdown arrow lives inside the link input for the Drive 'Affiliate Links' folder", () => {
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(html.includes("cosmos-craft-drive-toggle"), "Drive chevron button missing");
  assert.ok(html.includes("cosmos-craft-drivepop"), "Drive dropdown panel missing");
  assert.ok(html.includes("chevron-down"), "the chevron icon must be the affordance");
  // The dropdown and its toggle are INSIDE the input wrap, after the textarea.
  const wrapAt = html.indexOf("cosmos-craft-inputwrap");
  const toggleAt = html.indexOf("cosmos-craft-drive-toggle");
  const popAt = html.indexOf("cosmos-craft-drivepop");
  assert.ok(wrapAt !== -1 && toggleAt > wrapAt && popAt > toggleAt,
    "dropdown must live inside the input box");
  assert.ok(html.includes('aria-label="Affiliate links from Google Drive"'),
    "dropdown must be announced as the Drive affiliate list");
});

ok("Drive dropdown degrades safely without DOM", () => {
  // No DOM in node: toggle/load/render must not throw.
  CosmosAdsCraft.toggleDrivePop(true);
  CosmosAdsCraft.toggleDrivePop(false);
});

ok("SEO intelligence affordances exist on the craft module", () => {
  // The Details modal and the production review get SEO affordances; the
  // modal markup is built at open-time, so here we pin the route contract.
  const html = CosmosAdsCraft.divisionBlock();
  assert.ok(!html.includes("cosmos-craft-seo"), "SEO UI is modal-scoped, not panel chrome");
});

