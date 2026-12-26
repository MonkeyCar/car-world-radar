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

    def test_rdf_rss1(self):
        # RSS 1.0/RDF with namespaced items (e.g. Car Watch Japan)
        rdf = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<rdf:RDF xmlns="http://purl.org/rss/1.0/" '
               'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
               'xmlns:dc="http://purl.org/dc/elements/1.1/">'
               '<channel rdf:about="https://example.jp/feed"><title>CW</title></channel>'
               '<item rdf:about="https://example.jp/1"><title>新型EV発表</title>'
               '<link>https://example.jp/1</link><description>2027年9月発売</description>'
               '<dc:date>2026-12-25T10:00:00+09:00</dc:date></item></rdf:RDF>').encode()
        items = crawler.parse_feed(rdf)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://example.jp/1")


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


class TestMultilingualRelevance(unittest.TestCase):
    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_headlines_pass(self):
        for title in [
            # ES / FR / IT / PT
            "Estreno mundial del nuevo SUV en septiembre de 2027",
            "El nuevo SUV saldrá a la venta en septiembre de 2027",
            "Première mondiale du nouveau SUV en septembre 2027",
            "Le constructeur dévoile son nouveau SUV, lancement en 2027",
            "Anteprima mondiale del nuovo SUV a settembre 2027",
            "Il nuovo SUV sarà in vendita da settembre 2027",
            "Estreia do novo SUV em setembro de 2027",
            "Novo SUV chega em setembro de 2027",
            # NL / PL / TR
            "Onthulling van de nieuwe SUV in september 2027",
            "Premiera nowego SUV we wrześniu 2027",
            "Nowy SUV zadebiutuje we wrześniu 2027",
            "Yeni SUV tanıtımı Eylül 2027'de yapılacak",
            "Yeni model Eylül 2027'de satışa sunulacak",
            # JA / KO / ZH
            "新型SUVを2027年9月に発売",
            "新型SUVが世界初公開",
            "신형 SUV 2027년 9월 출시",
            "신형 SUV 사전계약 시작",
            "新车将于2027年9月开启预售",
            "新车全球首发",
            # VI / ID / TH
            "Ra mắt SUV mới vào tháng 9 năm 2027",
            "SUV baru meluncur September 2027",
            "SUV baru diluncurkan September 2027",
            "เปิดตัว SUV รุ่นใหม่ กันยายน 2570",
        ]:
            with self.subTest(title=title):
                self.assertTrue(crawler.looks_like_release(self.item(title)))

    def test_price_only_rejected_in_other_languages(self):
        for title in [
            "El nuevo SUV tendrá un precio de 30.000 euros",
            "Le prix du nouveau SUV augmente de 2.000 euros",
            "Il prezzo del nuovo SUV sale a 30.000 euro",
            "Novo SUV tem preço de 30.000 euros",
            "Prijs van de nieuwe SUV stijgt",
            "Cena nowego SUV rośnie",
            "Yeni SUV fiyatı açıklandı",
            "新型SUVの価格を発表",  # price announcement; 発表 alone is weak
            "신형 SUV 가격 발표",
        ]:
            with self.subTest(title=title):
                self.assertFalse(crawler.looks_like_release(
                    self.item(title, "Septiembre de 2027.")))

    def test_price_with_launch_in_title_accepted_es(self):
        self.assertTrue(crawler.looks_like_release(self.item(
            "Lanzamiento en septiembre de 2027, precio desde 30.000 euros")))

    def test_strong_summary_with_date_other_languages(self):
        self.assertTrue(crawler.looks_like_release(self.item(
            "Novedades del nuevo SUV",
            "Saldrá a la venta en septiembre de 2027.")))
        self.assertTrue(crawler.looks_like_release(self.item(
            "新型SUVの詳細", "2027年9月に発売予定。")))
        self.assertTrue(crawler.looks_like_release(self.item(
            "신형 SUV 소식", "2027년 9월 출시 예정.")))
        # Generic announcement word + date in summary is not enough.
        self.assertFalse(crawler.looks_like_release(self.item(
            "新型SUVの詳細", "2027年9月に発表予定。")))

    def test_word_boundary_guards(self):
        # IT bilancio (balance sheet) must not match lancio;
        # "priceless" is not price news, but also has no release language.
        self.assertFalse(crawler.looks_like_release(self.item(
            "Bilancio 2027: ricavi in crescita",
            "I risultati saranno presentati a settembre 2027.")))
        self.assertFalse(crawler.looks_like_release(self.item(
            "Priceless classic car collection goes on display")))


class TestYouTubePremiereTitles(unittest.TestCase):
    def test_premiere_titles_with_future_date_pass(self):
        for title in [
            "World premiere | September 2027",
            "Global debut of the new SUV — September 2027",
            "Unveiling the new SUV in September 2027",
            "The Reveal — September 2027",
            "First look: new SUV arriving September 2027",
        ]:
            with self.subTest(title=title):
                self.assertTrue(crawler.looks_like_release(
                    {"title": title, "summary": ""}))


class TestSocialSourceAttribution(unittest.TestCase):
    """type "social" (official YouTube etc.) is attributed like "oem":
    brand/country come from the source, never from detect_brand."""

    FEED = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
    <entry><title>World premiere of the new SUV in September 2027</title>
    <link rel="alternate" href="https://example.com/video"/>
    <summary>A rival for the BYD Seal, on sale September 2027.</summary></entry></feed>"""

    def crawl_one(self, source, sources):
        original_fetch = crawler.fetch
        crawler.fetch = lambda url, cache: (self.FEED, {})
        try:
            entries, _ = crawler.crawl(sources, {}, delay=0,
                                       translate_fn=lambda t, a, b: "Übersetzt.")
        finally:
            crawler.fetch = original_fetch
        return entries

    def test_social_brand_from_source_not_text(self):
        social = {"brand": "Toyota", "country": "Japan", "type": "social",
                  "enabled": True, "feedUrl": "https://example.com/feed"}
        byd = {"brand": "BYD", "country": "China", "type": "oem"}
        entries = self.crawl_one(social, [social, byd])
        self.assertEqual(len(entries), 1)
        # BYD is mentioned in the summary but must not steal the entry.
        self.assertEqual((entries[0]["brand"], entries[0]["brandCountry"]),
                         ("Toyota", "Japan"))
        # Description is built server-side in EN+DE at crawl time.
        self.assertEqual(entries[0]["description"]["de"], "Übersetzt.")
        self.assertIn("World premiere", entries[0]["description"]["en"])

    def test_social_source_registers_brand_for_news_detection(self):
        sources = [{"brand": "Toyota", "country": "Japan", "type": "social"},
                   {"brand": "Some Outlet", "country": "USA", "type": "news"}]
        self.assertEqual(
            crawler.detect_brand("Toyota SUV premiere in 2027", sources),
            ("Toyota", "Japan"))
        self.assertIsNone(
            crawler.detect_brand("Some Outlet weekly roundup", sources))


class TestBlocklist(unittest.TestCase):
    def entry(self, id_):
        return {"id": id_, "brand": "Acme", "model": "X", "isDemo": False,
                "releaseDate": {"start": "2027-01-01"}}

    def test_blocked_ids_never_return(self):
        # Removed false positive is in neither the existing data nor a
        # re-crawl, even though crawler state does not persist in CI.
        existing = {"schemaVersion": 1, "releases": [self.entry("crawl-bad"),
                                                     self.entry("crawl-good")]}
        merged = crawler.merge(existing, [self.entry("crawl-bad")],
                               blocked_ids={"crawl-bad"})
        self.assertEqual([r["id"] for r in merged["releases"]], ["crawl-good"])

    def test_load_blocklist(self):
        import json as _json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blocklist.json"
            self.assertEqual(crawler.load_blocklist(path), set())  # missing
            path.write_text(_json.dumps({"blocked": [
                {"id": "crawl-a", "reason": "auction"}, "crawl-b"]}),
                encoding="utf-8")
            self.assertEqual(crawler.load_blocklist(path),
                             {"crawl-a", "crawl-b"})


class TestClassifyRelease(unittest.TestCase):
    def kind(self, title, summary="", country=None):
        return crawler.classify_release(title, summary, country)

    def test_world_premiere_multilingual(self):
        self.assertEqual(self.kind("Mahindra Beacon makes its global debut in Udaipur"),
                         ("world_premiere", None))
        self.assertEqual(self.kind("Weltpremiere des neuen ID. Golf"),
                         ("world_premiere", None))
        self.assertEqual(self.kind("新车将于明年全球首发"), ("world_premiere", None))
        self.assertEqual(self.kind("世界初公開の新型モデル"), ("world_premiere", None))

    def test_market_premiere_country_and_region(self):
        self.assertEqual(self.kind("BYD presses ahead with Australia launch for Ti 7"),
                         ("market_premiere", {"code": "AU", "label": "Australia"}))
        self.assertEqual(self.kind("Nissan Juke", "antes de su estreno europeo en enero"),
                         ("market_premiere", {"code": "EU", "label": "Europe"}))
        self.assertEqual(self.kind("Europa-Start des neuen Modells im Frühjahr"),
                         ("market_premiere", {"code": "EU", "label": "Europe"}))
        self.assertEqual(self.kind("Voyah Dream 9 spied in Malaysia ahead of Q1 launch"),
                         ("market_premiere", {"code": "MY", "label": "Malaysia"}))
        self.assertEqual(self.kind("Rivian says R2 is coming to Canada in mid-2027"),
                         ("market_premiere", {"code": "CA", "label": "Canada"}))
        self.assertEqual(self.kind("ships first SUVs to Middle East ahead of launch"),
                         ("market_premiere", {"code": "ME", "label": "Middle East"}))
        self.assertEqual(self.kind("Zeekr 7GT will go on sale first in South Korea"),
                         ("market_premiere", {"code": "KR", "label": "South Korea"}))

    def test_domestic_launch_uses_source_country(self):
        self.assertEqual(
            self.kind("내년 초 국내 출시할 BYD 준대형 SUV Ti7", "", "South Korea"),
            ("market_premiere", {"code": "KR", "label": "South Korea"}))

    def test_showcar(self):
        self.assertEqual(self.kind("コンセプトモデル「SxS Concept」を初公開"),
                         ("showcar", None))
        self.assertEqual(self.kind("New concept car teased ahead of the show"),
                         ("showcar", None))
        self.assertEqual(self.kind("Designstudie feiert Premiere"),
                         ("showcar", None))

    def test_no_signal_no_badge(self):
        # Deliveries / presentation date / price news: not a premiere kind.
        self.assertEqual(self.kind("Audi Nuvolari", "Deliveries will begin in H1 2027"),
                         (None, None))
        self.assertEqual(self.kind("Porsche 718 ya tiene fecha de presentación"),
                         (None, None))
        # "world's first police vehicle" is not a world premiere.
        self.assertEqual(self.kind("world's first Rivian R2 police vehicle unveiled"),
                         (None, None))
        # Country mentioned far from any launch language.
        self.assertEqual(self.kind("Lawsuit in Australia over design similarities",
                                   "The model was shown last year at a fair."),
                         (None, None))


if __name__ == "__main__":
    unittest.main()
