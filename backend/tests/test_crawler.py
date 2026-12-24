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

    def test_seat_is_not_a_brand_mention(self):
        sources = self.SOURCES + [{"brand": "SEAT / Cupra", "country": "Spain", "type": "oem"}]
        self.assertIsNone(crawler.detect_brand("Six-seat SUV unveiled", sources))
        self.assertEqual(crawler.detect_brand("SEAT Ibiza debuts", sources), ("SEAT", "Spain"))
