import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import crawler  # noqa: E402

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Test</title>
<item><title>BYD: World premiere of the Seal 08 in September 2027</title>
<link>https://example.com/seal</link><description>Launch details.</description></item>
<item><title>Quarterly financial results</title>
<link>https://example.com/finance</link><description>Revenue grew.</description></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>New SUV debuts in Sommer 2027</title>
<link rel="alternate" href="https://example.com/suv"/><summary>Premiere.</summary></entry></feed>"""


class TestFeedParsing(unittest.TestCase):
    def test_rss(self):
        items = crawler.parse_feed(RSS)
        self.assertEqual(len(items), 2)
        self.assertTrue(crawler.looks_like_release(items[0]))
        self.assertFalse(crawler.looks_like_release(items[1]))

    def test_atom(self):
        items = crawler.parse_feed(ATOM)
        self.assertEqual(items[0]["link"], "https://example.com/suv")


class TestMerge(unittest.TestCase):
    def test_preserves_demo_and_manual(self):
        existing = {"schemaVersion": 1, "releases": [
            {"id": "demo-1", "brand": "BYD", "model": "Demo", "isDemo": True,
             "releaseDate": {"start": "2027-01-01"}}]}
        new = [{"id": "crawl-abc", "brand": "NIO", "model": "ET9", "isDemo": False,
                "releaseDate": {"start": "2027-06-01"}}]
        merged = crawler.merge(existing, new)
        self.assertEqual([r["id"] for r in merged["releases"]], ["demo-1", "crawl-abc"])
        # Re-merging the same crawled entry does not duplicate or overwrite.
        self.assertEqual(len(crawler.merge(merged, new)["releases"]), 2)


class TestModelFromTitle(unittest.TestCase):
    # The 7 headlines from the first real crawl (2026-12-25).
    CASES = [
        ("Chery-JLR joint brand ships first Freelander 8 SUVs to Middle East "
         "ahead of January 2027 launch", "Chery", "", "Freelander 8"),
        ("Rivian R2 becomes a police SUV, with first US department lined up",
         "Rivian", "", "R2"),
        ("Zeekr unveils 2027 South Korea product plan with 3 new models",
         "Zeekr",
         "The Zeekr 7GT will go on sale first in South Korea in early 2027, "
         "followed by the flagship Zeekr 9X and Zeekr 8X SUVs.",
         "7GT / 9X / 8X"),
        ("BYD presses ahead with mid-February 2027 Australia launch for Ti 7 "
         "despite JLR lawsuit", "BYD", "", "Ti 7"),
        ("Rivian says R2 is coming to Canada in mid-2027, still without a price",
         "Rivian", "", "R2"),
        ("Tesla Model Y L now costs $64,000, and you'll wait until spring for one",
         "Tesla", "", "Model Y L"),
        ("GWM unveils stretched six-seat 3.0L V6 Tank 700 GF as GT3 racer "
         "targets 2027 debut", "Great Wall", "", "Tank 700 GF"),
        # German + other common shapes.
        ("VW ID. Buzz feiert Weltpremiere im September 2027",
         "Volkswagen", "", "ID. Buzz"),
        ("MG4 Marktstart im Frühjahr 2027", "MG", "", "MG4"),
        ("Hyundai Ioniq 9 enthüllt: Marktstart 2027", "Hyundai", "", "Ioniq 9"),
    ]

    def test_headlines(self):
        for title, brand, summary, expected in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.model_from_title(title, brand, summary), expected)

    def test_fallback_is_short_and_nonempty(self):
        model = crawler.model_from_title(
            "Acme unveils its next flagship sedan ahead of the 2027 launch",
            "Acme")
        self.assertTrue(model)
        self.assertLessEqual(len(model), 40)


class TestRelevance(unittest.TestCase):
    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_price_only_story_rejected(self):
        self.assertFalse(crawler.looks_like_release(self.item(
            "Tesla Model Y L now costs $64,000, and you'll wait until spring",
            "Orders opened in July; deliveries between March and May 2027.")))

    def test_upfit_story_without_release_language_rejected(self):
        self.assertFalse(crawler.looks_like_release(self.item(
            "Rivian R2 becomes a police SUV, with first US department lined up",
            "The company plans to name the first customer in Q1 2027.")))

    def test_launch_headlines_accepted(self):
        for title in [
            "BYD presses ahead with February 2027 Australia launch for Ti 7",
            "Zeekr unveils 2027 South Korea product plan with 3 new models",
            "Chery-JLR ships first Freelander 8 ahead of January 2027 launch",
            "GWM unveils Tank 700 GF as GT3 racer targets 2027 debut",
            "Rivian says R2 is coming to Canada in mid-2027",
            "VW ID. Buzz feiert Weltpremiere im September 2027",
        ]:
            with self.subTest(title=title):
                self.assertTrue(crawler.looks_like_release(self.item(title)))

    def test_price_with_launch_in_title_accepted(self):
        self.assertTrue(crawler.looks_like_release(self.item(
            "BYD Seal 08 launches in September 2027, price from $30,000")))

    def test_strong_summary_with_date_accepted(self):
        self.assertTrue(crawler.looks_like_release(self.item(
            "New details on the upcoming SUV",
            "It will go on sale in September 2027.")))
        # Strong words in the summary but no date -> not enough.
        self.assertFalse(crawler.looks_like_release(self.item(
            "New details on the upcoming SUV",
            "A launch is planned at some point.")))


if __name__ == "__main__":
    unittest.main()


class TestDetectBrand(unittest.TestCase):
    SOURCES = [
        {"brand": "BYD", "country": "China", "type": "oem"},
        {"brand": "SAIC / MG", "country": "China", "type": "oem"},
        {"brand": "Volkswagen", "country": "Germany", "type": "oem"},
        {"brand": "CnEVPost", "country": "China", "type": "news"},
    ]

    def test_news_headline_brand(self):
        self.assertEqual(crawler.detect_brand("BYD Seal 08 to launch in 2027", self.SOURCES),
                         ("BYD", "China"))
        self.assertEqual(crawler.detect_brand("New MG4 debuts", self.SOURCES),
                         ("MG", "China"))
        self.assertEqual(crawler.detect_brand("VW ID. Golf premiere", self.SOURCES),
                         ("Volkswagen", "Germany"))

    def test_no_brand_no_entry(self):
        self.assertIsNone(crawler.detect_brand("Battery prices fall again", self.SOURCES))
        # The outlet itself is never treated as a car brand.
        self.assertIsNone(crawler.detect_brand("CnEVPost weekly roundup", self.SOURCES))

    def test_newly_added_brands(self):
        sources = self.SOURCES + [
            {"brand": "Aion", "country": "China", "type": "oem"},
            {"brand": "Lynk & Co", "country": "China", "type": "oem"},
            {"brand": "Lexus", "country": "Japan", "type": "oem"},
            {"brand": "Smart", "country": "Germany", "type": "oem"},
            {"brand": "Tank", "country": "China", "type": "oem"},
        ]
        self.assertEqual(crawler.detect_brand("GAC Aion RT debuts in 2027", sources),
                         ("Aion", "China"))
        self.assertEqual(crawler.detect_brand("Lynk&Co 08 to launch in Europe", sources),
                         ("Lynk & Co", "China"))
        self.assertEqual(crawler.detect_brand("Lexus RZ premiere in September", sources),
                         ("Lexus", "Japan"))
        self.assertEqual(crawler.detect_brand("smart #5 launches in 2027", sources),
                         ("Smart", "Germany"))  # real brand styling + model code
        self.assertIsNone(crawler.detect_brand("A smart SUV debuts", sources))
        self.assertEqual(crawler.detect_brand("Smart #5 launches in 2027", sources),
                         ("Smart", "Germany"))
        self.assertIsNone(crawler.detect_brand("Fuel tank capacity grows", sources))
        self.assertEqual(crawler.detect_brand("Tank 300 debuts in Australia", sources),
                         ("Tank", "China"))

    def test_seat_is_not_a_brand_mention(self):
        sources = self.SOURCES + [{"brand": "SEAT / Cupra", "country": "Spain", "type": "oem"}]
        self.assertIsNone(crawler.detect_brand("Six-seat SUV unveiled", sources))
        self.assertEqual(crawler.detect_brand("SEAT Ibiza debuts", sources), ("SEAT", "Spain"))
