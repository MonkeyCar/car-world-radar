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
