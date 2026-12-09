/*
 * Node test for js/studioShopee.js pure helpers.
 * Run with:  node tests/studioShopee.test.js
 *
 * The module is UI-adjacent but exports its normalization/status helpers so
 * the Shopee → Ads Studio mapping is verified without a browser or network.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const Shopee = require("../js/studioShopee.js");

const INDEX = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
function hasAll(ids) {
  return ids.every((id) => INDEX.indexOf('id="' + id + '"') !== -1);
}

let passed = 0;
function ok(name, fn) {
  try {
    fn();
    passed++;
    console.log("  ok - " + name);
  } catch (err) {
    console.error("  FAIL - " + name);
    console.error("    " + err.message);
    process.exitCode = 1;
  }
}

ok("normalizes a productOfferV2 offer into a Step 2 card", () => {
  const item = Shopee.normalizeRecord({
    id: "shp_offer_1",
    normalized: {
      item_id: 101,
      shop_id: 202,
      product_name: "Trail Running Shoes",
      image_url: "https://down-ph.img.susercontent.com/file/abc",
      price_min: "199.50",
      price_max: "299",
      sales: 1240,
      rating_star: 4.8,
      commission_rate: 0.25,
      offer_link: "https://s.shopee.ph/abc"
    }
  });
  assert.strictEqual(item.id, "shp_offer_1");
  assert.strictEqual(item.name, "Trail Running Shoes");
  assert.strictEqual(item.image, "https://down-ph.img.susercontent.com/file/abc");
  assert.strictEqual(item.priceMin, "199.50");
  assert.strictEqual(item.sales, 1240);
  assert.strictEqual(item.commission, 0.25);
  assert.strictEqual(item.link, "https://s.shopee.ph/abc");
});

ok("recovers name and image from a feed record's raw_columns string", () => {
  const item = Shopee.normalizeRecord({
    id: "shp_feed_1",
    normalized: { item_id: 1, shop_id: 2 },
    raw_columns: JSON.stringify({
      name: "Cotton Overshirt",
      imageLink: "https://cf.shopee.ph/file/overshirt.png"
    })
  });
  assert.strictEqual(item.name, "Cotton Overshirt");
  assert.strictEqual(item.image, "https://cf.shopee.ph/file/overshirt.png");
});

ok("rejects non-http image values", () => {
  const item = Shopee.normalizeRecord({
    id: "x",
    normalized: { product_name: "Bad", image_url: "javascript:alert(1)" }
  });
  assert.strictEqual(item.image, "");
});

ok("finds a nested image URL without trusting arbitrary strings", () => {
  assert.strictEqual(
    Shopee.findImage({ media: { thumbnail: "https://example.com/t.jpg" } }),
    "https://example.com/t.jpg"
  );
  assert.strictEqual(Shopee.findImage({ media: { thumbnail: "/local.jpg" } }), "");
});

ok("formats price ranges, single values and empty prices", () => {
  assert.strictEqual(Shopee.formatPrice({ priceMin: 100, priceMax: 250 }), "100 – 250");
  assert.strictEqual(Shopee.formatPrice({ priceMin: 250, priceMax: 250 }), "250");
  assert.strictEqual(Shopee.formatPrice({}), "");
});

ok("derives connection status from the shared router payload", () => {
  const empty = Shopee.statusInfo({ credentials: { configured: false, source: "none" } });
  assert.strictEqual(empty.configured, false);
  assert.strictEqual(empty.label, "not configured");

  const saved = Shopee.statusInfo({
    credentials: { configured: true, source: "store" },
    endpoint: "https://open-api.affiliate.shopee.ph/graphql",
    self_test: { match: false }
  });
  assert.strictEqual(saved.configured, true);
  assert.strictEqual(saved.source, "store");
  assert.strictEqual(saved.selfTestMatch, false);
});

ok("maps missing credentials to an actionable message", () => {
  const err = new Error("not configured");
  err.code = "not_configured";
  assert.ok(Shopee.friendlyError(err).includes("Provider Setup"));
});

ok("index.html mounts the Shopee Provider Setup card", () => {
  assert.ok(hasAll([
    "studio-shopee-card",
    "studio-shopee-state",
    "studio-shopee-detail",
    "studio-shopee-app-id",
    "studio-shopee-secret",
    "studio-shopee-endpoint",
    "studio-shopee-save",
    "studio-shopee-refresh",
    "studio-shopee-open-products",
    "studio-shopee-message",
    "studio-shopee-catalog"
  ]));
  const secret = INDEX.match(/<input id="studio-shopee-secret"[^>]*>/);
  assert.ok(secret, "secret input is present");
  assert.ok(/type="password"/.test(secret[0]), "secret is masked");
  assert.ok(!/\svalue=/.test(secret[0]), "secret is never seeded with a value");
});

ok("index.html mounts the Step 2 Shopee import panel beside the existing uploaders", () => {
  assert.ok(hasAll([
    "shopee-import",
    "shopee-import-state",
    "shopee-import-query",
    "shopee-import-search",
    "shopee-import-open-setup",
    "shopee-import-message",
    "shopee-import-results",
    "fashion-product-drop",
    "fashion-product-file",
    "fashion-product-prompt",
    "fashion-product-generate",
    "product-preset-grid"
  ]));
  assert.ok(INDEX.indexOf("js/studioShopee.js") !== -1, "the connector module is loaded");
});

console.log("\n" + passed + " checks passed");
