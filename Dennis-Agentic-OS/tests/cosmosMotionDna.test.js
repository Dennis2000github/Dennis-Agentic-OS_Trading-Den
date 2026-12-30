/* Tests for the MOTION DNA reconstruction overlay module.
   Node-runnable via the UMD factory: no DOM is present, so every call must
   degrade to a safe no-op. Run: node tests/cosmosMotionDna.test.js */
const assert = require("assert");
const CosmosMotionDna = require("../js/cosmosMotionDna.js");

const ok = (name, fn) => {
  try {
    fn();
    console.log("  ok - " + name);
  } catch (err) {
    console.error("  FAIL - " + name + ": " + err.message);
    process.exitCode = 1;
  }
};

ok("module exports the workflow API", () => {
  for (const key of ["init", "open", "close"]) {
    assert.strictEqual(typeof CosmosMotionDna[key], "function", key + " missing");
  }
});

ok("init is idempotent (double init does not throw)", () => {
  CosmosMotionDna.init();
  CosmosMotionDna.init();
});

ok("open/close degrade safely without DOM", () => {
  CosmosMotionDna.open("rec_x");
  CosmosMotionDna.close();
});

ok("the recommendation modal exposes the Motion DNA entry", () => {
  const source = require("fs").readFileSync(
    require("path").join(__dirname, "..", "js", "cosmosAdsCraft.js"), "utf8");
  assert.ok(source.includes("data-mdna-open"),
    "the Details modal must carry a data-mdna-open entry button");
});

ok("the overlay talks only to the motion workflow API", () => {
  const source = require("fs").readFileSync(
    require("path").join(__dirname, "..", "js", "cosmosMotionDna.js"), "utf8");
  assert.ok(source.includes('"/api/studio/ads" + path'), "must use the Ads API base");
  assert.ok(source.includes("/motion"), "must hit the motion routes");
  // No second production system: production goes through the workflow API.
  assert.ok(source.includes('"/motion/" + S.project.id + "/production"'),
    "production must go through the motion workflow endpoint");
});
