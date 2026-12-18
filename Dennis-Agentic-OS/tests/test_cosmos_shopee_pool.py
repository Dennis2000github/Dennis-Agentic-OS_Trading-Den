"""Tests for the Shopee real-product pool that grounds COSMOS Ads discovery.

The pool must never fabricate: the Affiliate API path normalizes real offer
nodes, the Chrome path parses the SPA's own search payload (or rendered
anchors), and when every source fails the pool is EMPTY with honest notes.
The engine injects the pool as the only permitted product-URL source.

Run:  python3 -m pytest tests/test_cosmos_shopee_pool.py -q
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import (  # noqa: E402
    cosmos_engine,
    cosmos_shopee_pool,
)


SNAPSHOT = {
    "template": {
        "id": "womens-apparel",
        "name": "Women's Apparel",
        "product_category": "Women's fashion and apparel",
        "product_interests": ["Dresses", "Casual outfits", "Office wear",
                              "Fashion accessories", "Seasonal apparel"],
    }
}


class KeywordTests(unittest.TestCase):
    def test_keywords_come_from_product_interests(self):
        keywords = cosmos_shopee_pool.keywords_from_snapshot(SNAPSHOT)
        self.assertEqual(keywords, ["Dresses", "Casual outfits", "Office wear"])

    def test_category_fallback_when_no_interests(self):
        snapshot = {"template": {"product_category": "Beauty and skincare"}}
        self.assertEqual(cosmos_shopee_pool.keywords_from_snapshot(snapshot),
                         ["Beauty and skincare"])

    def test_empty_when_template_has_neither(self):
        self.assertEqual(cosmos_shopee_pool.keywords_from_snapshot({}), [])


class AffiliateApiSourceTests(unittest.TestCase):
    def test_offers_normalize_into_pool_items(self):
        offers = [{
            "normalized": {
                "item_id": 111, "shop_id": 222, "product_name": "Floral midi dress",
                "price_min": 19900000, "price_max": 24900000,  # centavos-ish units
                "rating_star": 4.8, "sales": 1200,
                "commission_rate": 5.5,
                "image_url": "https://cf.shopee.ph/file/abc",
                "product_link": "https://shopee.ph/Floral-midi-dress-i.222.111",
                "offer_link": None,
            },
        }]
        with mock.patch("backend.integrations.shopee.products.search", return_value=offers):
            items, notes = cosmos_shopee_pool._items_from_api(["Dresses"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "Floral midi dress")
        self.assertEqual(items[0]["product_url"], "https://shopee.ph/Floral-midi-dress-i.222.111")
        self.assertTrue(items[0]["price_text"].startswith("₱"))
        self.assertEqual(items[0]["source"], "affiliate_api")
        self.assertEqual(notes, [])

    def test_offer_without_link_is_skipped_honestly(self):
        offers = [{"normalized": {"product_name": "No link dress", "product_link": None}}]
        with mock.patch("backend.integrations.shopee.products.search", return_value=offers):
            items, notes = cosmos_shopee_pool._items_from_api(["Dresses"])
        self.assertEqual(items, [])
        self.assertTrue(any("no usable offers" in note for note in notes))


class ChromeSearchParsingTests(unittest.TestCase):
    def test_search_payload_normalizes(self):
        body = {"items": [{
            "item_basic": {
                "name": "Summer dress women casual", "shopid": 1214173709,
                "itemid": 44423171163, "price_max": 25000000,
                "historical_sold": 340,
                "item_rating": {"rating_star": 4.7},
                "image": "abc123",
            },
        }]}
        items = cosmos_shopee_pool._items_from_search_payload(body)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["product_url"],
                         "https://shopee.ph/product/1214173709/44423171163")
        self.assertEqual(items[0]["image_url"], "https://cf.shopee.ph/file/abc123")
        self.assertTrue(items[0]["price_text"].startswith("₱"))
        self.assertEqual(items[0]["source"], "chrome_search")

    def test_dom_cards_fallback(self):
        cards = [{
            "url": "https://shopee.ph/Casual-outfit-i.222.111",
            "name": "Casual outfit set",
            "image": "https://cf.shopee.ph/file/x",
            "text_lines": ["Casual outfit set", "₱199", "1.2k sold"],
        }]
        items = cosmos_shopee_pool._items_from_dom_cards(cards)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["product_url"], "https://shopee.ph/product/222/111")
        self.assertEqual(items[0]["price_text"], "₱199")
        self.assertEqual(items[0]["source"], "chrome_dom")

    def test_garbage_payload_yields_nothing(self):
        self.assertEqual(cosmos_shopee_pool._items_from_search_payload({"items": None}), [])
        self.assertEqual(cosmos_shopee_pool._items_from_search_payload(None), [])


class FetchPoolTests(unittest.TestCase):
    def setUp(self):
        # never touch the real cache file in tests
        patcher = mock.patch.object(cosmos_shopee_pool, "CACHE_FILE",
                                    os.path.join(__file__, "no-cache.json"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_keywords_short_circuit(self):
        items, notes = cosmos_shopee_pool.fetch_pool([])
        self.assertEqual(items, [])
        self.assertTrue(notes)

    def test_no_sources_means_empty_pool_with_honest_notes(self):
        with mock.patch.object(cosmos_shopee_pool, "_api_available", return_value=False), \
             mock.patch.object(cosmos_shopee_pool, "_fetch_via_chrome",
                               return_value=([], ["Shopee search page did not yield products (bot wall)."])):
            items, notes = cosmos_shopee_pool.fetch_pool(["Dresses"], use_cache=False)
        self.assertEqual(items, [])
        self.assertTrue(any("bot wall" in note for note in notes))

    def test_chrome_pool_dedupes_and_caps(self):
        chrome = [{"name": "Dress %d" % i, "product_url": "https://shopee.ph/product/1/%d" % i,
                   "image_url": "", "price_text": "₱100", "sold": None, "rating": None,
                   "keyword": "Dresses", "source": "chrome_dom"} for i in range(30)]
        with mock.patch.object(cosmos_shopee_pool, "_api_available", return_value=False), \
             mock.patch.object(cosmos_shopee_pool, "_fetch_via_chrome", return_value=(chrome, [])):
            items, _ = cosmos_shopee_pool.fetch_pool(["Dresses"], use_cache=False)
        self.assertLessEqual(len(items), cosmos_shopee_pool.MAX_POOL)
        urls = [item["product_url"] for item in items]
        self.assertEqual(len(urls), len(set(urls)))

    def test_api_source_wins_over_chrome(self):
        api = [{"name": "API dress", "product_url": "https://shopee.ph/product/9/9",
                "image_url": "", "price_text": "₱150", "sold": 10, "rating": 4.5,
                "keyword": "Dresses", "source": "affiliate_api"}]
        chrome = [{"name": "Chrome dress", "product_url": "https://shopee.ph/product/8/8",
                   "image_url": "", "price_text": "", "sold": None, "rating": None,
                   "keyword": "Dresses", "source": "chrome_dom"}]
        with mock.patch.object(cosmos_shopee_pool, "_api_available", return_value=True), \
             mock.patch.object(cosmos_shopee_pool, "_items_from_api", return_value=(api, [])), \
             mock.patch.object(cosmos_shopee_pool, "_fetch_via_chrome", return_value=(chrome, [])):
            items, notes = cosmos_shopee_pool.fetch_pool(["Dresses"], use_cache=False)
        self.assertEqual([item["source"] for item in items], ["affiliate_api"])
        self.assertTrue(any("Affiliate API" in note for note in notes))


class PromptSectionTests(unittest.TestCase):
    def test_available_pool_carries_exact_copy_rules(self):
        items = [{"name": "Floral midi dress", "price_text": "₱199-249", "sold": 1200,
                  "rating": 4.8, "product_url": "https://shopee.ph/product/1/2",
                  "image_url": "https://cf.shopee.ph/file/x", "source": "affiliate_api"}]
        section = "\n".join(cosmos_shopee_pool.pool_prompt_section(items, []))
        self.assertIn("REAL PRODUCT POOL", section)
        self.assertIn("ONLY from this pool", section)
        self.assertIn("https://shopee.ph/product/1/2", section)
        self.assertIn("never alter, shorten or invent URLs", section)

    def test_unavailable_pool_forbids_invention(self):
        section = "\n".join(cosmos_shopee_pool.pool_prompt_section(
            [], ["Shopee search page did not yield products (bot wall)."]))
        self.assertIn("UNAVAILABLE this run", section)
        self.assertIn("Do not invent product URLs", section)
        self.assertIn("product_url: null", section)


class CategoryListTests(unittest.TestCase):
    """The Shopee category list for the Autonomous dropdown: tolerant
    parsing of the SPA's category payload, honest template fallback."""

    def test_parse_spa_category_payload(self):
        body = {"data": {"category_list": [
            {"catid": 11, "display_name": "Women Clothes"},
            {"catid": 23, "name": "Home & Living"},
            {"display_name": "no id"},
            "junk",
        ]}}
        categories = cosmos_shopee_pool._categories_from_payload(body)
        self.assertEqual(categories, [{"id": 11, "name": "Women Clothes"},
                                      {"id": 23, "name": "Home & Living"}])

    def test_parse_dedupes_and_requires_ids(self):
        body = {"categories": [{"catid": 5, "display_name": "Beauty"},
                               {"catid": 5, "display_name": "Beauty again"}]}
        self.assertEqual(len(cosmos_shopee_pool._categories_from_payload(body)), 1)

    def test_template_fallback_is_labeled(self):
        with mock.patch.object(cosmos_shopee_pool, "_fetch_categories_via_chrome",
                               return_value=([], ["Shopee category page returned non-JSON content."])), \
                mock.patch.object(cosmos_shopee_pool, "_template_categories",
                                  return_value=[{"id": None, "name": "Women's fashion and apparel"}]):
            payload = cosmos_shopee_pool.fetch_categories(force=True)
        self.assertEqual(payload["source"], "templates")
        self.assertTrue(payload["notes"])
        self.assertEqual(payload["categories"][0]["name"], "Women's fashion and apparel")

    def test_pool_for_run_leads_with_category(self):
        captured = {}

        def fake_fetch(keywords, use_cache=True):
            captured["keywords"] = keywords
            return [{"product_url": "https://shopee.ph/product/9/9", "name": "x"}], []

        with mock.patch.object(cosmos_shopee_pool, "fetch_pool", side_effect=fake_fetch), \
                mock.patch.object(cosmos_shopee_pool, "_api_available", return_value=False):
            cosmos_shopee_pool.pool_for_run(SNAPSHOT, category={"id": 11, "name": "Women Clothes"})
        self.assertEqual(captured["keywords"][0], "Women Clothes")

    def test_engine_category_search_task(self):
        category = cosmos_engine._clean_category({"id": 11, "name": "Women Clothes"})
        self.assertEqual(category, {"name": "Women Clothes", "id": 11})
        self.assertIsNone(cosmos_engine._clean_category("   "))
        self.assertEqual(cosmos_engine._clean_category("Home & Living")["name"], "Home & Living")


class EngineWiringTests(unittest.TestCase):
    """The Ads discovery prompt embeds the pool; other divisions never see it."""

    def _capability(self, kind="recommendations"):
        return {"id": "cap", "label": "Product discovery", "kind": kind,
                "min_items": 1, "item_contract": {"name": "Product name"}}

    def test_ads_recommendation_prompt_includes_pool(self):
        pool = ["REAL PRODUCT POOL — SHOPEE PH (fetched live for this run)", "1. Dress | url https://shopee.ph/product/1/2"]
        with mock.patch.object(cosmos_shopee_pool, "pool_for_run",
                               return_value=([{"product_url": "https://shopee.ph/product/1/2"}], [])):
            prompt = cosmos_engine._user_prompt(
                "andromeda", "ads", self._capability(), SNAPSHOT, "run", "", {}, None, None,
                shopee_pool=pool)
        self.assertIn("REAL PRODUCT POOL", prompt)
        self.assertIn("https://shopee.ph/product/1/2", prompt)

    def test_youtube_prompt_has_no_pool_section(self):
        pool = None
        prompt = cosmos_engine._user_prompt(
            "quasar", "youtube", self._capability(), {}, "run", "", {}, None, None,
            shopee_pool=pool)
        self.assertNotIn("REAL PRODUCT POOL", prompt)


if __name__ == "__main__":
    unittest.main()
