import json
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
        self.assertIn("demo entries", merged["note"])
        # Without demo entries the regenerated note says so (no stale
        # demo warning after step 4 removed them from the live data).
        real_only = crawler.merge({"schemaVersion": 1, "releases": []}, new)
        self.assertIn("Real entries only", real_only["note"])
        # Re-merging the same crawled entry does not duplicate or overwrite.
        self.assertEqual(len(crawler.merge(merged, new)["releases"]), 2)

    def test_created_at_backfilled_and_preserved(self):
        # Entries without createdAt (date added) get stamped today;
        # an existing createdAt is never moved by a later merge.
        import datetime
        today = datetime.datetime.now(
            datetime.timezone.utc).strftime("%Y-%m-%d")
        existing = {"schemaVersion": 1, "releases": [
            {"id": "old-1", "brand": "Audi", "model": "Nuvolari",
             "isDemo": False, "releaseDate": {"start": "2027-03-01"},
             "createdAt": "2026-12-26"},
            {"id": "manual-1", "brand": "BYD", "model": "Ti7",
             "isDemo": False, "releaseDate": {"start": "2027-02-01"}}]}
        merged = crawler.merge(existing, [])
        by_id = {r["id"]: r for r in merged["releases"]}
        self.assertEqual(by_id["old-1"]["createdAt"], "2026-12-26")
        self.assertEqual(by_id["manual-1"]["createdAt"], today)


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
        # Mixed-case code without space; rumour adverb is not model text.
        ("BYD Ti7 reportedly launches in Australia in February 2027",
         "BYD", "", "Ti7"),
    ]

    def test_headlines(self):
        for title, brand, summary, expected in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.model_from_title(title, brand, summary), expected)

    def test_no_clean_model_returns_empty(self):
        # A headline fragment must never become the model; crawl() skips
        # such candidates (or keeps a strong OEM premiere as
        # "Unknown model", see TestModelGate).
        self.assertEqual(crawler.model_from_title(
            "Acme unveils its next flagship sedan ahead of the 2027 launch",
            "Acme"), "")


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

    def test_china_jv_compound_maps_to_foreign_brand(self):
        # 2026-12-28: JV compound must beat the Chinese parent alone
        # (FAW-VW was attributed to FAW, GAC Toyota to GAC).
        sources = self.SOURCES + [
            {"brand": b, "country": c, "type": "oem"} for b, c in [
                ("FAW", "China"), ("GAC", "China"), ("Dongfeng", "China"),
                ("Changan", "China"), ("Toyota", "Japan"), ("Honda", "Japan"),
                ("Nissan", "Japan"), ("Mazda", "Japan"), ("BMW", "Germany"),
                ("Audi", "Germany"), ("Mercedes-Benz", "Germany"),
                ("Hyundai", "South Korea"), ("Kia", "South Korea"),
                ("Hongqi", "China"), ("Jetta", "China"), ("Buick", "United States"),
            ]]
        cases = [
            ("FAW-VW launches ID. AURA L5 electric sedan", ("Volkswagen", "Germany")),
            ("SAIC Volkswagen ID. ERA 5X opens pre-sales", ("Volkswagen", "Germany")),
            ("一汽-大众ID. AURA T6正式上市", ("Volkswagen", "Germany")),
            ("上汽大众ID.ERA 8X上市", ("Volkswagen", "Germany")),
            ("GAC Toyota bZ3X recall", ("Toyota", "Japan")),
            ("广汽丰田铂智3X上市", ("Toyota", "Japan")),
            ("Dongfeng Nissan NX7 debuts", ("Nissan", "Japan")),
            ("东风日产NX7开启预售", ("Nissan", "Japan")),
            ("Changan Mazda EZ-60 updated", ("Mazda", "Japan")),
            ("BMW Brilliance i3 long-wheelbase launch", ("BMW", "Germany")),
            ("华晨宝马iX3上市", ("BMW", "Germany")),
            ("北京奔驰GLC L上市", ("Mercedes-Benz", "Germany")),
            ("一汽奥迪Q9首发", ("Audi", "Germany")),
            ("北京现代EO开启预售", ("Hyundai", "South Korea")),
            ("悦达起亚EV5上市", ("Kia", "South Korea")),
            ("一汽红旗EHS4开启预售", ("Hongqi", "China")),
            ("捷达X概念车首发", ("Jetta", "China")),
            # Ambiguous parent: the named sub-brand decides.
            ("SAIC-GM Buick Electra E7 launch", ("Buick", "United States")),
        ]
        for title, expected in cases:
            self.assertEqual(crawler.detect_brand(title, sources), expected, title)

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

    def test_china_jv_compound_is_cn_market(self):
        cn = ("market_premiere", {"code": "CN", "label": "China"})
        self.assertEqual(self.kind("FAW-VW to officially launch ID. AURA L5"), cn)
        self.assertEqual(self.kind("一汽-大众ID. AURA T6正式上市"), cn)
        self.assertEqual(self.kind("Dongfeng Nissan NX7 pre-sales open"), cn)
        # World premiere / showcar still win over the JV market.
        self.assertEqual(
            self.kind("FAW Audi Q9 makes global debut in Guangzhou"),
            ("world_premiere", None))
        # Plain parent mention is not a JV compound.
        self.assertNotEqual(self.kind("FAW personnel change announced"), cn)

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


class TestEventPhase(unittest.TestCase):
    def phase(self, title, summary="", kind=None):
        return crawler.classify_event_phase(title, summary, kind)

    def test_deliveries_multilingual(self):
        cases = [
            # Nuvolari pattern: unveiling recap + deliveries date.
            ("Audi presents its first supercar",
             "Audi is unveiling the Nuvolari. Deliveries of the supercar, "
             "limited to 499 units, will begin in the first half of 2027."),
            ("First deliveries of the new EV begin in March 2027", ""),
            ("Customer deliveries start in spring 2027", ""),
            ("Auslieferung des neuen Modells beginnt im Frühjahr 2027", ""),
            ("Erste Auslieferungen an Kunden ab September 2027", ""),
            ("新车将于2027年开始交付", ""),          # ZH deliveries
            ("신형 전기차 고객 인도 시작", ""),        # KO deliveries
            ("Les premières livraisons débutent en 2027", ""),  # FR
            ("Las primeras entregas a clientes en 2027", ""),   # ES
            ("2027年春に納車開始", ""),               # JA
        ]
        for title, summary in cases:
            with self.subTest(title=title):
                self.assertEqual(self.phase(title, summary), "deliveries")

    def test_launch_multilingual(self):
        cases = [
            "New SUV goes on sale in February 2027",
            "Market launch in spring 2027",
            "BYD presses ahead with Australia launch for Ti 7",
            "Marktstart des neuen Modells im Frühjahr 2027",
            "Verkaufsstart: ab September 2027 erhältlich",
            "新车将于2027年正式上市",        # ZH market launch
            "신형 SUV 2027년 국내 출시",     # KO launch
            "新型モデル、2027年春に発売",     # JA on sale
            "Lanzamiento en España en 2027",  # ES
            "Commercialisation prévue au printemps 2027",  # FR
        ]
        for title in cases:
            with self.subTest(title=title):
                self.assertEqual(self.phase(title), "launch")

    def test_premiere_multilingual(self):
        cases = [
            "GWM unveils stretched Tank 700 GF",
            "New coupe makes its debut in September 2027",
            "Neues Modell enthüllt: Weltpremiere im September",
            "El Porsche 718 ya tiene fecha de presentación",
            "新车全球首发",                  # ZH world premiere
            "新型モデルを世界初公開",          # JA world premiere
            "신형 모델 최초 공개",            # KO first reveal
        ]
        for title in cases:
            with self.subTest(title=title):
                self.assertEqual(self.phase(title), "premiere")

    def test_release_kind_forces_premiere(self):
        # A market/world premiere or showcar is a premiere by definition,
        # even when the text also mentions on-sale/delivery timing.
        self.assertEqual(self.phase("Zeekr will go on sale in South Korea",
                                    kind="market_premiere"), "premiere")
        self.assertEqual(self.phase("Deliveries begin in H1 2027",
                                    kind="world_premiere"), "premiere")
        self.assertEqual(self.phase("Concept car debuts at the show",
                                    kind="showcar"), "premiere")

    def test_latest_milestone_wins_without_kind(self):
        # Unveiling recap + launch date -> launch; launch recap +
        # deliveries date -> deliveries.
        self.assertEqual(
            self.phase("Unveiled last year, the SUV goes on sale in 2027"),
            "launch")
        self.assertEqual(
            self.phase("After the market launch, first deliveries "
                       "begin in June 2027"),
            "deliveries")

    def test_unknown_without_signal(self):
        # "Launch Series" is a trim name, not a launch; price/wait news
        # and bare demo date phrases carry no phase.
        self.assertEqual(
            self.phase("Tesla Model Y L now costs $64,000",
                       "Still the only Model Y L you can buy: "
                       "the Launch Series."),
            "unknown")
        self.assertEqual(self.phase("15 January 2027"), "unknown")
        self.assertEqual(self.phase("New SUV spied testing in winter"),
                         "unknown")


class TestDuplicateMerging(unittest.TestCase):
    def entry(self, id_, brand="BYD", model="Ti 7", start="2027-02-01",
              end="2027-02-28", precision="month", kind="market_premiere",
              market=None, source=None, **extra):
        entry = {"id": id_, "brand": brand, "brandCountry": "China",
                 "model": model, "isDemo": False, "releaseKind": kind,
                 "market": market if market is not None
                 else {"code": "AU", "label": "Australia"},
                 "releaseDate": {"start": start, "end": end,
                                 "precision": precision, "label": "x"},
                 "source": source or {"name": "Outlet A",
                                      "url": f"https://example.com/{id_}"},
                 "details": None}
        entry.update(extra)
        return entry

    def test_same_release_merges_and_collects_sources(self):
        # "Ti 7" == "Ti7" (spacing/punctuation-insensitive), same market,
        # overlapping period -> ONE entry, both sources, primary kept.
        a = self.entry("crawl-a", model="Ti 7",
                       description={"en": "Short.", "de": "Kurz.",
                                    "method": "template"})
        b = self.entry("crawl-b", model="Ti7", start="2027-02-15",
                       end="2027-02-15", precision="day",
                       source={"name": "Outlet B",
                               "url": "https://example.com/b"},
                       description={"en": "Much richer description.",
                                    "de": "Viel reichhaltiger.",
                                    "method": "manual"},
                       details={"seats": 7}, confidence="confirmed",
                       createdAt="2026-12-20")
        a["createdAt"] = "2026-12-25"
        a["confidence"] = "likely"
        deduped, merged = crawler.dedupe_releases([a, b])
        self.assertEqual((len(deduped), merged), (1, 1))
        kept = deduped[0]
        self.assertEqual(kept["id"], "crawl-a")  # stable primary id
        self.assertEqual([s["name"] for s in kept["sources"]],
                         ["Outlet A", "Outlet B"])
        self.assertEqual(kept["source"]["name"], "Outlet A")  # compat field
        # Richest fields win: manual description, details, day-precision
        # date, confirmed confidence, earliest createdAt.
        self.assertEqual(kept["description"]["method"], "manual")
        self.assertEqual(kept["details"], {"seats": 7})
        self.assertEqual(kept["releaseDate"]["precision"], "day")
        self.assertEqual(kept["confidence"], "confirmed")
        self.assertEqual(kept["createdAt"], "2026-12-20")

    def test_different_market_is_not_a_duplicate(self):
        # CRITICAL: BYD Ti7 South Korea vs Australia are two releases.
        kr = self.entry("crawl-kr", market={"code": "KR", "label": "South Korea"})
        au = self.entry("crawl-au", model="Ti7")
        deduped, merged = crawler.dedupe_releases([kr, au])
        self.assertEqual((len(deduped), merged), (2, 0))

    def test_world_vs_market_premiere_is_not_a_duplicate(self):
        world = self.entry("crawl-w", kind="world_premiere", market={})
        world["market"] = None
        market = self.entry("crawl-m")
        deduped, merged = crawler.dedupe_releases([world, market])
        self.assertEqual((len(deduped), merged), (2, 0))

    def test_non_overlapping_period_and_demo_do_not_merge(self):
        a = self.entry("crawl-a")
        later = self.entry("crawl-b", start="2028-02-01", end="2028-02-29")
        demo = self.entry("demo-x")
        demo["isDemo"] = True
        deduped, merged = crawler.dedupe_releases([a, later, demo])
        self.assertEqual((len(deduped), merged), (3, 0))

    def test_rumour_wording_glued_to_model_still_merges(self):
        a = self.entry("crawl-a", model="Ti7 reportedly")
        b = self.entry("crawl-b", model="Ti 7")
        deduped, merged = crawler.dedupe_releases([a, b])
        self.assertEqual((len(deduped), merged), (1, 1))

    def test_event_phase_difference_merges_same_period(self):
        # Launch vs deliveries reported for the same period are the same
        # release (Zeekr 001 same day, Freelander 8 Jan vs H1); the
        # richest phase (premiere > launch > deliveries) wins.
        premiere = self.entry("crawl-p", kind=None, eventPhase="premiere")
        premiere["market"] = None
        deliveries = self.entry("crawl-d", kind=None, eventPhase="deliveries")
        deliveries["market"] = None
        deduped, merged = crawler.dedupe_releases([premiere, deliveries])
        self.assertEqual((len(deduped), merged), (1, 1))
        self.assertEqual(deduped[0]["eventPhase"], "premiere")
        # Genuinely separate phases are separated by their periods:
        # premiere in February vs deliveries the following February.
        later = self.entry("crawl-l", kind=None, eventPhase="deliveries",
                           start="2028-02-01", end="2028-02-29")
        later["market"] = None
        deduped, merged = crawler.dedupe_releases([premiere, later])
        self.assertEqual((len(deduped), merged), (2, 0))

    def test_unknown_phase_merges_and_adopts_known(self):
        unknown = self.entry("crawl-u", kind=None, eventPhase="unknown")
        unknown["market"] = None
        known = self.entry("crawl-k", kind=None, eventPhase="deliveries")
        known["market"] = None
        deduped, merged = crawler.dedupe_releases([unknown, known])
        self.assertEqual((len(deduped), merged), (1, 1))
        self.assertEqual(deduped[0]["eventPhase"], "deliveries")

    def test_merge_folds_new_duplicate_into_existing(self):
        existing = {"schemaVersion": 1, "releases": [self.entry("crawl-a")]}
        new = [self.entry("crawl-b", model="Ti7",
                          source={"name": "Outlet B",
                                  "url": "https://example.com/b"})]
        merged = crawler.merge(existing, new)
        self.assertEqual(len(merged["releases"]), 1)
        self.assertEqual(len(merged["releases"][0]["sources"]), 2)


class TestConfidence(unittest.TestCase):
    def test_oem_and_social_are_confirmed(self):
        self.assertEqual(crawler.classify_confidence(
            "oem", "World premiere in September 2027"), "confirmed")
        self.assertEqual(crawler.classify_confidence(
            "social", "The Reveal — September 2027"), "confirmed")
        # Official channels speak for the maker even when they hedge.
        self.assertEqual(crawler.classify_confidence(
            "oem", "Reportedly coming in 2027"), "confirmed")

    def test_news_with_date_is_likely(self):
        self.assertEqual(crawler.classify_confidence(
            "news", "BYD Ti 7 launches in Australia in February 2027"),
            "likely")
        # "alleged" (lawsuit wording) is not rumour language.
        self.assertEqual(crawler.classify_confidence(
            "news", "Launch despite alleged design similarities"), "likely")

    def test_rumour_language_multilingual(self):
        for title in ["New SUV reportedly debuts in 2027",
                      "Rumoured electric coupe said to arrive in 2027",
                      "Neues SUV angeblich ab 2027, Gerücht hält sich",
                      "据传新车将于2027年上市", "传闻新车2027年发布",
                      "신형 SUV 소문, 2027년 출시"]:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.classify_confidence("news", title), "rumour")
        # Undated news is speculation-grade.
        self.assertEqual(crawler.classify_confidence(
            "news", "New SUV coming", has_date=False), "rumour")


class TestRejection(unittest.TestCase):
    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_2026_12_26_junk_examples(self):
        # The actual false positives removed on 2026-12-26 (blocklist).
        cases = [
            ("Alpine F1 A527 livery launch unveiled", "motorsport"),
            ("Toyota GR Celica Rally1 WRC car unveiled for 2027", "motorsport"),
            ("1994 Bugatti EB110 SS heads to auction", "auction"),
            ("Honda SH 350i scooter launches for 2027", "motorcycle"),
            ("Hyundai Pleos 27 developer conference announced", "conference"),
            ("BMW used-car price index rises in South Korea", "used-car"),
            ("중고차 가격 지수, BMW 등 브랜드별 발표", "used-car"),
        ]
        for title, reason in cases:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.rejection_reason(self.item(title)), reason)
                self.assertFalse(crawler.looks_like_release(self.item(title)))

    def test_2026_12_28_gate_failure_junk(self):
        # Entries that killed manual runs #9/#10 at the quality gate.
        for title, reason in [
                ("车没换、钱没花白拿城市领航！比亚迪天神之眼C率先推送宋Pro DM-i",
                 "software-update"),
                ("BYD 자율주행 300만대 무료 출시 OTA update", "software-update"),
                ("Los Tesla Model 3 y Model Y estrenan el sistema V2L",
                 "software-update"),
                ("レクサス『TZ』、発光エンブレム採用…東海理化が新開発",
                 "supplier-component"),
                ("E周看点｜蔚来与宁德时代共研大圆柱电池", "listicle"),
                ("New 7 Seater Launches 2027 – Mahindra, Tata, Maruti",
                 "listicle"),
                ("Mahindra & Hyundai To Kick Off New Year – "
                 "2 Big Launches Confirmed", "listicle")]:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.rejection_reason(self.item(title)), reason)

    def test_merge_sanitation_drops_junk_keeps_manual(self):
        # Filterable junk is dropped in merge(), never failing the
        # workflow gate; editorially curated entries are exempt.
        def entry(eid, brand, model, original, method="auto"):
            return {"id": eid, "brand": brand, "model": model,
                    "isDemo": False, "releaseKind": None, "market": None,
                    "eventPhase": "launch", "eventName": None,
                    "eventCity": None, "createdAt": "2026-12-28",
                    "details": None, "imageUrl": None,
                    "releaseDate": {"start": "2027-01-01",
                                    "end": "2027-01-31",
                                    "precision": "month",
                                    "label": "January 2027"},
                    "description": {"original": original, "en": "x",
                                    "de": "x", "method": method}}
        existing = {"releases": [
            entry("a", "BYD", "300", "比亚迪天神之眼C城市领航OTA推送"),
            entry("b", "EMTA", "EMTA", "EMTA premiere at Tokyo"),
            entry("c", "Hyundai", "200 Jutaan", "Hyundai Ioniq P launch"),
            entry("d", "Toyota", "Highlander 9X",
                  "新能源汉兰达9X，2027年一季度全球首发"),
            entry("e", "BYD", "300", "比亚迪天神之眼C", method="manual"),
        ]}
        out = crawler.merge(existing, [])
        ids = {r["id"] for r in out["releases"]}
        self.assertEqual(ids, {"d", "e"})

    def test_sanitation_aligned_with_gate(self):
        # 2026-12-28 run 52294721732: gate failed on per-entry junk
        # sanitation did not check. Every gate violation class must
        # now be sanitation-droppable (or repaired) in merge().
        def entry(eid, brand, model, original, **kw):
            e = {"id": eid, "brand": brand, "model": model,
                 "isDemo": False, "releaseKind": None, "market": None,
                 "eventPhase": "launch", "eventName": None,
                 "eventCity": None, "createdAt": "2026-12-28",
                 "details": None, "imageUrl": None, "imageSource": None,
                 "imageCreditUrl": None, "imageOriginalUrl": None,
                 "confidence": "likely",
                 "source": {"name": "News", "url": "https://x.example/a"},
                 "sources": [{"name": "News",
                              "url": "https://x.example/a"}],
                 "releaseDate": {"start": "2027-01-01",
                                 "end": "2027-01-31",
                                 "precision": "month",
                                 "label": "January 2027"},
                 "description": {"original": original, "en": "x",
                                 "de": "x", "method": "auto"}}
            e.update(kw)
            return e
        sources = [{"brand": "Honda", "country": "Japan", "type": "oem",
                    "name": "Honda", "enabled": True},
                   {"brand": "Volkswagen", "country": "Germany",
                    "type": "oem", "name": "VW", "enabled": True}]
        existing = {"releases": [
            # brand undetectable in headline (Honda best-5 listicle)
            entry("a", "Honda", "2026年のベスト5",
                  "自動車評論家が厳選する5台!! 2026年のベスト5"),
            # photo without credit: repaired from source, kept
            entry("b", "Honda", "Vezel", "Honda Vezel launches in 2027",
                  imageUrl="https://x.example/p.jpg", imageSource="Honda"),
            # details unioned from a merged twin: extra specs kept
            entry("c", "Honda", "Vezel RS", "Honda Vezel RS SUV 2027",
                  details={"vehicleType": "SUV", "powerPs": 186}),
            # details contradicting the original: repaired, kept
            entry("d", "Honda", "Vezel X",
                  "Honda Vezel X SUV with 150 PS in 2027",
                  details={"vehicleType": "SUV", "powerPs": 999}),
            # ID. Cross: brand via ID. prefix, kept
            entry("e", "Volkswagen", "ID. Cross",
                  "The new ID. Cross will be launched in autumn 2027"),
            # manual entry with photo/no credit: kept + repaired
            entry("f", "Honda", "Vezel M", "Honda Vezel M 2027",
                  imageUrl="https://x.example/p.jpg", imageSource="Honda",
                  description={"original": "Honda Vezel M 2027",
                               "en": "x", "de": "x", "method": "manual"}),
        ]}
        out = crawler.merge(existing, [], sources=sources)
        by_id = {r["id"]: r for r in out["releases"]}
        self.assertEqual(set(by_id), {"b", "c", "d", "e", "f"})
        self.assertEqual(by_id["d"]["details"]["powerPs"], 150)
        self.assertEqual(by_id["b"]["imageCreditUrl"],
                         "https://x.example/a")
        self.assertEqual(by_id["f"]["imageCreditUrl"],
                         "https://x.example/a")
        for r in out["releases"]:
            self.assertEqual(crawler.gate_violations(r, sources), [])

    def test_rejection_multilingual(self):
        for title, reason in [
                ("Formel-1-Auto feiert Premiere", "motorsport"),
                ("Neues Rallye-Auto vorgestellt", "motorsport"),
                ("Klassiker wird versteigert: Versteigerung im Januar", "auction"),
                ("Neuer Roller von Honda vorgestellt", "motorcycle"),
                ("Honda Motorrad debütiert 2027", "motorcycle"),
                ("Gebrauchtwagen-Preise steigen weiter", "used-car"),
                ("Hyundai Keynote zur Software-Plattform", "conference")]:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.rejection_reason(self.item(title)), reason)

    def test_2026_12_27_junk_examples(self):
        for title, reason in [
                ("比亚迪第3000座闪充高速站明日落成", "infrastructure"),
                ("BYD opens 3000th flash charging station", "infrastructure"),
                ("Hyundai Mobis apresentará 27 tecnologias de mobilidade "
                 "e robótica na CES 2027", "supplier-tech"),
                ("Upcoming Jeep Cars In India: What To Expect?", "listicle")]:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.rejection_reason(self.item(title)), reason)

    def test_editorial_lock_keeps_curated_fields(self):
        primary = {"id": "a", "brand": "Xiaomi", "model": "SU7 Ultra",
                   "details": {"powerPs": 1548},
                   "description": {"method": "manual", "en": "x", "de": "y"},
                   "source": {"name": "A", "url": "https://a.example"},
                   "imageUrl": None, "createdAt": "2026-12-27"}
        other = {"id": "b", "brand": "Xiaomi", "model": "SU7",
                 "details": {"powerPs": 392},
                 "description": {"method": "template", "en": "", "de": ""},
                 "source": {"name": "B", "url": "https://b.example"},
                 "imageUrl": "https://img.example/x.jpg",
                 "imageSource": "Xiaomi", "imageCreditUrl": None,
                 "imageOriginalUrl": None, "createdAt": "2026-12-20"}
        kept = crawler._merge_pair(primary, other)
        self.assertEqual(kept["model"], "SU7 Ultra")
        self.assertEqual(kept["details"], {"powerPs": 1548})
        self.assertEqual(kept["imageUrl"], "https://img.example/x.jpg")
        self.assertEqual(len(kept["sources"]), 2)
        # Earliest createdAt survives the editorial lock (drives the
        # app's "new releases added in the last 7 days" count).
        self.assertEqual(kept["createdAt"], "2026-12-20")

    def test_road_models_are_not_rejected(self):
        for title, summary in [
                # Real entry: road SUV + GT3 racer in the same story.
                ("GWM unveils stretched Tank 700 GF as GT3 racer targets "
                 "2027 debut", "A V8 GT3 race car follows in July 2027."),
                # "F150" is a truck, not Formula 1.
                ("Ford F150 Lightning launch in September 2027", ""),
                # WRC-inspired road car going on sale.
                ("Toyota GR Yaris on sale in 2027, WRC-inspired", ""),
                # Named model premiered at a tech conference.
                ("Xiaomi SU7 world premiere at tech conference", ""),
                ("New electric SUV unveiled at conference in 2027", ""),
                ("Rollercoaster-themed special edition SUV launches", "")]:
            with self.subTest(title=title):
                self.assertIsNone(
                    crawler.rejection_reason(self.item(title, summary)))
                self.assertTrue(
                    crawler.looks_like_release(self.item(title, summary)))


class TestBrandProminence(unittest.TestCase):
    SOURCES = [{"brand": "Ferrari", "country": "Italy", "type": "oem"},
               {"brand": "BYD", "country": "China", "type": "oem"}]

    def test_brand_in_title_or_summary_lead(self):
        self.assertEqual(crawler.detect_brand_prominent(
            "BYD Ti 7 launches in 2027", "", self.SOURCES), ("BYD", "China"))
        self.assertEqual(crawler.detect_brand_prominent(
            "New SUV launches in 2027", "BYD will sell it from September.",
            self.SOURCES), ("BYD", "China"))

    def test_brand_only_in_passing_is_rejected(self):
        # Kode28 pattern: Ferrari only as the designer's former employer,
        # deep in the summary -> no attribution at all.
        summary = ("The Kode28 concept debuts in September 2027. " * 8
                   + "Its designer formerly worked at Ferrari.")
        self.assertIsNone(crawler.detect_brand_prominent(
            "Kode28 concept debuts in September 2027", summary, self.SOURCES))

    def test_crawl_skips_passing_brand_mention(self):
        feed = ("<?xml version=\"1.0\"?><rss version=\"2.0\"><channel>"
                "<item><title>Kode28 concept debuts in September 2027</title>"
                "<link>https://example.com/kode</link><description>"
                + "Design details and dimensions follow here. " * 8
                + "The designer formerly worked at Ferrari."
                "</description></item></channel></rss>").encode()
        news = {"brand": "Some Outlet", "country": "Italy", "type": "news",
                "enabled": True, "feedUrl": "https://example.com/feed"}
        original_fetch = crawler.fetch
        crawler.fetch = lambda url, cache: (feed, {})
        try:
            entries, _ = crawler.crawl([news] + self.SOURCES, {}, delay=0,
                                       translate_fn=lambda t, a, b: "x")
        finally:
            crawler.fetch = original_fetch
        self.assertEqual(entries, [])


class TestExtractDetails(unittest.TestCase):
    """Explicit specs only: real 2026-12-26 entry texts plus DE/ZH and
    negative cases (years, screens, top speed, fees, tariffs)."""

    def test_real_audi_nuvolari(self):
        d = crawler.extract_details(
            "Audi presents its first supercar with a high-performance "
            "hybrid powertrain. With 1,001 PS and a top speed of more "
            "than 350 km/h, the Nuvolari is set to become the most "
            "powerful vehicle. Deliveries of the supercar, limited to "
            "499 units, will begin in the first half of 2027.")
        self.assertEqual(d, {"vehicleType": "Supercar", "drivetrain": "HEV",
                             "powerPs": 1001, "powerKw": 736,
                             "highlights": ["Limited to 499 units"]})

    def test_real_byd_ti7_korean_variants(self):
        d = crawler.extract_details(
            "BYD 준대형 SUV Ti7. Ti7은 순수 전기차와 DM-I PHEV 파워트레인 "
            "두 가지 모델이 있다.")
        self.assertEqual(d, {"vehicleType": "SUV",
                             "drivetrain": "BEV + PHEV"})  # no seats stated

    def test_real_mahindra_beacon(self):
        d = crawler.extract_details(
            "Mahindra Beacon 7-Seater EV To Get 5 Screens",
            "Mahindra's new flagship electric SUV could have five screens "
            "inside its cabin when it makes its global debut in Udaipur "
            "on January 11, 2027.")
        self.assertEqual(d, {"vehicleType": "SUV", "drivetrain": "BEV",
                             "seats": 7, "highlights": ["5 screens"]})

    def test_real_tesla_price_beats_headline_and_fees(self):
        d = crawler.extract_details(
            "Tesla Model Y L now costs $64,000, and you'll wait until "
            "spring for one. Tesla's six-seat Model Y L now lists at "
            "$63,990 in the US, $2,000 more than when orders opened. "
            "Add Tesla's $1,390 destination fee and $250 order fee.")
        self.assertEqual(d, {"seats": 6, "price": {"amount": 63990,
                                                   "currency": "USD"}})

    def test_real_porsche_spanish(self):
        d = crawler.extract_details(
            "El nuevo 718 Boxster eléctrico se presentará en 2027. "
            "El descapotable alemán contará con una batería de "
            "800 voltios.")
        self.assertEqual(d, {"vehicleType": "Convertible",
                             "drivetrain": "BEV",
                             "highlights": ["800V architecture"]})

    def test_nothing_stated_nothing_invented(self):
        # Rivian Canada (tariff, no price) and Toyota SxS (bare concept
        # announcement): no type/drivetrain may be inferred.
        self.assertIsNone(crawler.extract_details(
            "Rivian says R2 is coming to Canada in mid-2027, still "
            "without a price. Canada charging a 25% tariff on US-built "
            "cars."))
        self.assertIsNone(crawler.extract_details(
            "SCION BY TOYOTAのコンセプトモデル「SxS Concept」を"
            "東京オートサロン2027で日本初公開"))

    def test_german_full_spec(self):
        d = crawler.extract_details(
            "Siebensitziges Elektro-SUV mit 408 PS, Reichweite von "
            "530 km, ab 45.000 Euro, Level 3 und LiDAR")
        self.assertEqual(d, {"vehicleType": "SUV", "drivetrain": "BEV",
                             "seats": 7, "powerPs": 408, "powerKw": 300,
                             "rangeKm": 530,
                             "price": {"amount": 45000, "currency": "EUR"},
                             "highlights": ["Level 3 autonomy", "LiDAR"]})

    def test_chinese_full_spec(self):
        d = crawler.extract_details(
            "纯电SUV上市，续航700公里，售价19.99万元，最大功率390马力，"
            "7座，激光雷达")
        self.assertEqual(d["vehicleType"], "SUV")
        self.assertEqual(d["drivetrain"], "BEV")
        self.assertEqual(d["seats"], 7)
        self.assertEqual(d["powerPs"], 390)
        self.assertEqual(d["rangeKm"], 700)
        self.assertEqual(d["price"], {"amount": 199900, "currency": "CNY"})
        self.assertEqual(d["highlights"], ["LiDAR"])

    def test_cng_natural_gas_drivetrain(self):
        # Timo 2026-12-31: Renault Triber Turbo CNG (India) — CNG is
        # natural gas; the petrol mention is the same bi-fuel engine.
        d = crawler.extract_details(
            "Renault Triber Turbo CNG Launch In January 2027",
            "factory-fitted CNG kit with the Turbo Petrol engine")
        self.assertEqual(d["drivetrain"], "CNG")
        d = crawler.extract_details("Erdgas-Version angekündigt")
        self.assertEqual(d["drivetrain"], "CNG")

    def test_chinese_reev_phev_and_electric_range(self):
        self.assertEqual(
            crawler.extract_details("增程版与插混版同时发布")["drivetrain"],
            "PHEV + REEV")
        # 纯电续航 = a PHEV's electric range, not a BEV variant.
        d = crawler.extract_details("插混SUV，纯电续航200km")
        self.assertEqual(d["drivetrain"], "PHEV")
        self.assertEqual(d["rangeKm"], 200)

    def test_kw_conversion_and_charging_excluded(self):
        d = crawler.extract_details(
            "150 kW Ladeleistung, Motor leistet 210 kW, Batterie 82 kWh")
        self.assertEqual((d["powerPs"], d["powerKw"]), (286, 210))
        d = crawler.extract_details("350-kW DC fast charging, 500 hp, "
                                    "300 miles of range")
        self.assertEqual((d["powerPs"], d["powerKw"], d["rangeKm"]),
                         (507, 373, 483))

    def test_ambiguous_numbers_stay_out(self):
        d = crawler.extract_details(
            "2027 model with 5 screens, top speed 350 km/h, 25% tariff, "
            "$1,390 destination fee, $2,000 more than before")
        self.assertEqual(d, {"highlights": ["5 screens"]})

    def test_price_formats(self):
        self.assertEqual(crawler.extract_details("from £29,995")["price"],
                         {"amount": 29995, "currency": "GBP"})
        self.assertEqual(crawler.extract_details("priced at $45k")["price"],
                         {"amount": 45000, "currency": "USD"})
        self.assertEqual(
            crawler.extract_details("Preis ab 45.000 €")["price"],
            {"amount": 45000, "currency": "EUR"})

    def test_price_approx_and_range(self):
        self.assertEqual(
            crawler.extract_details(
                "priced from approx. €40,000 to €45,000")["price"],
            {"amount": 40000, "currency": "EUR", "approx": True,
             "amountMax": 45000})
        self.assertEqual(
            crawler.extract_details("售价约25万-30万元")["price"],
            {"amount": 250000, "currency": "CNY", "approx": True,
             "amountMax": 300000})
        self.assertEqual(
            crawler.extract_details("priced at $40k-$45k")["price"],
            {"amount": 40000, "currency": "USD", "amountMax": 45000})

    def test_price_japanese_yen(self):
        self.assertEqual(crawler.extract_details("価格は450万円")["price"],
                         {"amount": 4500000, "currency": "JPY"})
        self.assertEqual(
            crawler.extract_details("around ¥3,500,000 JPY")["price"],
            {"amount": 3500000, "currency": "JPY", "approx": True})

    def test_exchange_rates_parse_and_reject(self):
        parsed = crawler.parse_exchange_rates(
            {"date": "2026-12-24",
             "rates": {"USD": 1.0695, "CNY": 7.1433, "JPY": 173.21,
                       "GBP": 0.83718}})
        self.assertEqual(parsed["base"], "EUR")
        self.assertEqual(parsed["rates"]["EUR"], 1)
        self.assertEqual(parsed["rates"]["JPY"], 173.21)
        self.assertIsNone(crawler.parse_exchange_rates({"rates": {"USD": 1.1}}))
        self.assertIsNone(crawler.parse_exchange_rates(
            {"rates": {"USD": -1, "CNY": 7, "JPY": 170, "GBP": 0.8}}))
        # Conversion arithmetic the frontend performs (EUR base).
        eur = 250000 / parsed["rates"]["CNY"]
        self.assertAlmostEqual(eur, 34997, delta=2)

    def test_no_false_drivetrain(self):
        self.assertIsNone(crawler.extract_details(
            "Kia EV4 premiere in 2027"))  # model name is not a spec
        self.assertIsNone(crawler.extract_details(
            "electric mirrors and electric windows"))
        # Plug-in hybrid must not also count as generic HEV.
        self.assertEqual(
            crawler.extract_details("plug-in hybrid SUV")["drivetrain"],
            "PHEV")

    def test_highlights(self):
        d = crawler.extract_details(
            "seven-seat MPV, Level 2+ driver assistance, AI cockpit, "
            "battery swap, all-wheel drive")
        self.assertEqual(d["seats"], 7)
        self.assertEqual(d["vehicleType"], "MPV")
        self.assertEqual(d["highlights"],
                         ["Level 2+ autonomy", "AI cockpit",
                          "Battery swap", "All-wheel drive"])


class TestPressImages(unittest.TestCase):
    """Rights gate: OEM press + official YouTube images only; news
    photos are never hotlinked, article pages never scraped."""

    MEDIA_RSS = b"""<?xml version="1.0"?>
    <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
    <channel><item><title>World premiere SUV September 2027</title>
    <link>https://example.com/a</link><description>x</description>
    <media:content url="https://example.com/press.jpg" medium="image"/>
    </item></channel></rss>"""

    def test_feed_image_extraction(self):
        item = crawler.parse_feed(self.MEDIA_RSS)[0]
        self.assertEqual(item["image"], "https://example.com/press.jpg")
        thumb = crawler.parse_feed(
            b"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
            <channel><item><title>t</title><link>https://e.com</link>
            <media:thumbnail url="https://e.com/t.jpg"/></item>
            </channel></rss>""")[0]
        self.assertEqual(thumb["image"], "https://e.com/t.jpg")
        enclosure = crawler.parse_feed(
            b"""<rss version="2.0"><channel><item><title>t</title>
            <link>https://e.com</link>
            <enclosure url="https://e.com/p.png" type="image/png"/>
            </item></channel></rss>""")[0]
        self.assertEqual(enclosure["image"], "https://e.com/p.png")

    def test_youtube_feed_thumbnail(self):
        feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"
          xmlns:yt="http://www.youtube.com/xml/schemas/2015"
          xmlns:media="http://search.yahoo.com/mrss/">
          <entry><title>Premiere</title>
          <link rel="alternate" href="https://www.youtube.com/watch?v=abc123XYZ_-"/>
          <yt:videoId>abc123XYZ_-</yt:videoId>
          <media:group><media:thumbnail
            url="https://i.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg"/>
          </media:group></entry></feed>"""
        item = crawler.parse_feed(feed)[0]
        self.assertEqual(item["image"],
                         "https://i.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg")

    def test_rights_gate_by_source_type(self):
        item = {"link": "https://example.com/a",
                "image": "https://example.com/press.jpg"}
        self.assertEqual(crawler.press_image({"type": "oem"}, item),
                         "https://example.com/press.jpg")
        self.assertIsNone(crawler.press_image({"type": "news"}, item))
        # Social counts only as official YouTube.
        self.assertIsNone(crawler.press_image({"type": "social"}, item))
        yt = {"link": "https://www.youtube.com/watch?v=abc123XYZ_-",
              "image": None}
        self.assertEqual(
            crawler.press_image({"type": "social"}, yt),
            "https://i.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg")
        self.assertIsNone(crawler.press_image({"type": "news"}, yt))

    def test_youtube_thumbnail_from_stored_url(self):
        for url in ("https://www.youtube.com/watch?v=abc123XYZ_-&t=3",
                    "https://youtu.be/abc123XYZ_-",
                    "https://www.youtube.com/shorts/abc123XYZ_-"):
            self.assertEqual(crawler.youtube_thumbnail(url),
                             "https://i.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg")
        self.assertIsNone(crawler.youtube_thumbnail(
            "https://www.audi.com/en/media-releases/x-18001"))

    # Fixture shaped like an Audi press-release page: og:image on the
    # uploads CDN, twitter:image as a later fallback.
    AUDI_PAGE = """<!doctype html><html><head>
      <meta property="og:title" content="Audi presents its first supercar">
      <meta name="twitter:image" content="https://uploads.audi.com/tw.jpg">
      <meta property="og:image"
            content="https://uploads.audi.com/content/dam/audi/A263143_blog.jpg">
      </head><body>press release</body></html>"""
    AUDI_SOURCE = {"brand": "Audi", "country": "Germany", "type": "oem",
                   "homepageUrl": "https://www.audi-mediacenter.com/en",
                   "feedUrl": "https://www.audi.com/en/feeds/media-releases"}

    def test_extract_og_image_prefers_og_over_twitter(self):
        self.assertEqual(
            crawler.extract_og_image(self.AUDI_PAGE,
                                     "https://www.audi.com/en/x-18001"),
            "https://uploads.audi.com/content/dam/audi/A263143_blog.jpg")
        rel = '<meta property="og:image" content="/img/press.jpg">'
        self.assertEqual(
            crawler.extract_og_image(rel, "https://www.audi.com/en/x"),
            "https://www.audi.com/img/press.jpg")
        tw = '<meta name="twitter:image" content="https://e.com/t.jpg">'
        self.assertEqual(crawler.extract_og_image(tw, "https://e.com/"),
                         "https://e.com/t.jpg")
        self.assertIsNone(crawler.extract_og_image("<html></html>",
                                                   "https://e.com/"))

    def test_official_domain_gate(self):
        # Article on the feed's domain (audi.com) counts even though the
        # homepage is audi-mediacenter.com; lookalike/news domains do not.
        self.assertTrue(crawler.is_official_url(
            self.AUDI_SOURCE, "https://www.audi.com/en/media-releases/x"))
        self.assertTrue(crawler.is_official_url(
            self.AUDI_SOURCE, "https://uploads.audi.com/a.jpg"))
        self.assertFalse(crawler.is_official_url(
            self.AUDI_SOURCE, "https://audi.com.evil.example/x"))
        self.assertFalse(crawler.is_official_url(
            self.AUDI_SOURCE, "https://www.electrek.co/x"))

    def test_fetch_og_image_never_fetches_news_or_foreign(self):
        # News sources and off-domain links return None without a request
        # (these URLs would fail/hang if actually fetched).
        item = {"link": "https://www.audi.com/en/media-releases/x-18001"}
        self.assertIsNone(crawler.fetch_og_image(
            {"type": "news", "homepageUrl": "https://www.audi.com"}, item))
        self.assertIsNone(crawler.fetch_og_image(
            self.AUDI_SOURCE, {"link": "https://example.com/not-official"}))

    def test_merge_backfills_details_and_youtube_image_only(self):
        existing = {"schemaVersion": 1, "releases": [
            {"id": "yt-1", "brand": "Audi", "model": "X", "isDemo": False,
             "releaseDate": {"start": "2027-01-01"}, "details": None,
             "imageUrl": None,
             "source": {"name": "Audi (YouTube)",
                        "url": "https://www.youtube.com/watch?v=abc123XYZ_-"},
             "description": {"original": "Electric SUV with 300 PS"}},
            {"id": "news-1", "brand": "BYD", "model": "Y", "isDemo": False,
             "releaseDate": {"start": "2027-02-01"},
             "details": {"seats": 5},  # editorial: never overwritten
             "imageUrl": None,
             "source": {"name": "Outlet", "url": "https://example.com/y"},
             "description": {"original": "Seven-seat SUV"}},
            {"id": "demo-1", "brand": "NIO", "model": "Z", "isDemo": True,
             "releaseDate": {"start": "2027-03-01"}, "details": None,
             "imageUrl": None, "source": {"name": "Demo", "url": None},
             "description": {"original": "Electric SUV"}}]}
        merged = crawler.merge(existing, [])
        by_id = {r["id"]: r for r in merged["releases"]}
        self.assertEqual(by_id["yt-1"]["details"]["powerPs"], 300)
        self.assertEqual(by_id["yt-1"]["imageUrl"],
                         "https://i.ytimg.com/vi/abc123XYZ_-/hqdefault.jpg")
        self.assertEqual(by_id["yt-1"]["imageSource"], "Audi (YouTube)")
        self.assertEqual(by_id["news-1"]["details"], {"seats": 5})
        self.assertIsNone(by_id["news-1"]["imageUrl"])  # no scraping
        self.assertIsNone(by_id["demo-1"]["details"])  # demo untouched


class TestCurrentDataQualityGate(unittest.TestCase):
    """The shipped data must satisfy the gate: real entries only (demo
    entries were removed on 2026-12-26 and live on as a test fixture),
    confidence + sources[] on every entry, no duplicates, and every
    entry still passing rejection + prominent-brand detection."""

    @classmethod
    def setUpClass(cls):
        import json as _json
        root = Path(__file__).resolve().parents[2]
        cls.data = _json.loads(
            (root / "data" / "releases.json").read_text(encoding="utf-8"))
        cls.releases = cls.data["releases"]
        cls.demo_fixture = _json.loads(
            (Path(__file__).resolve().parent / "fixtures"
             / "demo_releases.json").read_text(encoding="utf-8"))["releases"]
        cls.sources = _json.loads(
            (root / "backend" / "sources.json").read_text(encoding="utf-8")
        )["sources"]

    def test_no_demo_entries_in_live_data(self):
        self.assertTrue(self.releases)
        self.assertFalse(any(r["isDemo"] for r in self.releases))
        self.assertIn("Real entries only", self.data["note"])

    def test_demo_fixture_keeps_removed_entries(self):
        # The 14 removed demo entries: confidence null, phase unknown
        # (their originals were bare date phrases), never shipped.
        self.assertEqual(len(self.demo_fixture), 14)
        for r in self.demo_fixture:
            self.assertTrue(r["isDemo"])
            self.assertIsNone(r["confidence"])
            self.assertEqual(r["eventPhase"], "unknown")

    def test_per_entry_gate_violations_none(self):
        # Single source of truth: crawler.gate_violations() is what
        # merge() sanitation drops on, so per-entry junk can never
        # again pass sanitation and then fail this gate (2026-12-28:
        # details unioned from a merged twin, feed-declared photos
        # without credit URL, brand-undetectable headlines).
        for r in self.releases:
            with self.subTest(entry=f"{r['brand']} {r['model']}"):
                self.assertEqual(
                    crawler.gate_violations(r, self.sources), [])
        nuvolari = next(r for r in self.releases
                        if r["brand"] == "Audi" and r["model"] == "Nuvolari")
        self.assertIsNone(nuvolari["releaseKind"])
        self.assertEqual(nuvolari["eventPhase"], "deliveries")
        self.assertEqual(nuvolari["details"]["powerPs"], 1001)
        # Official Audi press photo (og:image of the press release,
        # backfilled 2026-12-26; crawler fetches it for new OEM entries).
        self.assertTrue("uploads.audi.com" in nuvolari["imageUrl"]
                        or nuvolari["imageUrl"].startswith("assets/photos/"))
        self.assertEqual(nuvolari["imageSource"], "Audi")
        self.assertIn("audi.com/en/media-releases",
                      nuvolari["imageCreditUrl"])

    def test_gate_accepts_parent_brand_for_sub_brand(self):
        # "BYD Shark" headline, Fangchengbao entry (2026-12-30):
        # naming the parent is correct attribution, not a mismatch.
        # An unrelated detected brand still mismatches.
        self.assertTrue(crawler._is_parent_brand("Fangchengbao", "BYD"))
        self.assertTrue(crawler._is_parent_brand("Firefly", "NIO"))
        self.assertTrue(crawler._is_parent_brand("AITO", "HIMA"))
        self.assertTrue(crawler._is_parent_brand("Nevo", "Changan"))
        self.assertFalse(crawler._is_parent_brand("Fangchengbao",
                                                  "Toyota"))
        self.assertFalse(crawler._is_parent_brand("BYD", "Fangchengbao"))

    def test_no_duplicates_in_current_data(self):
        _deduped, merged = crawler.dedupe_releases(self.releases)
        self.assertEqual(merged, 0)

    def test_no_duplicate_ids_in_current_data(self):
        ids = [r["id"] for r in self.releases]
        self.assertEqual(len(ids), len(set(ids)))

class TestClassifyVariant(unittest.TestCase):
    def variant(self, title, summary="", model=""):
        return crawler.classify_variant(title, summary, model)

    def test_police_derivative(self):
        self.assertEqual(
            self.variant("Rivian R2 becomes a police SUV",
                         "the world's first Rivian R2 police vehicle", "R2"),
            ("derivative", "police"))
        self.assertEqual(
            self.variant("VW ID.4 als Polizeifahrzeug vorgestellt"),
            ("derivative", "police"))

    def test_long_wheelbase(self):
        self.assertEqual(
            self.variant("Tesla Model Y L", "six-seat Model Y L", "Model Y L"),
            ("derivative", "long_wheelbase"))
        self.assertEqual(
            self.variant("全新宝马5系加长版上市"),
            ("derivative", "long_wheelbase"))
        # Bare L suffix without long/seat wording is not enough.
        self.assertEqual(self.variant("Some Car L launched", "", "Car L"),
                         (None, None))

    def test_performance_facelift_special_body(self):
        self.assertEqual(
            self.variant("Tank 700 GF", "first model in its new GF "
                         "performance line", "Tank 700 GF"),
            ("derivative", "performance"))
        self.assertEqual(self.variant("Golf facelift debuts in 2027"),
                         ("derivative", "facelift"))
        self.assertEqual(self.variant("MX-5 special edition announced"),
                         ("derivative", "special_edition"))
        self.assertEqual(self.variant("Octavia wagon version revealed"),
                         ("derivative", "body_variant"))
        self.assertEqual(self.variant("S-Klasse als gepanzerte Version"),
                         ("derivative", "special_vehicle"))
        # Alpina = performance derivative of a BMW model by definition,
        # even when marketed as a standalone brand (B7/XB7, Timo 2026-12-26).
        self.assertEqual(
            self.variant("BMW ALPINA B7 sedan will make its debut in 2027"),
            ("derivative", "performance"))

    def test_new_model_and_unknown(self):
        self.assertEqual(self.variant("All-new Zeekr 9X unveiled"),
                         ("new_model", None))
        self.assertEqual(self.variant("全新车型小鹏G7正式发布"),
                         ("new_model", None))
        # No variant signal -> unmarked, never forced.
        self.assertEqual(self.variant("BYD Ti 7 launches in Korea"),
                         (None, None))
        # GT as a plain model name is not a performance derivative.
        self.assertEqual(self.variant("New GT coupe debuts", "", "GT"),
                         (None, None))


class TestPhotoLocalisation(unittest.TestCase):
    def test_resize_photo_bytes(self):
        try:
            import io
            from PIL import Image
        except Exception:
            self.skipTest("Pillow not installed")
        buf = io.BytesIO()
        Image.new("RGB", (2400, 1200), (200, 30, 30)).save(buf, "PNG")
        out = crawler.resize_photo_bytes(buf.getvalue())
        self.assertIsNotNone(out)
        img = Image.open(io.BytesIO(out))
        self.assertEqual(img.size, (1200, 600))
        self.assertEqual(img.format, "JPEG")
        # Never upscales; undecodable bytes -> None (remote fallback).
        small = io.BytesIO()
        Image.new("RGB", (600, 400)).save(small, "JPEG")
        self.assertEqual(
            Image.open(io.BytesIO(
                crawler.resize_photo_bytes(small.getvalue()))).size,
            (600, 400))
        self.assertIsNone(crawler.resize_photo_bytes(b"not an image"))

    def test_localize_images_idempotent_and_fallback(self):
        import tempfile
        releases = [
            {"id": "crawl-abc", "imageUrl": "https://oem.example/big.jpg"},
            {"id": "crawl-def", "imageUrl": "https://oem.example/bad.jpg"},
            {"id": "crawl-ghi", "imageUrl": "assets/photos/crawl-ghi.jpg"},
            {"id": "crawl-jkl", "imageUrl": None},
        ]
        downloads = []
        def fake_download(url):
            downloads.append(url)
            return b"bytes" if "big" in url else None
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"
            changed = crawler.localize_images(
                releases, photos, download_fn=fake_download,
                resize_fn=lambda data: b"jpeg-bytes")
            self.assertEqual(changed, 1)
            self.assertEqual(releases[0]["imageUrl"],
                             "assets/photos/crawl-abc.jpg")
            self.assertEqual(releases[0]["imageOriginalUrl"],
                             "https://oem.example/big.jpg")
            self.assertTrue((photos / "crawl-abc.jpg").exists())
            # Failure keeps remote URL; already-local untouched.
            self.assertEqual(releases[1]["imageUrl"],
                             "https://oem.example/bad.jpg")
            # Editorial replacement: a remote imageUrl re-downloads and
            # overwrites the old local file (2026-12-28 motif fixes).
            releases[0]["imageUrl"] = "https://oem.example/big.jpg"
            downloads.clear()
            self.assertEqual(crawler.localize_images(
                releases, photos, download_fn=fake_download,
                resize_fn=lambda data: b"x"), 1)
            self.assertIn("https://oem.example/big.jpg", downloads)
            self.assertEqual((photos / "crawl-abc.jpg").read_bytes(), b"x")

    def test_localize_missing_local_file_redownloads_original(self):
        # 2026-12-28: local path not in repo (404 live) must not be
        # skipped forever; original-only entries get a displayable URL.
        import tempfile
        releases = [
            {"id": "manual-x", "imageUrl": "assets/photos/manual-x.jpg",
             "imageOriginalUrl": "https://oem.example/x.jpg"},
            {"id": "manual-y", "imageUrl": None,
             "imageOriginalUrl": "https://oem.example/y.jpg"},
            {"id": "manual-z", "imageUrl": "assets/photos/manual-z.jpg",
             "imageOriginalUrl": "https://oem.example/z.jpg"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"; photos.mkdir()
            (photos / "manual-z.jpg").write_bytes(b"present")
            changed = crawler.localize_images(
                releases, photos, download_fn=lambda u: b"bytes",
                resize_fn=lambda data: b"jpeg")
            self.assertEqual(changed, 2)
            self.assertTrue((photos / "manual-x.jpg").exists())
            self.assertTrue((photos / "manual-y.jpg").exists())
            self.assertEqual((photos / "manual-z.jpg").read_bytes(),
                             b"present")

    def test_og_image_prefers_large_landscape_over_small_logo(self):
        page = """<html><head>
          <meta property="og:image" content="https://oem.example/logo.png">
          <meta property="og:image:width" content="200">
          <meta property="og:image:height" content="200">
          </head><body>
          <img src="https://oem.example/press-hero.jpg"
               srcset="https://oem.example/press-hero-800.jpg 800w,
                       https://oem.example/press-hero-1920.jpg 1920w"
               width="1920" height="1080">
          </body></html>"""
        self.assertEqual(
            crawler.extract_og_image(page, "https://oem.example/press"),
            "https://oem.example/press-hero-1920.jpg")
        # A proper large og:image still wins over body images.
        page2 = page.replace("logo.png", "hero.jpg").replace(
            'content="200"', 'content="1600"', 1)
        self.assertEqual(
            crawler.extract_og_image(page2, "https://oem.example/press"),
            "https://oem.example/hero.jpg")

    def test_og_image_penalizes_person_fleet_teaser_motifs(self):
        # Timo 2026-12-28: person foreground / fleet / teaser crops lose
        # against a clean single-car shot, but still win when alone.
        page = """<html><head>
          <meta property="og:image"
                content="https://oem.example/ceo-on-stage.jpg">
          <meta property="og:image:width" content="1920">
          <meta property="og:image:height" content="1080">
          </head><body>
          <img src="https://oem.example/model-front-three-quarter.jpg"
               width="1600" height="900" alt="Model front">
          </body></html>"""
        self.assertEqual(
            crawler.extract_og_image(page, "https://oem.example/press"),
            "https://oem.example/model-front-three-quarter.jpg")
        for bad in ("fleet-arrived-at-port.jpg", "model-teaser.jpg",
                    "badge-closeup.jpg"):
            page2 = page.replace("ceo-on-stage.jpg", bad)
            self.assertEqual(
                crawler.extract_og_image(page2, "https://oem.example/press"),
                "https://oem.example/model-front-three-quarter.jpg", bad)
        # Penalty, not ban: the only candidate is still returned.
        only = page.split("</head>")[0] + "</head><body></body></html>"
        self.assertEqual(
            crawler.extract_og_image(only, "https://oem.example/press"),
            "https://oem.example/ceo-on-stage.jpg")

class TestFunnelFixes(unittest.TestCase):
    """2026-12-26 diagnosis: YouTube summaries, native-script brands,
    missing languages, VW Golf collision, TBA entries."""

    def test_youtube_media_description_is_summary(self):
        feed = b"""<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:media="http://search.yahoo.com/mrss/"
              xmlns:yt="http://www.youtube.com/xml/schemas/2015">
          <entry><title>Audi A2 e-tron reveal</title>
            <link rel="alternate" href="https://www.youtube.com/watch?v=abc123XYZ_-"/>
            <published>2026-12-20T10:00:00+00:00</published>
            <yt:videoId>abc123XYZ_-</yt:videoId>
            <media:group><media:description>World premiere in March 2027.
            </media:description></media:group></entry></feed>"""
        items = crawler.parse_feed(feed)
        self.assertIn("March 2027", items[0]["summary"])

    def test_native_script_brand_aliases(self):
        sources = [{"brand": b, "country": c, "type": "oem"}
                   for b, c in [("BYD", "China"), ("Toyota", "Japan"),
                                ("Hyundai", "South Korea"),
                                ("Lamborghini", "Italy")]]
        self.assertEqual(crawler.detect_brand("比亚迪钛7即将上市", sources)[0], "BYD")
        self.assertEqual(
            crawler.detect_brand("新型トヨタ『GRセリカ』世界初公開", sources)[0],
            "Toyota")
        self.assertEqual(
            crawler.detect_brand("현대 신형 투싼 출시 예정", sources)[0],
            "Hyundai")
        self.assertEqual(
            crawler.detect_brand("ランボルギーニ新モデル発表", sources)[0],
            "Lamborghini")

    def test_missing_language_keywords(self):
        for title in ("Стильный хэтчбек Chery QQ5 готовится к премьере",
                      "Volvo bekräftar nya elbilen EX50 – kommer nästa år",
                      "Škoda Epiq má premiéru v roce 2027",
                      "Bentley Torcal: toutes les nouveautés à venir"):
            self.assertTrue(crawler.looks_like_release(
                {"title": title, "summary": ""}), title)

    def test_vw_golf_is_not_corporate_noise(self):
        self.assertTrue(crawler.looks_like_release(
            {"title": "World premiere of the new Golf GTI in 2027",
             "summary": ""}))
        self.assertFalse(crawler.looks_like_release(
            {"title": "Audi golf tournament sponsorship announced",
             "summary": ""}))

    def test_tba_release_date_rules(self):
        from datetime import date, timedelta
        today = date(2026, 12, 26)
        recent = (today - timedelta(days=3)).isoformat() + "T10:00:00+00:00"
        item = {"title": "Chery QQ5 EV revealed in official images",
                "summary": "Ahead of launch in China.",
                "published": recent}
        result = crawler.tba_release_date(item, today)
        self.assertEqual(result["precision"], "tba")
        self.assertEqual(result["label"], "Date TBA")
        # Past-tense launch-day news and archive items stay out.
        item["title"] = "Chery QQ5 EV officially launched today"
        item["summary"] = "Pre-sale prices announced."
        self.assertIsNone(crawler.tba_release_date(item, today))
        item["title"] = "Chery QQ5 EV teaser"
        item["published"] = "2025-01-01T10:00:00+00:00"
        self.assertIsNone(crawler.tba_release_date(item, today))
        # No future signal -> no TBA entry.
        item["published"] = recent
        item["title"] = "Chery QQ5 EV details"
        item["summary"] = "Some specifications."
        self.assertIsNone(crawler.tba_release_date(item, today))


class TestModelCleanupGuards(unittest.TestCase):
    """2026-12-26 cleanup: headline fragments became models. Extraction
    must clean them to the real model or return "" (candidate skipped)."""

    CASES = [
        # Sub-brand model named after the parent / possessive fragment.
        ("BYD to launch Denza Z electric supercar in China", "BYD",
         "Denza Z"),
        ("BYD's Denza Z to launch on December 29", "BYD", "Denza Z"),
        ("Denza Z electric supercar to launch in China", "Denza",
         "Denza Z"),
        # Native-script long strings with a Latin/digit token inside.
        ("长城ORA 5混动版马来西亚上市 售10.68万林吉特", "ORA", "ORA 5 HEV"),
        ("宝马5系曜影限量2000台上市，售价46.8万元", "BMW", "5 Series"),
        ("新宝马i3广州车展上市：24.99万元起", "BMW", "i3"),
        # Known native model aliases.
        ("首批神行者8国际左舵版发运中东，计划2027年1月上市", "Chery",
         "Freelander 8"),
        ("比亚迪海洋网首款旗舰MPV海鲸全球首秀，预计明年一季度上市",
         "BYD", "Haijing"),
        ("魏牌二代蓝山开启预售，28.98万元起", "Wey", "Lanshan"),
        ("ランボルギーニ「レヴエルト SV」を国内一般初公開",
         "Lamborghini", "Revuelto SV"),
        ("新型トヨタ『GRセリカ』発表予告", "Toyota", "GR Celica"),
        # Capitalised model word right after the brand (ID/EN headlines).
        ("Suzuki Fronx Terbaru Kepergok Dites Lagi, Kini Wujudnya",
         "Suzuki", "Fronx"),
        ("Mahindra Beacon Electric SUV To Be Unveiled", "Mahindra",
         "Beacon"),
        ("Mahindra Beacon 7-Seater EV To Get 5 Screens", "Mahindra",
         "Beacon"),
        ("All-New Honda CR-V to Go 100% Hybrid Next Year", "Honda",
         "CR-V"),
        ("Geely to have more than 1,000 E5s in Canada", "Geely", "E5"),
        ("Updated Zeekr 009 Guanghui launched", "Zeekr", "009 Guanghui"),
    ]
    REJECTED = [
        # Quoted Korean slogan headline, no model token.
        ('"스타리아·카니발 다 비켜라"... 7만 대 판매 목표', "Kia"),
        # Italian roundup: no single model.
        ("Novità 2027 Lancia, i nuovi modelli in arrivo", "Lancia"),
        # Indonesian generic announcement: "will launch an electric car".
        ("Awal 2027, Subaru Bakal Luncurkan Mobil Listrik", "Subaru"),
        # Long native-script headlines without a known alias.
        ("현대차그룹, 아틀라스와 로보택시가 만나는 모셔널 마케팅 티저",
         "Hyundai"),
        ("比亚迪后奇瑞也将杀入日本车腹地！联手日企进军K-Car市场", "BYD"),
        # ALL-CAPS headline fragments / generic venture news.
        ("BLACK BADGE SPECTRE AIRSPEED PRIVATE COLLECTION", "Rolls-Royce"),
        ("Japan-China Automotive Venture Sets EV Kei Car for 2027",
         "Chery"),
        ("World premiere of the new SUV in September 2027", "Toyota"),
    ]

    def test_headline_fragments_cleaned(self):
        for title, brand, expected in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.model_from_title(title, brand), expected)

        # OEM title that never names the model: summary lead rescues it.
        self.assertEqual(crawler.model_from_title(
            "Audi presents its first supercar with a hybrid powertrain",
            "Audi",
            "With the Nuvolari, Audi is unveiling its first supercar."),
            "Nuvolari")

    def test_no_clean_model_rejected(self):
        for title, brand in self.REJECTED:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.model_from_title(title, brand), "")

    def test_clean_model_validation(self):
        clean = crawler._clean_model
        self.assertEqual(clean("to launch Denza Z electric supercar",
                               "BYD"), "")
        self.assertEqual(clean("'s Denza Z", "BYD"), "Denza Z")
        self.assertEqual(clean("Novità 2027 Lancia, i nuovi modelli",
                               "Lancia"), "")
        self.assertEqual(clean("长城ORA 5混动版马来西亚", "ORA"), "")
        self.assertEqual(clean("Beacon Electric SUV", "Mahindra"),
                         "Beacon")
        self.assertEqual(clean("E5s", "Geely"), "E5")
        self.assertEqual(clean("All-New Honda CR-V", "Honda"), "CR-V")
        self.assertEqual(clean("Zeekr 009", "Zeekr"), "009")
        # >4 words / quotes / headline verbs never pass.
        self.assertEqual(clean("One Two Three Four Five", "Acme"), "")
        self.assertEqual(clean('"Quoted Slogan Here"', "Acme"), "")


class TestBrandNormalization(unittest.TestCase):
    SOURCES = [
        {"brand": "BYD", "country": "China", "type": "oem"},
        {"brand": "Denza", "country": "China", "type": "oem"},
        {"brand": "Great Wall / Haval", "country": "China", "type": "oem"},
        {"brand": "Ora", "country": "China", "type": "oem"},
        {"brand": "Xiaomi Auto", "country": "China", "type": "oem"},
        {"brand": "BMW", "country": "Germany", "type": "oem"},
        {"brand": "Hongqi", "country": "China", "type": "oem"},
        {"brand": "Freelander", "country": "China", "type": "oem"},
    ]

    def test_sub_brand_model_determines_brand(self):
        self.assertEqual(crawler.detect_brand(
            "BYD to launch Denza Z electric supercar", self.SOURCES),
            ("Denza", "China"))
        self.assertEqual(crawler.detect_brand(
            "BYD's Denza Z to launch on December 29", self.SOURCES),
            ("Denza", "China"))
        self.assertEqual(crawler.detect_brand(
            "长城ORA 5混动版马来西亚上市", self.SOURCES), ("ORA", "China"))
        # Parent model is the subject; Denza only mentioned after it.
        self.assertEqual(crawler.detect_brand(
            "BYD Seal 08 to launch, following Denza Z", self.SOURCES),
            ("BYD", "China"))

    def test_canonical_display_names(self):
        self.assertEqual(crawler.detect_brand(
            "Xiaomi SU7 Ultra to launch in 2027", self.SOURCES),
            ("Xiaomi", "China"))
        self.assertEqual(crawler.detect_brand(
            "新款小米 SU7 Ultra 预计发布", self.SOURCES),
            ("Xiaomi", "China"))
        self.assertEqual(crawler.detect_brand(
            "Ora 5 HEV launches in Malaysia", self.SOURCES),
            ("ORA", "China"))
        self.assertEqual(crawler.normalize_brand_name("Xiaomi Auto"),
                         "Xiaomi")
        self.assertEqual(crawler.normalize_brand_name("Ora"), "ORA")

    def test_native_alias_glued_to_model_code(self):
        self.assertEqual(crawler.detect_brand(
            "新宝马i3广州车展上市", self.SOURCES), ("BMW", "Germany"))
        self.assertEqual(crawler.detect_brand(
            "红旗EHS4澳大利亚开启预售", self.SOURCES),
            ("Hongqi", "China"))
        self.assertEqual(crawler.detect_brand(
            "首批神行者8国际左舵版发运中东", self.SOURCES),
            ("Freelander", "China"))


class TestDuplicateCleanupPairs(unittest.TestCase):
    """The exact duplicate pairs found in the 2026-12-26 cleanup."""

    def entry(self, id_, brand, model, start, end, precision="month",
              kind=None, market=None, phase=None):
        return {"id": id_, "brand": brand, "brandCountry": "China",
                "model": model, "isDemo": False, "releaseKind": kind,
                "market": market, "eventPhase": phase,
                "releaseDate": {"start": start, "end": end,
                                "precision": precision, "label": "x"},
                "source": {"name": id_, "url": f"https://example.com/{id_}"},
                "sources": [{"name": id_,
                             "url": f"https://example.com/{id_}"}]}

    def assert_merges(self, a, b):
        deduped, merged = crawler.dedupe_releases([a, b])
        self.assertEqual((len(deduped), merged), (1, 1),
                         f"{a['brand']} {a['model']} vs "
                         f"{b['brand']} {b['model']}")
        self.assertEqual(len(deduped[0]["sources"]), 2)
        return deduped[0]

    def test_cleanup_pairs_merge(self):
        # Denza Z late December vs 29 December, parent vs sub-brand,
        # headline-fragment models on both sides.
        kept = self.assert_merges(
            self.entry("a", "BYD", "to launch Denza Z electric supercar",
                       "2026-12-21", "2026-12-31", "part_of_year",
                       "market_premiere", {"code": "CN", "label": "China"},
                       "premiere"),
            self.entry("b", "BYD", "'s Denza Z", "2026-12-29",
                       "2026-12-29", "day", None, None, "launch"))
        self.assertEqual((kept["brand"], kept["model"]),
                         ("Denza", "Denza Z"))
        self.assertEqual(kept["releaseDate"]["start"], "2026-12-29")
        # Freelander 8 January vs H1, premiere vs deliveries, ME vs none.
        self.assert_merges(
            self.entry("a", "Chery", "Freelander 8", "2027-01-01",
                       "2027-01-31", "month", "market_premiere",
                       {"code": "ME", "label": "Middle East"}, "premiere"),
            self.entry("b", "Chery",
                       "首批神行者8国际左舵版发运中东，计划2027年1",
                       "2027-01-01", "2027-06-30", "half", None, None,
                       "deliveries"))
        # ID. Tiguan Q1 world premiere vs Early showcar, same period.
        kept = self.assert_merges(
            self.entry("a", "Volkswagen", "ID. Tiguan", "2027-01-01",
                       "2027-03-31", "quarter", "world_premiere", None,
                       "premiere"),
            self.entry("b", "Volkswagen", "ID. Tiguan", "2027-01-01",
                       "2027-03-31", "part_of_year", "showcar", None,
                       "premiere"))
        self.assertEqual(kept["releaseKind"], "world_premiere")
        # Zeekr 001 launch vs deliveries, same day.
        self.assert_merges(
            self.entry("a", "Zeekr", "001", "2027-01-08", "2027-01-08",
                       "day", None, None, "launch"),
            self.entry("b", "Zeekr", "001", "2027-01-08", "2027-01-08",
                       "day", None, None, "deliveries"))
        # Mahindra Beacon vs Beacon Electric SUV, same day.
        kept = self.assert_merges(
            self.entry("a", "Mahindra", "Beacon", "2027-01-11",
                       "2027-01-11", "day", "world_premiere"),
            self.entry("b", "Mahindra", "Beacon Electric SUV",
                       "2027-01-11", "2027-01-11", "day"))
        self.assertEqual(kept["model"], "Beacon")

    def test_adjacent_starts_merge_far_starts_do_not(self):
        a = self.entry("a", "BYD", "Seal 08", "2027-02-01", "2027-02-28")
        near = self.entry("b", "BYD", "Seal 08", "2027-03-15",
                          "2027-03-15", "day")
        self.assert_merges(a, near)  # starts 42 days apart, no overlap
        far = self.entry("c", "BYD", "Seal 08", "2027-06-01",
                         "2027-06-30")
        deduped, merged = crawler.dedupe_releases([a, far])
        self.assertEqual((len(deduped), merged), (2, 0))

    def test_country_markets_stay_separate(self):
        kr = self.entry("kr", "BYD", "Ti 7", "2027-02-01", "2027-02-28",
                        "month", "market_premiere",
                        {"code": "KR", "label": "South Korea"})
        au = self.entry("au", "BYD", "Ti7", "2027-02-01", "2027-02-28",
                        "month", "market_premiere",
                        {"code": "AU", "label": "Australia"})
        deduped, merged = crawler.dedupe_releases([kr, au])
        self.assertEqual((len(deduped), merged), (2, 0))
        # Region vs country is only a reporting difference.
        eu = self.entry("eu", "BYD", "Ti 7", "2027-02-01", "2027-02-28",
                        "month", "market_premiere",
                        {"code": "EU", "label": "Europe"})
        de = self.entry("de", "BYD", "Ti 7", "2027-02-01", "2027-02-28",
                        "month", "market_premiere",
                        {"code": "DE", "label": "Germany"})
        self.assert_merges(eu, de)

    def test_brand_alias_pairs_merge(self):
        self.assert_merges(
            self.entry("a", "Xiaomi Auto", "SU7", "2027-04-01",
                       "2027-06-30", "quarter"),
            self.entry("b", "Xiaomi", "SU7", "2027-04-01", "2027-06-30",
                       "quarter"))
        self.assert_merges(
            self.entry("a", "Ora", "长城ORA 5混动版马来西亚",
                       "2026-12-31", "2026-12-31", "day"),
            self.entry("b", "ORA", "ORA 5 HEV", "2026-12-31",
                       "2026-12-31", "day"))
        self.assert_merges(
            self.entry("a", "Chery", "Freelander 8", "2027-01-01",
                       "2027-01-31"),
            self.entry("b", "Freelander", "8", "2027-01-01",
                       "2027-01-31"))
        # BYD + bare "Z" never merges into Denza (sub-brand must be named).
        deduped, merged = crawler.dedupe_releases([
            self.entry("a", "BYD", "Z", "2026-12-29", "2026-12-29", "day"),
            self.entry("b", "Denza", "Denza Z", "2026-12-29",
                       "2026-12-29", "day")])
        self.assertEqual((len(deduped), merged), (2, 0))

    def test_announced_model_placeholders_never_merge(self):
        a = self.entry("a", "Toyota", "Unknown model", "2027-09-01",
                       "2027-09-30")
        b = self.entry("b", "Toyota", "Unknown model", "2027-09-01",
                       "2027-09-30")
        deduped, merged = crawler.dedupe_releases([a, b])
        self.assertEqual((len(deduped), merged), (2, 0))


class TestModelGate(unittest.TestCase):
    """crawl(): no clean model -> skip, except a strong OEM world
    premiere, kept as "Unknown model" at rumour confidence."""

    def crawl_feed(self, source, sources, feed):
        original_fetch = crawler.fetch
        crawler.fetch = lambda url, cache: (feed, {})
        try:
            entries, _ = crawler.crawl(
                sources, {}, delay=0,
                translate_fn=lambda t, a, b: "Übersetzt.",
                og_image_fn=None, article_date_fn=None)
        finally:
            crawler.fetch = original_fetch
        return entries

    def test_news_roundup_without_model_skipped(self):
        feed = b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Novita 2027 Lancia, i nuovi modelli in arrivo</title>
        <link>https://example.com/lancia</link>
        <description>Lancia launches in 2027.</description></item>
        </channel></rss>"""
        news = {"brand": "Outlet", "country": "Italy", "type": "news",
                "enabled": True, "feedUrl": "https://example.com/feed"}
        lancia = {"brand": "Lancia", "country": "Italy", "type": "oem"}
        self.assertEqual(self.crawl_feed(news, [news, lancia], feed), [])

    def test_strong_oem_premiere_without_model_kept_as_rumour(self):
        feed = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
        <entry><title>World premiere of the new SUV in September 2027</title>
        <link rel="alternate" href="https://example.com/video"/>
        <summary>On sale September 2027.</summary></entry></feed>"""
        social = {"brand": "Toyota", "country": "Japan", "type": "social",
                  "enabled": True, "feedUrl": "https://example.com/feed"}
        entries = self.crawl_feed(social, [social], feed)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["model"], "Unknown model")
        self.assertEqual(entries[0]["confidence"], "rumour")

    def test_oem_brand_normalised_and_sub_brand_override(self):
        feed = ("<?xml version=\"1.0\"?><rss version=\"2.0\"><channel>"
                "<item><title>Xiaomi SU7 Ultra world premiere in "
                "September 2027</title>"
                "<link>https://example.com/su7</link>"
                "<description>Launch September 2027.</description></item>"
                "</channel></rss>").encode()
        oem = {"brand": "Xiaomi Auto", "country": "China", "type": "oem",
               "enabled": True, "feedUrl": "https://example.com/feed"}
        entries = self.crawl_feed(oem, [oem], feed)
        self.assertEqual([(e["brand"], e["model"]) for e in entries],
                         [("Xiaomi", "SU7")])


if __name__ == "__main__":
    unittest.main()


class TestBrandClassification(unittest.TestCase):
    """Official sub-brand vs performance sub-brand vs independent tuner
    (Timo 2026-12-27: Alpina is BMW Alpina since 1 Jan 2026)."""
    SOURCES = TestBrandNormalization.SOURCES + [
        {"brand": "Mercedes-Benz", "country": "Germany", "type": "oem"},
        {"brand": "Porsche", "country": "Germany", "type": "oem"},
        {"brand": "BMW Alpina", "country": "Germany", "type": "oem"},
    ]

    def test_alpina_normalises_to_bmw_alpina(self):
        self.assertEqual(crawler.normalize_brand_name("Alpina"), "BMW Alpina")
        self.assertEqual(crawler.normalize_brand_name("BMW ALPINA"),
                         "BMW Alpina")
        self.assertEqual(crawler.detect_brand(
            "BMW ALPINA B7 sedan debuts in 2027", self.SOURCES),
            ("BMW Alpina", "Germany"))
        self.assertEqual(crawler.detect_brand(
            "New Alpina XB7 announced for 2027", self.SOURCES),
            ("BMW Alpina", "Germany"))

    def test_tuner_is_its_own_brand_not_the_oem(self):
        self.assertEqual(crawler.detect_brand(
            "Brabus 800 based on the Mercedes-AMG G63 debuts in 2027",
            self.SOURCES), ("Brabus", "Germany"))
        self.assertEqual(crawler.detect_brand(
            "TechArt GTstreet RS based on Porsche 911 Turbo S revealed",
            self.SOURCES), ("TechArt", "Germany"))
        # Tuner cars are performance derivatives, never a new OEM model.
        self.assertEqual(crawler.classify_variant(
            "All-new Brabus 800 unveiled"), ("derivative", "performance"))

    def test_performance_subbrand_explicit_only(self):
        self.assertEqual(crawler.detect_brand(
            "Mercedes-AMG GT 63 premiere in 2027", self.SOURCES),
            ("Mercedes-AMG", "Germany"))
        # "AMG Line" trim does not rebrand a Mercedes entry.
        self.assertEqual(crawler.detect_brand(
            "Mercedes GLE with AMG Line trim debuts in 2027", self.SOURCES),
            ("Mercedes-Benz", "Germany"))
        # Bare M model name stays BMW.
        self.assertEqual(crawler.detect_brand(
            "BMW M3 Electric world premiere in 2027", self.SOURCES),
            ("BMW", "Germany"))

    def test_brands_registry_classification(self):
        import json as _json
        from pathlib import Path as _Path
        brands = _json.loads((_Path(__file__).resolve().parents[2]
                              / "assets" / "brands.json")
                             .read_text(encoding="utf-8"))["brands"]
        valid = {"manufacturer", "official_subbrand",
                 "performance_subbrand", "independent_tuner"}
        for name, info in brands.items():
            self.assertIn(info.get("brandType"), valid, name)
            self.assertIn("parentBrand", info, name)
            self.assertTrue(info["note"]["en"] and info["note"]["de"], name)
        self.assertEqual(brands["BMW Alpina"]["brandType"],
                         "official_subbrand")
        self.assertEqual(brands["BMW Alpina"]["parentBrand"], "BMW")
        self.assertEqual(brands["Mercedes-AMG"]["brandType"],
                         "performance_subbrand")
        self.assertEqual(brands["Brabus"]["brandType"], "independent_tuner")
        self.assertEqual(brands["RUF"]["brandType"], "manufacturer")
        self.assertNotIn("Alpina", brands)


class TestCoverageGaps20261227(unittest.TestCase):
    """Stellantis/UK/US gaps: multi-brand attribution, feed parse, TBA."""

    def test_parse_feed_leading_space(self):
        xml = b' <?xml version="1.0"?><rss><channel><item><title>X</title><link>https://example.com/x</link></item></channel></rss>'
        self.assertEqual(crawler.parse_feed(xml)[0]["title"], "X")

    def test_multi_brand_override(self):
        import json, pathlib
        sources = json.loads((pathlib.Path(__file__).resolve().parents[2] / "backend" / "sources.json").read_text(encoding="utf-8"))["sources"]
        self.assertEqual(
            crawler._sub_brand_override(
                "WORLD PREMIERE OF THE NEW MINI COUNTRYMAN", "BMW", 0, sources),
            ("Mini", "United Kingdom"))
        self.assertEqual(
            crawler._sub_brand_override(
                "Jeep® Brand Launches the Recon", "Stellantis", 0, sources)[0],
            "Jeep")
        self.assertEqual(
            crawler._sub_brand_override(
                "Cadillac reveals the 2027 Escalade-V", "General Motors", 0,
                sources)[0], "Cadillac")

    def test_official_reveal_tba(self):
        from datetime import date, timedelta
        today = date(2026, 12, 27)
        item = {"title": "McLaren announces new series supercar coming in 2027",
                "summary": "", "published": (today - timedelta(days=2)).isoformat()}
        self.assertIsNotNone(crawler.tba_release_date(item, today, official=True))
        self.assertIsNone(crawler.tba_release_date(item, today, official=False))
        self.assertTrue(crawler.looks_like_release(item))


class TestShowCalendar(unittest.TestCase):
    """Auto-show date anchor (backend/shows.json, Timo 2026-12-27)."""

    def item(self, title, summary=""):
        return {"title": title, "summary": summary,
                "link": "https://example.com/x"}

    def test_alias_matching_multilingual(self):
        self.assertEqual(crawler.detect_show(
            "比亚迪海豹08将于上海车展全球首发")["name"], "Auto Shanghai")
        self.assertEqual(crawler.detect_show(
            "新型EVを東京オートサロンで初公開")["name"], "Tokyo Auto Salon")
        self.assertEqual(crawler.detect_show(
            "기아, 서울모빌리티쇼에서 공개")["name"], "Seoul Mobility Show")
        self.assertEqual(crawler.detect_show(
            "World premiere at the IAA Mobility in Munich")["name"],
            "IAA Mobility")
        self.assertEqual(crawler.detect_show(
            "首发亮相重庆车展")["name"], "Chongqing Auto Show")

    def test_other_edition_year_not_matched(self):
        # A premiere at Guangzhou 2026 must not anchor to the 2027 show.
        self.assertIsNone(crawler.detect_show("此前已于2026广州车展完成首发亮相"))
        self.assertIsNone(crawler.detect_show(
            "Shown at Tokyo Auto Salon 2026"))
        self.assertIsNotNone(crawler.detect_show(
            "Tokyo Auto Salon 2027 premiere"))

    def test_date_anchor(self):
        show = crawler.show_premiere("BYD Seal 08 to debut at Auto Shanghai")
        anchored = crawler.resolve_show_date(None, show)
        self.assertEqual(anchored["start"], "2027-04-23")
        self.assertEqual(anchored["precision"], "day")
        self.assertIn("Auto Shanghai", anchored["originalText"])
        # Vague period is sharpened to the show start.
        vague = {"start": "2027-04-01", "end": "2027-06-30",
                 "precision": "quarter", "label": "Q2 2027"}
        self.assertEqual(
            crawler.resolve_show_date(vague, show)["start"], "2027-04-23")

    def test_explicit_date_wins(self):
        show = crawler.show_premiere("Debut at Auto Shanghai on 25 April 2027")
        explicit = {"start": "2027-04-25", "end": "2027-04-25",
                    "precision": "day", "label": "25 April 2027"}
        self.assertEqual(crawler.resolve_show_date(explicit, show), explicit)
        month = {"start": "2027-04-01", "end": "2027-04-30",
                 "precision": "month", "label": "April 2027"}
        self.assertEqual(crawler.resolve_show_date(month, show), month)

    def test_month_only_and_no_edition_shows(self):
        chengdu = crawler.show_premiere("成都车展首发")
        anchored = crawler.show_release_date(chengdu)
        self.assertEqual(anchored["precision"], "month")
        self.assertEqual(anchored["label"], "August 2027")
        paris = crawler.show_premiere("Premiere at the Paris Motor Show")
        self.assertIsNotNone(paris)  # recognised, but no 2027 edition
        self.assertIsNone(crawler.show_release_date(paris))

    def test_show_mention_without_premiere_no_anchor(self):
        self.assertIsNone(crawler.show_premiere(
            "Sales figures published after Auto Shanghai"))

    def test_roundup_with_model_passes_listicle_rejected(self):
        roundup = self.item(
            "Upcoming cars at Auto Shanghai 2027: BYD Seal 08 world premiere")
        self.assertTrue(crawler.looks_like_release(roundup))
        generic = self.item("Upcoming cars in India: what to expect?")
        self.assertFalse(crawler.looks_like_release(generic))
        self.assertEqual(crawler.rejection_reason(generic), "listicle")

    def test_merge_backfills_event_aligned_only(self):
        def entry(model, start, precision, en):
            return {"id": model, "brand": "Toyota", "model": model,
                    "isDemo": False, "eventPhase": "premiere",
                    "releaseDate": {"start": start, "end": start,
                                    "precision": precision,
                                    "label": start},
                    "description": {"en": en, "de": "", "original": "",
                                    "method": "manual"}}
        existing = {"schemaVersion": 1, "releases": [
            entry("SxS Concept", "2027-01-15", "day",
                  "Shown at Tokyo Auto Salon 2027 for the first time."),
            entry("Spring Launch", "2027-03-01", "season",
                  "On sale in spring, after its Tokyo Auto Salon premiere."),
            entry("Guangzhou Delivery", "2027-01-01", "month",
                  "Premiered at the 2026 Guangzhou Auto Show; "
                  "deliveries in January 2027."),
        ]}
        merged = crawler.merge(existing, [])
        by_model = {r["model"]: r for r in merged["releases"]}
        self.assertEqual(by_model["SxS Concept"]["eventName"],
                         "Tokyo Auto Salon")
        self.assertEqual(by_model["SxS Concept"]["eventCity"], "Chiba")
        self.assertIsNone(by_model["Spring Launch"]["eventName"])
        self.assertIsNone(by_model["Guangzhou Delivery"]["eventName"])

    def test_editorial_lock_still_fills_event(self):
        primary = {"id": "a", "brand": "BMW", "model": "M3 Electric",
                   "eventName": None, "eventCity": None,
                   "description": {"en": "curated", "method": "manual"}}
        other = {"id": "b", "brand": "BMW", "model": "M3",
                 "eventName": "CES", "eventCity": "Las Vegas",
                 "description": {"en": "fresh", "method": "translated"}}
        crawler._merge_pair(primary, other)
        self.assertEqual(primary["eventName"], "CES")
        self.assertEqual(primary["model"], "M3 Electric")  # lock holds


class TestOperations20261228(unittest.TestCase):
    """Roadmap step 6 (operations/monitoring) + 2026-12-28 crawl junk."""

    def test_past_edition_report_does_not_anchor_to_next_year(self):
        from datetime import date
        show = crawler.show_premiere("全新深蓝L07广州车展发布")
        self.assertIsNotNone(show)
        # Published during Guangzhou 2026 (late Nov 2026): no anchor
        # to the 2027-11-19 show.
        self.assertIsNone(crawler.resolve_show_date(
            None, show, date(2026, 11, 27)))
        # Announced ahead of the 2027 show: anchors as before.
        anchored = crawler.resolve_show_date(None, show, date(2027, 10, 1))
        self.assertEqual(anchored["start"], "2027-11-19")

    def test_auction_and_motorsport_in_summary_lead(self):
        camaro = {"title": "The Ultimate IROC-Z Chevy Camaro Has Yellow "
                           "Paint. It's Also For Sale.",
                  "summary": "Set to cross the block Jan. 15 at Mecum's "
                             "Kissimmee auction, it is a former show car."}
        self.assertEqual(crawler.rejection_reason(camaro), "auction")
        celica = {"title": "Toyota Is Finally Ready to Show Off Its "
                           "New Celica",
                  "summary": "The GR Celica Rally1 will star at Tokyo "
                             "Auto Salon before the 2027 WRC season."}
        self.assertEqual(crawler.rejection_reason(celica), "motorsport")

    def test_corporate_tech_titles_rejected(self):
        for title in ("Honda Motor Co., Ltd. Announces New President",
                      "Chevy Silverado Is Getting a Free AI Assistant",
                      "Toyota says its all-solid-state EV batteries "
                      "are coming in 2027",
                      "Maserati takes center stage at the Brussels "
                      "Motor Show 2027",
                      "IT早报 1228：比亚迪发布天神之眼"):
            self.assertFalse(
                crawler.looks_like_release(
                    {"title": title, "summary": "Launch in 2027."}),
                title)

    def test_italian_pubdate_parsed(self):
        from datetime import date
        self.assertEqual(
            crawler.parse_published("Dom, 27 Dic 2026 17:48:21 +0100"),
            date(2026, 12, 27))

    def test_feed_health_streaks(self):
        # One failing, one empty, one ok feed; streaks carry over.
        sources = [
            {"brand": "BYD", "country": "China", "type": "oem",
             "name": "Broken", "feedUrl": "https://example.com/broken",
             "enabled": True},
            {"brand": "NIO", "country": "China", "type": "oem",
             "name": "Empty", "feedUrl": "https://example.com/empty",
             "enabled": True},
            {"brand": "XPeng", "country": "China", "type": "oem",
             "name": "Fine", "feedUrl": "https://example.com/fine",
             "enabled": True},
        ]
        orig_fetch = crawler.fetch

        def fake_fetch(url, cache_entry):
            if url.endswith("broken"):
                raise OSError("HTTP Error 503")
            if url.endswith("empty"):
                return (b'<?xml version="1.0"?><rss version="2.0">'
                        b'<channel></channel></rss>', {})
            return RSS, {}

        crawler.fetch = fake_fetch
        try:
            state = {"feedHealth": {
                "https://example.com/broken":
                    {"consecutiveFailures": 2, "consecutiveEmpty": 0,
                     "lastOkAt": "2026-12-20"},
                "https://example.com/empty":
                    {"consecutiveFailures": 0, "consecutiveEmpty": 6,
                     "lastOkAt": "2026-12-01"}}}
            _entries, state = crawler.crawl(
                sources, state, delay=0,
                translate_fn=lambda *a: None,
                og_image_fn=None, article_date_fn=None)
        finally:
            crawler.fetch = orig_fetch
        health = state["feedHealth"]
        broken = health["https://example.com/broken"]
        self.assertEqual(broken["status"], "fetch_failed")
        self.assertEqual(broken["consecutiveFailures"], 3)
        self.assertEqual(broken["lastOkAt"], "2026-12-20")
        empty = health["https://example.com/empty"]
        self.assertEqual(empty["status"], "empty")
        self.assertEqual(empty["consecutiveEmpty"], 7)
        fine = health["https://example.com/fine"]
        self.assertEqual(fine["status"], "ok")
        self.assertEqual(fine["consecutiveFailures"], 0)


class TestHealthcheck(unittest.TestCase):
    def _data_dir(self, tmp, generated_at, entries=30, status=None):
        import json as _json
        releases = [{"id": f"r{i}", "isDemo": False}
                    for i in range(entries)]
        (tmp / "releases.json").write_text(_json.dumps(
            {"generatedAt": generated_at, "releases": releases}))
        if status is not None:
            (tmp / "crawl-status.json").write_text(_json.dumps(status))
        return tmp

    def test_fresh_data_ok_stale_data_fails(self):
        import tempfile
        from datetime import datetime, timezone
        import healthcheck
        now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self._data_dir(tmp, "2026-12-28T02:35:17Z", status={
                "lastRunAt": "2026-12-28T02:35:17Z", "feedsEnabled": 166,
                "feedsFailed": [], "chronicFailures": [],
                "chronicEmpty": []})
            failures, _warnings = healthcheck.check(tmp, now=now)
            self.assertEqual(failures, [])
            self._data_dir(tmp, "2026-12-25T02:35:17Z")
            failures, _warnings = healthcheck.check(tmp, now=now)
            self.assertTrue(any("generatedAt" in f for f in failures))

    def test_mass_feed_failure_and_chronic_warning(self):
        import tempfile
        from datetime import datetime, timezone
        import healthcheck
        now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self._data_dir(tmp, "2026-12-28T02:35:17Z", status={
                "lastRunAt": "2026-12-28T02:35:17Z", "feedsEnabled": 10,
                "feedsFailed": [{"label": f"F{i}"} for i in range(6)],
                "chronicFailures": [{"label": "Toyota",
                                     "consecutiveFailures": 4,
                                     "error": "HTTP 403"}],
                "chronicEmpty": [{"label": "JLR Media (Jaguar)",
                                  "consecutiveEmpty": 9}]})
            failures, warnings = healthcheck.check(tmp, now=now)
            self.assertTrue(any("feeds failed" in f for f in failures))
            self.assertTrue(any("Toyota" in w for w in warnings))
            self.assertTrue(any("JLR" in w for w in warnings))


class TestPressAdapters(unittest.TestCase):
    """HTML/JSON press adapters (2026-12-28): OEM/JV pages without RSS."""

    def test_html_adapter_date_after_anchor_and_strip(self):
        page = ('<ul><li><a href="/CN/4/41/3590.html">全新长轴距GLE SUV正式下线</a>'
                '<span class="news_date">2026-08-31</span></li>'
                '<li><a href="/CN/4/41/3585.html">公司新闻标题二</a>'
                '<span class="news_date">2026-08-07</span></li>'
                '<li><a href="/other">Navigation link here</a></li></ul>')
        items = crawler.parse_adapter_items(page.encode(), {
            "kind": "html", "url": "https://bbac.com.cn/CN/4/41/default.html",
            "linkPattern": r"/CN/4/41/\d+\.html",
            "datePattern": r"\d{4}-\d{2}-\d{2}"})
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["published"], "2026-08-31")
        self.assertEqual(items[1]["published"], "2026-08-07")
        self.assertEqual(items[0]["link"],
                         "https://bbac.com.cn/CN/4/41/3590.html")

    def test_html_adapter_date_in_title_stripped(self):
        page = ('<a href="/article/abc-123">Affalterbach, December 15, 2026 '
                'The all-new electric Mercedes-AMG GLC 53 26 Pictures</a>')
        items = crawler.parse_adapter_items(page.encode(), {
            "kind": "html", "url": "https://media.mercedes-benz.com/en",
            "linkPattern": r"^/article/[a-z0-9-]+$",
            "datePattern": r"[A-Z][a-z]+ \d{1,2}, \d{4}",
            "titleStripPattern":
                r"^[^,]+,\s*[A-Z][a-z]+ \d{1,2}, \d{4}\s+"
                r"|\s*\d+\s+Pictures\b.*$"})
        self.assertEqual(items[0]["published"], "2026-12-15")
        self.assertEqual(items[0]["title"],
                         "The all-new electric Mercedes-AMG GLC 53")

    def test_json_adapter_fields_and_link_template(self):
        payload = b'{"rows":[{"id":86,"nTitle":"ID. AURA L5\xe4\xb8\x8a\xe5\xb8\x82",' \
                  b'"releaseStartTime":"2026-12-17 00:00:00"}]}'
        items = crawler.parse_adapter_items(payload, {
            "kind": "json", "url": "https://vw.faw-vw.com/api/news",
            "itemsPath": "rows", "titleField": "nTitle",
            "dateField": "releaseStartTime",
            "linkTemplate": "https://vw.faw-vw.com/NewsDetails?id={id}"})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["published"], "2026-12-17")
        self.assertEqual(items[0]["link"],
                         "https://vw.faw-vw.com/NewsDetails?id=86")

    def test_adapter_date_formats(self):
        self.assertEqual(crawler._adapter_date("2026年11月19日"),
                         "2026-11-19")
        self.assertEqual(crawler._adapter_date("24/11/2026"), "2026-11-24")
        self.assertEqual(crawler._adapter_date("December 15, 2026"),
                         "2026-12-15")
        self.assertIsNone(crawler._adapter_date("no date"))

    def test_robots_disallow_and_allow(self):
        import urllib.request
        orig = urllib.request.urlopen

        class Resp:
            def __init__(self, text):
                self._text = text.encode()

            def read(self, _n=-1):
                return self._text

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        try:
            urllib.request.urlopen = lambda req, timeout=15: Resp(
                "User-agent: *\nDisallow: /press/\nCrawl-delay: 5\n")
            allowed, delay = crawler._robots_for(
                "https://example.com/press/list", {})
            self.assertFalse(allowed)
            self.assertEqual(delay, 5.0)
            allowed, _ = crawler._robots_for(
                "https://example.com/news/list", {})
            self.assertTrue(allowed)
        finally:
            urllib.request.urlopen = orig

    def test_motorsport_driver_lineup_rejected(self):
        item = {"title": "Mercedes-AMG Motorsport unveils 2027 driver "
                         "line-up", "summary": "", "link": "https://x"}
        self.assertEqual(crawler.rejection_reason(item), "motorsport")

    def test_recent_official_jv_launch_kept(self):
        from datetime import date
        item = {"title": "10.99万起！一汽-大众ID. AURA L5上市",
                "summary": "", "published": "2026-12-17"}
        d = crawler.recent_launch_date(item, True, today=date(2026, 12, 28))
        self.assertEqual(d["start"], "2026-12-17")
        # old adapter backlog and news sources stay out
        old = dict(item, published="2026-09-20")
        self.assertIsNone(crawler.recent_launch_date(
            old, True, today=date(2026, 12, 28)))
        self.assertIsNone(crawler.recent_launch_date(
            item, False, today=date(2026, 12, 28)))
        self.assertEqual(
            crawler.model_from_title(item["title"], "Volkswagen"),
            "ID. AURA L5")
        self.assertEqual(crawler.model_from_title(
            "有面有派，2027款英仕派焕新上市", "Honda"), "Inspire")

    def test_supplier_wheels_and_mazda_duplicate(self):
        item = {"title": "トピー実業、来春発売の新作ホイールを先行披露へ",
                "summary": "新作デモカー『ジムニーノマド』", "link": "https://x"}
        self.assertEqual(crawler.rejection_reason(item),
                         "supplier-component")
        a = {"brand": "Mazda", "model": "3",
             "releaseDate": {"start": "2027-01-15", "end": "2027-01-15"}}
        b = {"brand": "Mazda", "model": "3 Hot Hatch Prototype",
             "releaseDate": {"start": "2027-01-15", "end": "2027-01-15"}}
        self.assertTrue(crawler.is_duplicate(a, b))

    def test_byd_haijing_whale_alias_duplicate(self):
        # 海鲸: "Haijing" (pinyin) == "Whale" (English), same BYD Ocean
        # flagship MPV, China Q1 2027 (merged 2027-01-01).
        period = {"start": "2027-01-01", "end": "2027-03-31"}
        a = {"brand": "BYD", "model": "Haijing",
             "market": {"code": "CN"}, "releaseDate": period}
        b = {"brand": "BYD", "model": "Whale", "releaseDate": period}
        self.assertTrue(crawler.is_duplicate(a, b))
        # Alias is brand-scoped: another brand's "Whale" stays separate.
        c = {"brand": "Geely", "model": "Whale", "releaseDate": period}
        self.assertFalse(crawler.is_duplicate(a, c))


class TestHimaAndPhotoBackfill(unittest.TestCase):
    """Timo 2026-12-28: HIMA brands, JV adapter cover photos."""

    def test_shangjie_alias(self):
        sources = [{"brand": "Shangjie", "country": "China",
                    "type": "oem"}]
        self.assertEqual(
            crawler.detect_brand("尚界Z7正式上市", sources),
            ("Shangjie", "China"))
        self.assertEqual(
            crawler.detect_brand("尊界S800开启交付", sources + [
                {"brand": "Maextro", "country": "China", "type": "oem"}]),
            ("Maextro", "China"))

    def test_json_adapter_image_field(self):
        import json as _json
        payload = _json.dumps({"data": {"items": [
            {"title": "2027款凯迪拉克XT5焕新上市",
             "release_date": "2026-11-27", "_id": "abc",
             "cover": {"cnameUrl": "https://cms.example/xt5.jpg"}},
            {"title": "新能源汉兰达9X全球首发",
             "release_date": "2026-12-17", "_id": "def",
             "cover": {"cnameUrl":
                       "https://x.example/announcement_default.png"}},
        ]}}).encode()
        adapter = {"kind": "json", "itemsPath": "data.items",
                   "titleField": "title", "dateField": "release_date",
                   "linkTemplate": "https://example.com/{_id}",
                   "imageField": "cover.cnameUrl"}
        items = crawler.parse_adapter_items(payload, adapter)
        self.assertEqual(items[0]["image"], "https://cms.example/xt5.jpg")
        self.assertIsNone(items[1]["image"])  # placeholder cover
        # list-index path (FAW-VW exts.0.pcUpload)
        payload = _json.dumps({"rows": [{
            "nTitle": "一汽-大众ID. AURA L5上市", "id": 86,
            "releaseStartTime": "2026-12-17",
            "exts": [{"pcUpload": "https://cdn.example/aura.png"}]}]}
        ).encode()
        adapter = {"kind": "json", "itemsPath": "rows",
                   "titleField": "nTitle",
                   "dateField": "releaseStartTime",
                   "linkTemplate": "https://example.com/?id={id}",
                   "imageField": "exts.0.pcUpload"}
        items = crawler.parse_adapter_items(payload, adapter)
        self.assertEqual(items[0]["image"], "https://cdn.example/aura.png")

    def test_adapter_domain_is_official(self):
        source = {"brand": "BMW", "type": "oem",
                  "homepageUrl": "https://www.bmw-brilliance.cn/",
                  "adapter": {"kind": "html",
                              "url": "https://newsroom.bmwgroup.com/apac/zh-chs"}}
        self.assertTrue(crawler.is_official_url(
            source, "https://newsroom.bmwgroup.com/apac/zh-chs/x/"))
        self.assertFalse(crawler.is_official_url(
            source, "https://news.example.com/x"))

    def test_og_image_skips_nav_and_gif_banner(self):
        html_text = (
            '<img src="/html/images/nav-car/lingxil_black.png">'
            '<img src="/uploads_ueditor/image/banner.gif">'
            '<img src="/uploads_ueditor/image/20261207/car.jpg">')
        self.assertEqual(
            crawler.extract_og_image(html_text, "https://example.com/"),
            "https://example.com/uploads_ueditor/image/20261207/car.jpg")

    def test_backfill_press_photos_adapter_and_og(self):
        releases = [
            {"brand": "Cadillac", "model": "XT5", "imageUrl": None,
             "releaseDate": {"start": "2026-11-27"},
             "source": {"name": "SAIC-GM", "url": "https://gm.example/1"},
             "sources": [{"name": "SAIC-GM",
                          "url": "https://gm.example/1"}]},
            {"brand": "Honda", "model": "Inspire", "imageUrl": None,
             "releaseDate": {"start": "2026-12-06"},
             "source": {"name": "Dongfeng Honda",
                        "url": "https://www.dongfeng-honda.com/news/1"},
             "sources": []},
            {"brand": "Nissan", "model": "NX7", "imageUrl": None,
             "releaseDate": {"start": "2026-11-27"},
             "source": {"name": "CnEVPost", "url": "https://news.example/1"},
             "sources": []},
        ]
        sources = [
            {"brand": "General Motors", "name": "SAIC-GM", "type": "oem",
             "enabled": True, "homepageUrl": "https://gm.example/",
             "adapter": {"kind": "json", "url": "https://gm.example/api",
                         "imageField": "cover.cnameUrl"}},
            {"brand": "Honda", "name": "Dongfeng Honda", "type": "oem",
             "enabled": True,
             "homepageUrl": "https://www.dongfeng-honda.com/"},
        ]
        n = crawler.backfill_press_photos(
            releases, sources,
            og_image_fn=lambda s, i: "https://www.dongfeng-honda.com/i.jpg",
            adapter_items_fn=lambda s: [
                {"link": "https://gm.example/1",
                 "image": "https://cms.example/xt5.jpg"}])
        self.assertEqual(n, 2)  # news-sourced NX7 untouched
        self.assertEqual(releases[0]["imageUrl"],
                         "https://cms.example/xt5.jpg")
        self.assertEqual(releases[1]["imageSource"], "Honda")
        self.assertIsNone(releases[2]["imageUrl"])


    def test_backfill_matches_official_domain_not_only_name(self):
        # Manual entries cite "Stellantis North America", the registry
        # says "Stellantis North America Media" (2026-12-28): the
        # official-domain match must still find the OEM source.
        releases = [{
            "brand": "Dodge", "model": "Charger SIXPACK",
            "imageUrl": None, "releaseDate": {"start": "2026-07-01"},
            "source": {"name": "Stellantis North America",
                       "url": "https://media.example-na.com/release/1"},
            "sources": []}]
        sources = [{"brand": "Stellantis",
                    "name": "Stellantis North America Media",
                    "type": "oem", "enabled": True,
                    "homepageUrl": "https://media.example-na.com/"}]
        n = crawler.backfill_press_photos(
            releases, sources,
            og_image_fn=lambda s, i: "https://cdn.example/charger.jpg",
            adapter_items_fn=lambda s: [])
        self.assertEqual(n, 1)
        self.assertEqual(releases[0]["imageSource"], "Stellantis")

    def test_og_image_gallery_background_image(self):
        # Stellantis NA press-kit pages: no og:image, no body <img>,
        # only a CSS background on the gallery tile (2026-12-28).
        html_text = ('<a class="media-item" href="/image-gallery.do">'
                     '<div class="image" style="background-image:'
                     "url('https://cdn.example/libraryImages/DG027__mid.jpg')"
                     '"></div></a>')
        self.assertEqual(
            crawler.extract_og_image(html_text, "https://example.com/"),
            "https://cdn.example/libraryImages/DG027__mid.jpg")

    def test_download_image_accepts_octet_stream(self):
        # BMW presspage serves JPEGs as application/octet-stream;
        # rejecting them kept every BMW photo a remote hotlink.
        import unittest.mock as mock

        class Resp:
            headers = {"Content-Type": "application/octet-stream"}

            def read(self, _n):
                return b"jpeg-bytes"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(crawler.urllib.request, "urlopen",
                               return_value=Resp()):
            self.assertEqual(
                crawler._download_image("https://cdn.example/x.jpg"),
                b"jpeg-bytes")
        Resp.headers = {"Content-Type": "text/html"}
        with mock.patch.object(crawler.urllib.request, "urlopen",
                               return_value=Resp()):
            self.assertIsNone(
                crawler._download_image("https://cdn.example/x.jpg"))


class TestUpdateDelayBadges(unittest.TestCase):
    """Update/Delay badges (Timo 2026-12-28): crawler-only stamps."""

    def entry(self, id_, start="2027-02-01", end="2027-02-28",
              precision="month", confidence="confirmed", **extra):
        e = {"id": id_, "brand": "BYD", "brandCountry": "China",
             "model": "Ti7", "isDemo": False,
             "releaseKind": "market_premiere",
             "market": {"code": "AU", "label": "Australia"},
             "releaseDate": {"start": start, "end": end,
                             "precision": precision, "label": "x"},
             "source": {"name": "BYD", "url": f"https://example.com/{id_}"},
             "details": None, "confidence": confidence,
             "createdAt": "2026-12-01",
             "description": {"en": "Short.", "de": "Kurz.",
                             "method": "template", "original": "Ti7"}}
        e.update(extra)
        return e

    def merge(self, old, new):
        deduped, merged = crawler.dedupe_releases(
            [old, new], existing_ids={old["id"]}, new_ids={new["id"]},
            today="2026-12-28")
        self.assertEqual((len(deduped), merged), (1, 1))
        return deduped[0]

    def test_official_delay_moves_date_and_badges(self):
        kept = self.merge(self.entry("crawl-a"),
                          self.entry("crawl-b", start="2027-05-01",
                                     end="2027-05-31"))
        self.assertEqual(kept["releaseDate"]["start"], "2027-05-01")
        self.assertEqual((kept["updatedAt"], kept["updateKind"]),
                         ("2026-12-28", "delay"))

    def test_rumour_delay_neither_moves_nor_badges_delay(self):
        kept = self.merge(self.entry("crawl-a"),
                          self.entry("crawl-b", start="2027-03-15",
                                     end="2027-03-15", precision="day",
                                     confidence="rumour"))
        # More precise date wins as refinement, but never "delay".
        self.assertNotEqual(kept.get("updateKind"), "delay")

    def test_refinement_within_prediction_is_update(self):
        kept = self.merge(self.entry("crawl-a"),
                          self.entry("crawl-b", start="2027-02-15",
                                     end="2027-02-15", precision="day"))
        self.assertEqual(kept["releaseDate"]["start"], "2027-02-15")
        self.assertEqual(kept["updateKind"], "update")

    def test_no_change_no_badge_and_manual_path_no_badge(self):
        kept = self.merge(self.entry("crawl-a"), self.entry("crawl-b"))
        self.assertNotIn("updatedAt", kept)
        # Without existing/new ids (manual/editorial path) nothing stamps.
        deduped, _ = crawler.dedupe_releases(
            [self.entry("crawl-a"),
             self.entry("crawl-b", start="2027-05-01", end="2027-05-31")])
        self.assertNotIn("updatedAt", deduped[0])

    def test_photo_only_change_no_badge(self):
        # A pure photo fill/swap is not a content update
        # (Mercedes-AMG GT 53 false update date, 2026-12-31).
        kept = self.merge(
            self.entry("crawl-a", imageUrl=None, imageSource=None,
                       imageCreditUrl=None, imageOriginalUrl=None),
            self.entry("crawl-b",
                       imageUrl="assets/photos/crawl-b.jpg",
                       imageSource="BYD",
                       imageCreditUrl="https://example.com/b",
                       imageOriginalUrl="https://cdn.example/b.jpg"))
        self.assertEqual(kept["imageUrl"], "assets/photos/crawl-b.jpg")
        self.assertNotIn("updatedAt", kept)
        self.assertNotIn("updateKind", kept)

    def test_is_delay_precision_edges(self):
        d = lambda s, e, p="month": {"start": s, "end": e, "precision": p}
        self.assertTrue(crawler._is_delay(d("2027-02-01", "2027-02-28"),
                                          d("2027-03-01", "2027-03-31")))
        self.assertFalse(crawler._is_delay(d("2027-02-01", "2027-02-28"),
                                           d("2027-02-15", "2027-02-15",
                                             "day")))
        self.assertFalse(crawler._is_delay(
            d("2027-01-01", "2027-12-31", "tba"),
            d("2028-01-01", "2028-01-31")))


class TestArabicPersian(unittest.TestCase):
    """ar/fa support (2026-12-28): real Saudi/Iran headlines from the
    Saudi Auto, Almuraba, Akharin Khodro, KhodroDaily and Pedal feeds."""

    @classmethod
    def setUpClass(cls):
        cls.sources = json.loads(
            (Path(__file__).resolve().parent.parent / "sources.json")
            .read_text(encoding="utf-8"))["sources"]

    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_arabic_launch_headlines_pass(self):
        for title in [
            # Changan Saudi launch press release, 24 Dec 2026
            "Changan تطلق سيارة EADO PLUS 2027 في السعودية",
            "إطلاق هيونداي النترا 2027 في السعودية في سبتمبر 2027",
            "تدشين كاديلاك إسكاليد 2027 في الخليج",
            "الكشف عن تويوتا لاندكروزر الجديد في الربع الأول من عام 2027",
        ]:
            with self.subTest(title=title):
                self.assertTrue(crawler.looks_like_release(self.item(title)))

    def test_persian_launch_headlines_pass(self):
        for title in [
            "سایپا آریانو معرفی شد؛ فیس‌لیفت پلاگین هیبرید کراس‌اوور ملی",
            "نیسان قشقایی با یک طراحی داخلی جدید، به بازار آمد",
            "رونمایی از ایران خودرو دنا پلاس جدید در آذر ۱۴۰۶",
            "معرفی چری QQ5، هاچ‌بک برقی جدید",
        ]:
            with self.subTest(title=title):
                self.assertTrue(crawler.looks_like_release(self.item(title)))

    def test_arabic_persian_junk_rejected(self):
        for title in [
            # recall / fine / alternatives listicle / sales scheme
            "الصين تستدعي 10.8 مليون سيارة في 2026 وأكثر من نصفهم تيسلا!",
            "وزارة التجارة تغرم 24 وكيل سيارات بأكثر من 5.8 مليون ريال",
            "بدائل تويوتا لاندكروزر تجمع 6 خيارات بقوة تصل إلى 405 أحصنة",
            "اتحاد السيارات يحتفي بأبطال 2026 ويدشن مرحلة جديدة من التطوير",
            "قیمت خودرو",
            "فروش چانگان Uni-T وارداتی با تخفیف ۶۷۵ میلیون تومانی",
            "آغاز فروش نقدی و اقساطی میتسوبیشی اکلیپس کراس مدل ۲۰۲۶",
            "تحویل پارت ششم تویوتا فرانتلندر و کرولا الیت ۲۰۲۶ آغاز شد",
            # price-only, no launch language
            "هيونداي النترا 2027 بسعر يبدأ من 90,850 ريال سعودي",
        ]:
            with self.subTest(title=title):
                self.assertFalse(crawler.looks_like_release(
                    self.item(title)))

    def test_brand_detection_ar_fa(self):
        cases = [
            ("إطلاق هيونداي النترا 2027 في السعودية", "Hyundai"),
            ("وهيونداي تطلق النترا الجديدة", "Hyundai"),  # و prefix
            ("سایپا آریانو معرفی شد", "SAIPA"),
            ("رونمایی از ایران خودرو دنا پلاس", "Iran Khodro"),
            ("مقایسه ولوو EX30 با فولکس واگن ID.UNYX", "Volvo"),
            ("نمایش خودروی مخفی عجیب بی‌ام‌و", "BMW"),
        ]
        for title, brand in cases:
            with self.subTest(title=title):
                self.assertEqual(
                    crawler.detect_brand(title, self.sources)[0], brand)

    def test_arabic_alias_not_inside_words(self):
        # رام in ترامپ, جیب in عجیب, فاو in تفاوت, رنو in سرنوشت
        for title in ["مرز مبهم تردد در شهر فرودگاهی",
                      "نمایش خودروی مخفی عجیب",
                      "هندسه‌ی فرمان آکرمن چیست",
                      "سرنوشت تلخ الدزمبیل کاتلاس"]:
            with self.subTest(title=title):
                self.assertIsNone(
                    crawler.detect_brand(title, self.sources))

    def test_model_extraction_ar_fa(self):
        self.assertEqual(crawler.model_from_title(
            "Changan تطلق سيارة EADO PLUS 2027 في السعودية", "Changan"),
            "EADO PLUS")
        self.assertEqual(crawler.model_from_title(
            "إطلاق هيونداي النترا 2027 في السعودية", "Hyundai"), "Elantra")
        # آریانو (Aryano) must beat its prefix آریا (Aria)
        self.assertEqual(crawler.model_from_title(
            "سایپا آریانو معرفی شد", "SAIPA"), "Aryano")
        self.assertEqual(crawler.model_from_title(
            "نیسان قشقایی با طراحی جدید به بازار آمد", "Nissan"),
            "Qashqai")

    def test_market_classification_ar_fa(self):
        kind, market = crawler.classify_release(
            "إطلاق هيونداي النترا 2027 في السعودية")
        self.assertEqual((kind, market["code"]),
                         ("market_premiere", "SA"))
        kind, market = crawler.classify_release(
            "تدشين كاديلاك إسكاليد 2027 في الخليج")
        self.assertEqual((kind, market["code"]),
                         ("market_premiere", "ME"))
        kind, market = crawler.classify_release(
            "رونمایی از ایران خودرو دنا پلاس جدید در ایران")
        self.assertEqual((kind, market["code"]),
                         ("market_premiere", "IR"))

    def test_ar_fa_sources_enabled(self):
        enabled = {s.get("name") for s in self.sources if s.get("enabled")}
        for name in ("Saudi Auto", "Almuraba", "Akharin Khodro",
                     "KhodroDaily", "Pedal"):
            self.assertIn(name, enabled)


class TestCleanupAndPhotoResolver20261228(unittest.TestCase):
    """Timo post-crawl findings 2026-12-28: junk classes + photo resolver."""

    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_junk_classes_rejected(self):
        for title in (
                "Seres-backed Aiva reportedly explores joining CATL "
                "battery swap network",
                "Malaysia hosts beVisioneers summit for the second time",
                "New Toyota Fortuner spied – 2026 Motoring Newsmaker No 11",
                "Lifestyle Bentley and PICANTE reveal first collaboration "
                "car and second capsule collection",
                "Bentley unveils next-generation digital commissioning "
                "ecosystem",
                "Bentley Motors announces new factory tour and visitor "
                "experience, launching January 2027",
                "Chery considers local production in Canada, plans sales "
                "launch in 2027",
                "MG's 2027 product roll-out starting with first-time "
                "hybrids in January",
                "Xpeng's Tesla FSD rival to launch in New Zealand in 2027",
                "Tech Mahindra Global India Book Prize Unveils its "
                "Inaugural Shortlist",
                "BMW unplugging iX at the end of 2026"):
            with self.subTest(title=title):
                self.assertIsNotNone(
                    crawler.rejection_reason(self.item(title)))
                self.assertFalse(crawler.looks_like_release(
                    self.item(title)))

    def test_model_name_fixes(self):
        self.assertEqual(crawler.model_from_title(
            "Ford Frontline set to launch in 2027", "Ford"), "Frontline")
        self.assertEqual(crawler.model_from_title(
            "Ford Ranger Super Duty: NZ pricing revealed", "Ford"),
            "Ranger Super Duty")
        self.assertEqual(crawler.model_from_title(
            "Facelift Hyundai Santa Fe officially revealed", "Hyundai"),
            "Santa Fe")
        self.assertEqual(crawler.model_from_title(
            "全新艾瑞泽 7 将于 1 月上市", "Chery"), "Arrizo 7")

    def test_commons_photo_requires_brand_model_and_cc(self):
        payload = {"query": {"pages": {
            "1": {"title": "File:2026 Nevo Q05.jpg", "imageinfo": [{
                "width": 4608, "height": 3456,
                "thumburl": "https://upload.wikimedia.org/q05.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:2026_Nevo_Q05.jpg",
                "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}]},
            "2": {"title": "File:Changan logo Q05.jpg", "imageinfo": [{
                "width": 4000, "height": 3000,
                "thumburl": "https://upload.wikimedia.org/logo.jpg",
                "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]},
            "3": {"title": "File:Changan Q05 press.jpg", "imageinfo": [{
                "width": 4000, "height": 3000,
                "thumburl": "https://upload.wikimedia.org/press.jpg",
                "extmetadata": {"LicenseShortName": {"value": "All rights reserved"}}}]},
        }}}
        found = crawler._commons_photo(
            "Changan", "Q05", fetch_json_fn=lambda url: payload)
        self.assertIsNotNone(found)
        self.assertIn("q05.jpg", found[0])
        self.assertIn("CC BY-SA", found[2])

    def test_facelift_rejects_pre_facelift_commons_photo(self):
        def page(title, url):
            return {"title": title, "imageinfo": [{
                "width": 4000, "height": 3000, "thumburl": url,
                "descriptionurl": "https://commons.wikimedia.org/wiki/"
                + title.replace(" ", "_"),
                "extmetadata": {"LicenseShortName":
                                {"value": "CC BY-SA 4.0"}}}]}
        payload = {"query": {"pages": {
            "1": page("File:2024 Omoda 5 Comfort.jpg",
                      "https://upload.wikimedia.org/2024_omoda_5.jpg"),
            "2": page("File:2025 Omoda 5 facelift.jpg",
                      "https://upload.wikimedia.org/2025_omoda_5.jpg"),
        }}}
        # 2027 facelift: 2024 pre-facelift rejected, filename-flagged
        # facelift photo accepted despite predating release-year-1.
        found = crawler._commons_photo(
            "Omoda", "5", fetch_json_fn=lambda url: payload,
            min_year=2026)
        self.assertIsNotNone(found)
        self.assertIn("2025_omoda_5", found[0])
        payload["query"]["pages"].pop("2")
        self.assertIsNone(crawler._commons_photo(
            "Omoda", "5", fetch_json_fn=lambda url: payload,
            min_year=2026))
        # Without min_year the 2024 photo is fine (non-facelift).
        self.assertIsNotNone(crawler._commons_photo(
            "Omoda", "5", fetch_json_fn=lambda url: payload))

    def test_photo_wrong_generation(self):
        entry = {"brand": "Omoda", "model": "5",
                 "variantKind": "derivative",
                 "derivativeType": "facelift",
                 "releaseDate": {"start": "2027-01-01"}}
        self.assertEqual(crawler._facelift_min_year(entry), 2026)
        self.assertTrue(crawler._photo_wrong_generation(
            entry, "https://thumb.wikimedia.org/2024_Omoda_5.jpg"))
        self.assertFalse(crawler._photo_wrong_generation(
            entry, "https://thumb.wikimedia.org/2026_Omoda_5.jpg"))
        self.assertFalse(crawler._photo_wrong_generation(
            entry, "https://cdn.example.com/2024_Omoda_5.jpg"))
        entry["derivativeType"] = None
        entry["variantKind"] = None
        self.assertIsNone(crawler._facelift_min_year(entry))

    def test_photo_model_year_matching(self):
        # Model year in filename/caption vs release year +-1.
        self.assertEqual(crawler._photo_model_years(
            "/thumb/4/42/2024_Subaru_Outback.jpg/1280px-2024_Subaru.jpg"),
            [2024])
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:2024 Hyundai Santa Fe.jpg"))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:2026 Hyundai Santa Fe.jpg"))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Hyundai Santa Fe.jpg",
            caption="The 2027 model year Santa Fe"))
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Hyundai Santa Fe.jpg",
            caption="2024 Hyundai Santa Fe"))
        # Taken date only: older than release-1 = predecessor.
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Xiaomi SU7 Ultra (April 7, 2025).jpg"))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Toyota Corolla Concept 2025.jpg",
            concept=True))
        # No year at all: only passes without an evidence
        # requirement; resolver/audit candidates need positive
        # model-year evidence.
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:XPeng GX 002.jpg"))
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:XPeng GX 002.jpg", require_evidence=True))
        self.assertEqual(crawler._photo_taken_year(
            "2025:04:07 10:00:00"), 2025)

    def test_commons_rejects_predecessor_model_year(self):
        def page(title, url, desc=""):
            return {"title": title, "imageinfo": [{
                "width": 4000, "height": 3000, "thumburl": url,
                "descriptionurl": "https://commons.wikimedia.org/wiki/"
                + title.replace(" ", "_"),
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                    "ImageDescription": {"value": desc}}}]}
        payload = {"query": {"pages": {
            "1": page("File:2024 Subaru Outback.jpg",
                      "https://upload.wikimedia.org/2024_outback.jpg"),
            "2": page("File:Subaru Outback front.jpg",
                      "https://upload.wikimedia.org/outback.jpg",
                      desc="2027 Subaru Outback"),
        }}}
        found = crawler._commons_photo(
            "Subaru", "Outback", fetch_json_fn=lambda url: payload,
            release_year=2027)
        self.assertIsNotNone(found)
        self.assertIn("outback.jpg", found[0])
        self.assertNotIn("2024", found[0])

    def test_photo_motif_suspect(self):
        self.assertTrue(crawler._photo_motif_suspect(
            "https://x.example/brand-logo.png"))
        self.assertTrue(crawler._photo_motif_suspect(
            "https://x.example/fleet-arrival.jpg"))
        self.assertFalse(crawler._photo_motif_suspect(
            "https://x.example/model-front-2026.jpg"))


class TestLateCrawl20261228(unittest.TestCase):
    """Timo late-crawl false positives: company news, comparison
    brands, quarter-as-model, stale Wikimedia generations."""

    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_company_news_rejected(self):
        for title in (
                "Xiaomi open-source voice model OmniVoice passes 18m downloads, 600 languages",
                "Tesla Engineer Reveals A Simple Trick to Boost Winter Range",
                "Leapmotor, Opel sign deal to develop new C-segment SUV for 2028 launch",
                "Li Auto accelerates Asia-Pacific expansion as 5 markets prepare launch",
                "10+ New Luxury SUVs To Wait For In 2027 In India",
                "Xpeng ramps up physical AI push with Q2 2027 Iron robot launch"):
            self.assertEqual(crawler.rejection_reason(self.item(title)),
                             "company-news", title)

    def test_good_entries_still_pass(self):
        for title in (
                "BYD unveils Ocean lineup flagship MPV Whale, launch Q1 2027",
                "Zeekr sets November 27 launch for 2027 7X",
                "Nio plans to launch all-new ET5 Touring in Q2 2027",
                "Geely will present two new models at Brussels Motor Show"):
            self.assertIsNone(crawler.rejection_reason(self.item(title)),
                              title)

    def test_quarter_is_not_a_model(self):
        self.assertNotEqual(
            crawler.model_from_title(
                "Li Auto debuts Mega, deliveries begin Q1 2027",
                "Li Auto"), "Q1")

    def test_comparison_brand_does_not_claim(self):
        sources = json.loads(
            (Path(__file__).resolve().parents[2] / "backend" / "sources.json").read_text())["sources"]
        found = crawler.detect_brand(
            "Audi-resembling Chery Arrizo 7 sedan launched in China",
            sources)
        self.assertEqual(found[0], "Chery")

    def test_stale_wikimedia_generations(self):
        # IAA caption year is evidence, not a concept bypass (Sportage).
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Kia Sportage GT Line front.jpg",
            "IAA Frankfurt 2015", "2015-09-15"))
        # Explicit old year beats a "facelift" filename (Virtus).
        entry = {"brand": "Volkswagen", "model": "Virtus",
                 "variantKind": "derivative",
                 "releaseDate": {"start": "2026-12-11"}}
        self.assertTrue(crawler._photo_wrong_generation(
            entry, "https://upload.wikimedia.org/wikipedia/commons/"
                   "5/5a/2024_Volkswagen_Virtus_facelift.jpg"))
        # A prototype photo does not illustrate a non-concept
        # entry, however recent; for a concept entry it passes
        # with mention + year evidence within 4 years.
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Subaru Outback Wilderness Prototype.jpg",
            "", "2025-11-02"))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Subaru Outback Wilderness Prototype.jpg",
            "", "2025-11-02", concept=True))


class TestDailyCheck20261229(unittest.TestCase):
    """2026-12-29 crawl false positives, sorted out the same morning:
    GWM GT3 racer as "Ferrari GT3", Musk prediction scorecard as
    Tesla "命中率 25%", duplicate "Mahindra Beacon Teased"."""

    def item(self, title, summary=""):
        return {"title": title, "summary": summary}

    def test_gt3_race_car_is_motorsport_despite_generic_launch_words(self):
        title = "目标超越法拉利！长城首款超级跑车明年亮相：先上GT3赛车版"
        summary = ("长城汽车董事长魏建军在坦克700 GF发布会上透露，长城首款"
                   "GT3赛车计划于2027年6月至7月亮相，民用超跑继续推进。")
        self.assertEqual(
            crawler.rejection_reason(self.item(title, summary)),
            "motorsport")
        self.assertFalse(crawler.looks_like_release(
            self.item(title, summary)))

    def test_surpass_target_brand_does_not_claim(self):
        sources = json.loads(
            (Path(__file__).resolve().parents[2] / "backend"
             / "sources.json").read_text())["sources"]
        found = crawler.detect_brand(
            "目标超越法拉利！长城首款超级跑车明年亮相", sources)
        self.assertEqual(found[0], "Great Wall")
        found = crawler.detect_brand(
            "New GWM supercar to surpass Ferrari, debuts in 2027",
            sources)
        self.assertEqual(found[0], "Great Wall")

    def test_prediction_scorecard_is_company_news(self):
        title = "命中率 25%：马斯克两年立下 28 个特斯拉 Flag，只兑现了 7 个"
        self.assertEqual(crawler.rejection_reason(self.item(title)),
                         "company-news")
        self.assertEqual(crawler._clean_model("命中率 25%", "Tesla"), "")

    def test_teased_is_not_part_of_model_name(self):
        self.assertEqual(
            crawler.model_from_title(
                "Mahindra Beacon Teased Again – Soft-Close Doors & "
                "Frameless Windows Confirmed", "Mahindra"),
            "Beacon")
        self.assertEqual(crawler._clean_model("Beacon Teased",
                                              "Mahindra"), "")


class TestWikimediaYearEvidence(unittest.TestCase):
    """Strengthened Wikimedia year evidence (2026-12-28): Mazda
    Spirit Racing 3 / Toyota Corolla / Ford F-150 stale photos."""

    def test_mazda_concept_photo_for_non_concept_entry(self):
        filename = ("File:Mazda BPXXXR Mazda3 (MAZDA SPIRIT RACING "
                    "3 concept) (Ent No.-) (24021012180).jpg")
        caption = ("On display at INTEX OSAKA (OSAKA AUTO MESSE), "
                   "10th February 2024")
        reasons = crawler._photo_year_reasons(
            2027, filename, caption, taken="2024-02-10",
            uploaded="2024-02-26", require_evidence=True,
            brand="Mazda", model="Spirit Racing 3")
        self.assertEqual(
            reasons, ["concept-photo-for-non-concept-entry"])
        # The same photo is acceptable evidence for an actual
        # concept entry: mention + 2024 within 4 years of 2027.
        self.assertTrue(crawler._photo_year_ok(
            2027, filename, caption, taken="2024-02-10",
            uploaded="2024-02-26", concept=True))

    def test_corolla_taken_date_is_not_model_year_evidence(self):
        # Filename/description carry no model year; the Nov 2026
        # photo/upload date alone must not pass for the 2027 car.
        reasons = crawler._photo_year_reasons(
            2027,
            "File:White Toyota Corolla sedan in San Jose "
            "California dllu.jpg",
            "A white Toyota Corolla sedan parked on a residential "
            "street in San Jose, California",
            taken="2026-11-14", uploaded="2026-11-15",
            require_evidence=True, brand="Toyota", model="Corolla",
            categories="Category:Toyota Corolla (E210) sedans",
            expect_new_generation=True, generation_ordinals=[13])
        self.assertEqual(reasons, ["no-model-year-evidence"])
        # Even a "2026" label does not rescue the old generation
        # when categories say it was introduced in 2018 and the
        # entry is the new generation.
        reasons = crawler._photo_year_reasons(
            2027, "File:2026 Toyota Corolla.jpg",
            categories=("Category:2026 Toyota Corolla | "
                        "Category:Automobiles introduced in 2018"),
            require_evidence=True, brand="Toyota", model="Corolla",
            expect_new_generation=True)
        self.assertTrue(any(r.startswith(
            "generation-introduced-too-old") for r in reasons))
        # Without the new-generation expectation the same labelled
        # photo is fine (facelift/derivative of that generation).
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:2026 Toyota Corolla.jpg",
            categories=("Category:2026 Toyota Corolla | "
                        "Category:Automobiles introduced in 2018"),
            require_evidence=True, brand="Toyota", model="Corolla"))

    def test_ford_show_photo_and_model_year_from_entry_text(self):
        entry = {"brand": "Ford", "model": "F-150",
                 "releaseDate": {"start": "2026-12-28",
                                 "originalText":
                                 "2027 款福特 F-150 猛禽上市发布会"}}
        self.assertEqual(crawler._photo_release_year(entry), 2027)
        reasons = crawler._photo_year_reasons(
            2027,
            "File:Ford F-150 (fourteenth generation) "
            "Rutesheimer Autoschau 2025 DSC 9217.jpg",
            "Ford F-150 (fourteenth generation) at Rutesheimer "
            "Autoschau 2025",
            taken="2025-05-25", uploaded="2025-05-26",
            require_evidence=True, brand="Ford", model="F-150",
            categories="Category:Ford F-150 (fourteenth generation)")
        self.assertIn("no-model-year-evidence", reasons)
        self.assertIn("taken-before-release:2025<2026", reasons)
        self.assertIn("upload-before-release:2025<2026", reasons)

    def test_category_and_caption_model_year_evidence(self):
        # Category-only evidence.
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Nevo Q05 front.jpg", require_evidence=True,
            categories="Category:2026 Nevo Q05",
            brand="Changan", model="Q05"))
        # Caption year adjacent to brand/model.
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Toyota Corolla sedan dllu.jpg",
            "A 2026 Toyota Corolla sedan in San Jose",
            require_evidence=True, brand="Toyota", model="Corolla"))
        # Trailing filename year counts; month/show years do not.
        self.assertEqual(crawler._photo_model_years(
            "File:Lancia Gamma HF Integrale 2026.jpg"), [2026])
        self.assertEqual(crawler._photo_model_years(
            "File:Blue Xiaomi SU7 in Shanghai May 2026.jpg"), [])
        self.assertEqual(crawler._photo_model_years(
            "File:Nissan Elgrand at Japan Mobility Show Kansai "
            "2025.jpg"), [])

    def test_generation_range_and_ordinal_contradictions(self):
        # Closed generation range ending before the release.
        reasons = crawler._photo_year_reasons(
            2027, "File:2026 Toyota Corolla.jpg",
            "Twelfth generation (2018–2026) Corolla",
            require_evidence=True, brand="Toyota", model="Corolla",
            generation_ordinals=[13])
        self.assertIn("generation-ended:2018-2026<2027", reasons)
        self.assertTrue(any(r.startswith(
            "generation-ordinal-mismatch") for r in reasons))
        # Matching ordinal + open range passes.
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:2027 Toyota Corolla.jpg",
            "Thirteenth generation Corolla, production 2027-",
            require_evidence=True, brand="Toyota", model="Corolla",
            generation_ordinals=[13]))

    def test_upload_mismatch_contradicts_model_year_label(self):
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:2027 Ford F-150.jpg",
            uploaded="2024-05-01", require_evidence=True))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:2027 Ford F-150.jpg",
            uploaded="2026-12-01", require_evidence=True))

    def test_concept_entry_requirements(self):
        # Mention + year evidence within 4 years required.
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:2026 Brand Model front.jpg", concept=True))
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Brand Model Concept.jpg", concept=True))
        self.assertFalse(crawler._photo_year_ok(
            2027, "File:Brand Model Concept 2022.jpg",
            concept=True))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Brand Model at Japan Mobility Show 2025.jpg",
            concept=True))
        self.assertTrue(crawler._photo_year_ok(
            2027, "File:Brand Model Concept 2026.jpg",
            concept=True))

    def test_commons_photo_uses_categories_and_upload_date(self):
        def page(title, url, categories=(), timestamp="2026-11-01"):
            return {"title": title,
                    "categories": [{"title": c} for c in categories],
                    "imageinfo": [{
                        "width": 4000, "height": 3000,
                        "thumburl": url, "timestamp": timestamp,
                        "descriptionurl":
                        "https://commons.wikimedia.org/wiki/"
                        + title.replace(" ", "_"),
                        "extmetadata": {
                            "LicenseShortName":
                            {"value": "CC BY-SA 4.0"},
                            "ImageDescription":
                            {"value": "A Toyota Corolla sedan"},
                            "DateTimeOriginal":
                            {"value": "2026:11:14 14:33:00"}}}]}
        payload = {"query": {"pages": {
            # Dated 2026, old-generation category, no model year.
            "1": page("File:White Toyota Corolla sedan dllu.jpg",
                      "https://upload.wikimedia.org/corolla_old.jpg",
                      categories=("Category:Toyota Corolla (E210)",)),
            # No filename year, but category carries the model year.
            "2": page("File:Toyota Corolla sedan front.jpg",
                      "https://upload.wikimedia.org/corolla_new.jpg",
                      categories=("Category:2026 Toyota Corolla",)),
        }}}
        urls = []
        found = crawler._commons_photo(
            "Toyota", "Corolla",
            fetch_json_fn=lambda url: urls.append(url) or payload,
            release_year=2027)
        self.assertIsNotNone(found)
        self.assertIn("corolla_new.jpg", found[0])
        self.assertTrue(any("categories" in u and "timestamp" in u
                            for u in urls))

    def test_wikipedia_photo_uses_commons_metadata(self):
        wiki = {"query": {"pages": {"1": {
            "title": "BYD Ti7",
            "thumbnail": {"source":
                          "https://thumb.wikimedia.org/wikipedia/"
                          "commons/thumb/b/b2/Fangchengbao_Ti7_004.jpg/"
                          "1280px-Fangchengbao_Ti7_004.jpg"}}}}}
        commons = {"query": {"pages": {"2": {
            "title": "File:Fangchengbao Ti7 004.jpg",
            "categories": [{"title": "Category:2026 BYD Ti7"}],
            "imageinfo": [{"timestamp": "2026-10-01T00:00:00Z",
                           "extmetadata": {}}]}}}}

        def fetch(url):
            return commons if "commons.wikimedia" in url else wiki
        found = crawler._wikipedia_photo(
            "BYD", "Ti7", fetch_json_fn=fetch, release_year=2026)
        self.assertIsNotNone(found)
        # Without Commons metadata the year-less infobox filename
        # is not evidence and the photo is rejected.
        self.assertIsNone(crawler._wikipedia_photo(
            "BYD", "Ti7",
            fetch_json_fn=lambda url: wiki
            if "en.wikipedia" in url else None,
            release_year=2026))

    def test_audit_wikimedia_photos(self):
        releases = [
            {"id": "mazda", "brand": "Mazda",
             "model": "Spirit Racing 3",
             "releaseDate": {"start": "2027-01-15"},
             "imageOriginalUrl":
             "https://thumb.wikimedia.org/Mazda_Spirit_Racing_3_"
             "concept.jpg"},
            {"id": "corolla", "brand": "Toyota", "model": "Corolla",
             "releaseDate": {"start": "2027-01-17"},
             "imageOriginalUrl":
             "https://thumb.wikimedia.org/White_Toyota_Corolla_"
             "sedan_dllu.jpg"},
            {"id": "ford", "brand": "Ford", "model": "F-150",
             "releaseDate": {"start": "2026-12-28",
                             "originalText": "2027 款福特 F-150 猛禽"},
             "imageOriginalUrl":
             "https://thumb.wikimedia.org/Ford_F-150_"
             "(fourteenth_generation)_Autoschau_2025.jpg"},
            {"id": "good", "brand": "Omoda", "model": "4 EV",
             "releaseDate": {"start": "2027-01-17"},
             "imageOriginalUrl":
             "https://thumb.wikimedia.org/2026_Omoda_4_EV.jpg"},
            # OEM-hosted original with only a Commons credit is
            # not a Wikimedia photo and is not audited.
            {"id": "oem", "brand": "Buick", "model": "GL8",
             "releaseDate": {"start": "2026-11-25"},
             "imageOriginalUrl": "https://cdn.example.com/gl8.jpg",
             "imageCreditUrl":
             "https://commons.wikimedia.org/wiki/File:BUICK_GL8.jpg"},
        ]
        audit = crawler.audit_wikimedia_photos(releases)
        self.assertEqual([a["id"] for a in audit],
                         ["mazda", "corolla", "ford"])
        self.assertEqual(audit[0]["reasons"],
                         ["concept-photo-for-non-concept-entry"])
        self.assertEqual(audit[2]["releaseYear"], 2027)
        # With Commons metadata fetched, category evidence can
        # rescue a filename that carries no year.
        def fetch(url):
            return {"query": {"pages": {"1": {
                "categories": [{"title":
                                "Category:2026 Toyota Corolla"}],
                "imageinfo": [{"timestamp": "2026-11-15T00:00:00Z",
                               "extmetadata": {}}]}}}}
        audit = crawler.audit_wikimedia_photos(
            [releases[1]], fetch_json_fn=fetch)
        self.assertEqual(audit, [])


class TestTi7LegalAndMarketGuards20261229(unittest.TestCase):
    """BYD Ti7: Hague court date became the Brazil release date, and the
    Australian launch (no market detected) merged into the KR entry."""

    def test_court_date_not_release_date(self):
        from datetime import date
        text = ("BYD promete lançar o SUV aqui em 2027 por cerca de "
                "R$ 450 mil. Em 11 de novembro, o Tribunal de Haia "
                "mandou a JLR destruir o material.")
        found = crawler.normalize_date(
            crawler.strip_legal_sentences(text), date(2026, 12, 28))
        # The 11 Nov court date must not surface; a bare year may stay
        # unextracted (TBA fallback) or come back as 2027 year precision.
        self.assertTrue(found is None or
                        (found["start"], found["precision"])
                        == ("2027-01-01", "year"))

    def test_australian_launch_attributes_au_not_source_country(self):
        kind, market = crawler.classify_release(
            "BYD seeks Aussie buyers for Ti7",
            "BYD is forging ahead with the Australian launch of its "
            "Ti7 SUV, sales commencing in mid-February 2027.",
            "South Korea")
        self.assertEqual((kind, market["code"]),
                         ("market_premiere", "AU"))


class TestPriceAndVerbPhraseModelGuards20261229(unittest.TestCase):
    """Manual-crawl findings: Lexus TZ became "389" (price PLN 389,900)
    and Genesis GV90 became "Is Already" (headline verb phrase)."""

    def test_price_number_not_model_lexus_tz(self):
        self.assertEqual(crawler.model_from_title(
            "Lexus TZ 2027 debiutuje w Polsce. 389 900 złotych "
            "rozpoczyna rozmowę", "Lexus",
            "Lexus TZ 2027 debiutuje w polskiej ofercie marki"), "TZ")
        self.assertEqual(crawler.model_from_title(
            "Lexus TZ priced from PLN 389,900 in Poland", "Lexus"), "TZ")

    def test_bare_numeric_model_survives(self):
        self.assertEqual(crawler.model_from_title(
            "Zeekr 009 debuts in Europe", "Zeekr"), "009")

    def test_verb_phrase_not_model_genesis_gv90(self):
        self.assertEqual(crawler.model_from_title(
            "Genesis Is Already Building Its Cadillac Escalade IQ Rival",
            "Genesis",
            "One of the most interesting releases this year is the "
            "Genesis GV90, given the slowdown in electric vehicle "
            "demand. While the GV90 is set to arrive in the U.S. in "
            "early 2027"), "GV90")
        kind, market = crawler.classify_release(
            "Genesis Is Already Building Its Cadillac Escalade IQ Rival",
            "While the GV90 is set to arrive in the U.S. in early 2027 "
            "to compete with the Cadillac Escalade IQ", "South Korea")
        self.assertEqual((kind, market["code"]), ("market_premiere", "US"))


class TestConfirmsDesignerDescriptorGuards20261229(unittest.TestCase):
    """Timo findings 2026-12-29: Mercedes "Confirms 5" (GLB India
    premiere), Ferrari "Enzo Designer" (Ken Okuyama Kode28), VW
    "electric city car" (ID. Up, duplicate of ID.1 entry)."""

    def test_confirms_n_launches_not_model(self):
        self.assertEqual(crawler.model_from_title(
            "Mercedes-Benz Confirms 5 Launches At 2027 Auto Expo, "
            "New GLB To Debut", "Mercedes-Benz",
            "The new Mercedes-Benz GLB will make its India premiere "
            "alongside the electric AMG GT 63 and GT 53"), "GLB")

    def test_designer_attribution_yields_summary_code(self):
        self.assertEqual(crawler.model_from_title(
            "Ferrari Enzo Designer Has a New Supercar Coming in 2027",
            "Ferrari",
            "The Kode28 Has Already Hit the Track. Ken Okuyama, the "
            "man behind the Ferrari Enzo, is cooking up another "
            "bespoke supercar. Take the Kode57: built on a Ferrari "
            "599 platform."), "Kode28")

    def test_generic_descriptor_phrase_not_model(self):
        self.assertEqual(crawler.model_from_title(
            "Volkswagen's new electric city car will revive Up name",
            "Volkswagen",
            "Volkswagen will revive the Up name for its entry-level "
            "city car that will launch next year"), "")
        # A single descriptor word can be a real model.
        self.assertEqual(crawler.model_from_title(
            "Honda City debuts in Thailand", "Honda"), "City")


class TestNightCrawl20261230Guards(unittest.TestCase):
    """2026-12-30 night crawl: XPeng CEO/robot interview, Result Japan
    RX-7-evoking custom model, Maruti listicle, Mitsubishi gallery
    count, VW rename headline with the old name."""

    def test_humanoid_robot_company_news_rejected(self):
        item = {"title": "何小鹏：三到四年后，小鹏人形机器人业务将比汽车更赚钱",
                "summary": "小鹏人形机器人 IRON 计划明年1月启动量产"}
        self.assertEqual(crawler.rejection_reason(item), "company-news")

    def test_custom_model_evoking_classic_rejected(self):
        item = {"title": "マツダ「RX-7」復活!? 「新たなスポーツカー」まもなく初公開！",
                "summary": "リザルトジャパンがマツダ「RX-7（FD3S型）」を"
                           "彷彿とさせるカスタムモデル「NEO-7」を公開予定です"}
        self.assertEqual(crawler.rejection_reason(item), "company-news")

    def test_cars_to_wait_for_listicle_rejected(self):
        item = {"title": "4 New Maruti Suzuki Hybrid & Electric Cars "
                         "To Wait For In 2027",
                "summary": "Maruti Suzuki could introduce a series "
                           "hybrid version of the Fronx"}
        self.assertEqual(crawler.rejection_reason(item), "company-news")

    def test_gallery_photo_count_not_model_pajero(self):
        self.assertEqual(crawler.model_from_title(
            "【新型パジェロ】画像100枚で徹底チェック!! 国内納車スタート",
            "Mitsubishi",
            "約7年ぶりに日本へ帰ってきた三菱の新型パジェロ"), "Pajero")

    def test_rename_headline_old_name_not_model(self):
        self.assertEqual(crawler.model_from_title(
            "2027 Volkswagen ID. Up – new name for ID. Every1 city EV",
            "Volkswagen",
            "the ID. Every1 will become the ID. Up next year"), "ID. Up")


class TestGacStructure20261230(unittest.TestCase):
    """2026-12-30: GAC Group is the parent, GAC Trumpchi/Aion/Hyptec
    are sub-brands; the GN8 PHEV is a GAC Trumpchi, not generic GAC."""

    SOURCES = [{"brand": b, "country": "China", "type": "oem"}
               for b in ("GAC Group", "GAC Trumpchi", "Aion", "Hyptec")]

    def test_trumpchi_attribution_latin_and_native(self):
        for title in ("GAC Trumpchi GN8 PHEV launches in Vietnam",
                      "Trumpchi GN8 PHEV launches in Vietnam",
                      "广汽传祺GN8 PHEV在越南市场上市",
                      "传祺E9即将上市"):
            self.assertEqual(crawler.detect_brand(title, self.SOURCES),
                             ("GAC Trumpchi", "China"), title)

    def test_group_leads_sub_brand_model_wins(self):
        self.assertEqual(crawler.detect_brand(
            "GAC Group to launch Trumpchi GN8 in 2027", self.SOURCES),
            ("GAC Trumpchi", "China"))
        self.assertEqual(crawler.detect_brand(
            "GAC Aion RT debuts in 2027", self.SOURCES), ("Aion", "China"))
        self.assertEqual(crawler.detect_brand(
            "广汽昊铂HT上市", self.SOURCES), ("Hyptec", "China"))

    def test_bare_gac_is_the_group(self):
        self.assertEqual(crawler.normalize_brand_name("GAC"), "GAC Group")
        self.assertEqual(crawler.normalize_brand_name("Trumpchi"),
                         "GAC Trumpchi")


class TestBydNioSubBrands20261230(unittest.TestCase):
    """2026-12-30 audit: Fangchengbao/Firefly models filed under the
    parent (BYD Tai 6/Tai 9/Shark, NIO Firefly) — same class as the
    GAC Trumpchi fix. Parent-first headlines must attribute the
    sub-brand, incl. CnEVPost's spaced "Fang Cheng Bao"."""

    SOURCES = [{"brand": b, "country": "China", "type": "oem"}
               for b in ("BYD", "Fangchengbao", "Yangwang", "Denza",
                         "NIO", "Firefly", "Onvo")]

    def test_parent_first_sub_brand_wins(self):
        cases = {
            "BYD Fang Cheng Bao launches its largest SUV Tai 9":
                "Fangchengbao",
            "BYD Fang Cheng Bao plans to launch Tai 6 in H1 2027":
                "Fangchengbao",
            "Nio Firefly unveils new 'Glow Rod' edition": "Firefly",
            "Nio Firefly debuts Haven special edition in Oslo":
                "Firefly",
            "BYD Yangwang U9 launches in 2027": "Yangwang",
            "Nio Onvo L90 launches in 2027": "Onvo",
        }
        for title, brand in cases.items():
            self.assertEqual(crawler.detect_brand(title, self.SOURCES),
                             (brand, "China"), title)

    def test_parent_models_stay_parent(self):
        self.assertEqual(crawler.detect_brand(
            "BYD launches third-gen Qin Plus EV in China", self.SOURCES),
            ("BYD", "China"))
        self.assertEqual(crawler.detect_brand(
            "Nio plans to launch the ES6 in Q2 2027", self.SOURCES),
            ("NIO", "China"))


class TestScorpioSouthAfrica20261230(unittest.TestCase):
    """Mahindra Scorpio-N facelift: South Africa market entry, missed
    because "bringing ... to South Africa" / "South African-market"
    carried no launch-near signal and "Africa" shadowed "South Africa"."""

    def test_bringing_to_south_africa_is_za_market_premiere(self):
        kind, market = crawler.classify_release(
            "Mahindra bringing facelift Scorpio-N to South Africa",
            "Early 2027 arrival approved for facelift Mahindra "
            "Scorpio-N. It has received approval for South Africa "
            "from early next year. The South African-market Scorpio-N "
            "will retain the 2.2-litre mHawk turbodiesel.")
        self.assertEqual((kind, market["code"]),
                         ("market_premiere", "ZA"))

    def test_passing_south_africa_mention_no_market(self):
        kind, market = crawler.classify_release(
            "Mahindra Scorpio-N facelift revealed in India",
            "The model was photographed testing in South Africa "
            "last year; Indian prices follow soon.")
        self.assertNotEqual(market and market["code"], "ZA")


class TestSeresHimaStructure20261230(unittest.TestCase):
    """2026-12-30: ownership vs alliance. AITO/AIVA belong to Seres
    Group, Luxeed to Chery, Stelato to BAIC, Maextro to JAC, Shangjie
    to SAIC; HIMA is only the Huawei alliance tag, not a group."""

    SOURCES = [{"brand": b, "country": "China", "type": "oem"}
               for b in ("Seres", "Seres Group", "AITO", "AIVA", "Chery",
                         "Luxeed", "BAIC", "Stelato", "JAC", "Maextro",
                         "SAIC", "Shangjie", "HIMA")]

    def test_owner_leads_sub_brand_model_wins(self):
        cases = {
            "Seres Group to launch AITO M8 in 2027": "AITO",
            "Seres AITO M8 launch": "AITO",
            "赛力斯问界M8上市": "AITO",
            "Chery Luxeed S7 debuts": "Luxeed",
            "BAIC Stelato S9 launch": "Stelato",
            "JAC Maextro S800 debut": "Maextro",
            "SAIC Shangjie H5 launch": "Shangjie",
            # Alliance lead must not become the entry brand.
            "HIMA AITO M9 launch": "AITO",
            "HIMA Luxeed S7 launch": "Luxeed",
            "鸿蒙智行问界M9上市": "AITO",
        }
        for title, brand in cases.items():
            self.assertEqual(crawler.detect_brand(title, self.SOURCES),
                             (brand, "China"), title)

    def test_brands_registry_ownership_and_alliance(self):
        import json as _json
        from pathlib import Path as _Path
        brands = _json.loads((_Path(__file__).resolve().parents[2]
                              / "assets" / "brands.json")
                             .read_text(encoding="utf-8"))["brands"]
        owners = {"AITO": "Seres Group", "AIVA": "Seres Group",
                  "Seres": "Seres Group", "Luxeed": "Chery",
                  "Stelato": "BAIC", "Maextro": "JAC",
                  "Shangjie": "SAIC"}
        for brand, owner in owners.items():
            self.assertEqual(brands[brand]["parentBrand"], owner, brand)
        for brand in ("AITO", "Luxeed", "Stelato", "Maextro", "Shangjie"):
            self.assertEqual(brands[brand].get("alliance"), "HIMA", brand)
        self.assertIn("Seres Group", brands)


class TestRobustness20261231(unittest.TestCase):
    """Timo screenshots 2026-12-31: verb-phrase/software/chip junk."""

    def test_verb_phrase_models_rejected(self):
        self.assertEqual(crawler._clean_model("EVs Have Arrived", "Geely"), "")
        self.assertEqual(crawler._clean_model("Debuting", "Kia"), "")
        self.assertEqual(crawler._clean_model("FSD", "Tesla"), "")

    def test_software_and_component_rejected(self):
        cases = [
            ("Tesla FSD (Supervised) V14 coming soon to Malaysia", ""),
            ("Frore Launches AirJet Mini G3 Solid-State Active Cooling Chip", ""),
            ("Valenti launches Jewel LED Tail Lamps for Toyota ProBox", ""),
            ("Kia Debuting Body-Swap Vehicle Tech And Logistics Robotics", ""),
        ]
        for title, summary in cases:
            self.assertIsNotNone(
                crawler.rejection_reason({"title": title, "summary": summary}),
                title)

    def test_japanese_probox_transliterated(self):
        self.assertEqual(crawler._clean_model("プロボックス", "Toyota"), "Probox")


class TestQuarantine20261231(unittest.TestCase):
    """Check first, then live (Timo 2026-12-31): uncertain new
    entries wait in data/quarantine.json; official sources bypass;
    a second source or the daily check promotes them (data-only)."""

    def entry(self, id_, brand="BYD", model="Seal 08", score=80,
              official=False, source_url=None, original=None, **extra):
        original = original or (
            f"{brand} {model} world premiere in September 2027. "
            "Launch details.")
        entry = {
            "id": id_, "brand": brand, "brandCountry": "China",
            "model": model, "isDemo": False,
            "releaseDate": {"start": "2027-09-01", "end": "2027-09-30",
                            "precision": "month",
                            "label": "September 2027"},
            "imageUrl": None, "imageSource": None,
            "imageCreditUrl": None, "imageOriginalUrl": None,
            "logoUrl": None,
            "source": {"name": "Outlet",
                       "url": source_url or f"https://example.com/{id_}"},
            "releaseKind": "world_premiere", "market": None,
            "eventPhase": "premiere", "eventName": None,
            "eventCity": None,
            "confidence": "confirmed" if official else "likely",
            "confidenceScore": score, "scoreReasons": ["base:40"],
            "officialSource": official,
            "variantKind": None, "derivativeType": None,
            "createdAt": "2026-12-31", "details": None,
            "description": {"en": original, "de": original,
                            "original": original, "method": "manual"},
        }
        entry["sources"] = [dict(entry["source"])]
        entry.update(extra)
        return entry

    def test_score_real_vs_junk_shapes(self):
        real = self.entry("crawl-real")
        score, _ = crawler.score_new_entry(
            real, "BYD Seal 08 world premiere in September 2027",
            "Launch details.", source_type="news")
        self.assertGreaterEqual(score, crawler.QUARANTINE_PUBLISH_SCORE)
        for brand, model, title in (
                ("Geely", "EVs Have Arrived",
                 "Geely EVs have arrived in Canada"),
                ("Kia", "Debuting", "Kia debuting body-swap robot"),
                ("Tesla", "FSD", "Tesla FSD rolls out in Malaysia"),
                ("Mercedes-Benz", "Confirms 5",
                 "Mercedes-Benz confirms 5 launches in India"),
                ("Genesis", "Is Already",
                 "Genesis is already building the GV90"),
                ("Maruti Suzuki", "Hybrid",
                 "Maruti Suzuki hybrid MPV coming in 2027")):
            junk = self.entry("crawl-junk", brand=brand, model=model)
            score, reasons = crawler.score_new_entry(
                junk, title, "", source_type="news")
            self.assertLess(score, crawler.QUARANTINE_LOW_SCORE,
                            (brand, model, score, reasons))

    def test_score_article_type_penalties_20270101(self):
        # 2027-01-01 audit: sales stats / promo / AI game / listicles
        # scored 70-90 and published; all must quarantine now.
        for brand, model, title in (
                ("NIO", "ES8", "全新ES8一年卖出超13万辆！蔚来年交付突破40万台"),
                ("Mahindra", "612 Units",
                 "Mahindra Sales Dec 2026 – SUVs Up 23% To 62,612 Units"),
                ("Tesla", "Grok 5", "开特斯拉飞跃前车：Grok 5 造出赛道游戏"),
                ("Xiaomi", "YU7", "小米YU7新年购车权益公布：3年0息"),
                ("Mercedes-Benz", "Cars Worth",
                 "5 New Mercedes-Benz Cars Worth Waiting For In 2027")):
            junk = self.entry("crawl-junk2", brand=brand, model=model)
            score, reasons = crawler.score_new_entry(
                junk, title, "", source_type="news")
            self.assertLess(score, crawler.QUARANTINE_PUBLISH_SCORE,
                            (brand, model, score, reasons))

    def test_score_stats_de_zh_appliance_20270102(self):
        # 2027-01-02 evening crawl: DE delivery stats and a ZH
        # units-count headline published at 70/80; a Xiaomi rice
        # cooker reached quarantine. All must quarantine now.
        for brand, model, title in (
                ("Tesla", "Q4",
                 "Tesla Q4 2026: Rekord mit rund 511.000 "
                 "Auslieferungen"),
                ("Chery", "300万辆",
                 "300万辆、125万辆、210万辆！奇瑞集团2026年实现"
                 "三个突破"),
                ("Xiaomi", "3C",
                 "小米米家电饭煲 3C 预售：0 氟涂层钛陶瓷胆")):
            junk = self.entry("crawl-junk3", brand=brand, model=model)
            score, reasons = crawler.score_new_entry(
                junk, title, "", source_type="news")
            self.assertLess(score, crawler.QUARANTINE_PUBLISH_SCORE,
                            (brand, model, score, reasons))

    def test_score_existing_model_news_20270101(self):
        # 2027-01-01 evening audit: equipment/colour/promo news
        # about models already on sale scored exactly 70 and
        # published. Titles below are representative reconstructions
        # of those three patterns, not the original headlines.
        for brand, model, title in (
                ("Onvo", "ES6",
                 "Onvo ES6 adds new trim level with equipment upgrade"),
                ("Onvo", "L60",
                 "Onvo L60 gets new colour option"),
                ("Xiaomi", "SU7",
                 "小米SU7新增配色，配置升级并降价"),
                ("Xiaomi", "SU7",
                 "Xiaomi SU7: Preissenkung und neue Farbe"),
                # Bare 上市/launch attaches to the trim itself and
                # must not exempt; "all-new colour" is not a car.
                ("Xiaomi", "SU7",
                 "小米SU7新增车型上市，配置升级"),
                ("Xiaomi", "SU7",
                 "Xiaomi SU7 gets all-new colour and price cut")):
            junk = self.entry("crawl-existing", brand=brand, model=model)
            score, reasons = crawler.score_new_entry(
                junk, title, "", source_type="news")
            self.assertIn("existing-model-news:-30", reasons,
                          (brand, model, title, score, reasons))
            self.assertLess(score, crawler.QUARANTINE_PUBLISH_SCORE,
                            (brand, model, title, score, reasons))

    def test_score_existing_model_news_launch_exemption(self):
        # A genuine launch/facelift/new generation that mentions a
        # colour, trim or price keeps its score: no penalty at all.
        for brand, model, title in (
                ("BYD", "Seal 08",
                 "BYD Seal 08 world premiere: all-new electric sedan "
                 "in a new color"),
                ("Xiaomi", "YU8",
                 "全新车型小米YU8首发，新增配色同步公布"),
                ("Volkswagen", "Golf",
                 "VW Golf facelift gets new color and "
                 "equipment upgrade"),
                ("Volkswagen", "Golf",
                 "VW Golf Modellpflege mit neuer Lackierung"),
                ("Toyota", "Corolla",
                 "Toyota Corolla new generation debuts with "
                 "new trim levels")):
            entry = self.entry("crawl-launch", brand=brand, model=model)
            score, reasons = crawler.score_new_entry(
                entry, title, "", source_type="news")
            self.assertNotIn("existing-model-news:-30", reasons,
                             (brand, model, title, score, reasons))
            self.assertGreaterEqual(
                score, crawler.QUARANTINE_PUBLISH_SCORE,
                (brand, model, title, score, reasons))

    def test_score_native_script_not_penalised(self):
        entry = self.entry("crawl-pajero", brand="Mitsubishi",
                           model="Pajero")
        score, reasons = crawler.score_new_entry(
            entry, "【新型パジェロ】国内納車スタート",
            "三菱の新型パジェロ。2026年12月17日の発売とともに納車が始まった。",
            source_type="news")
        self.assertIn("model-native-script:+10", reasons)
        self.assertGreaterEqual(score, 40)

    def test_partition_publish_quarantine_official_hard_reject(self):
        live = [self.entry("crawl-live", model="Ti7")]
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-good", score=85),
             self.entry("crawl-weak", model="Whale", score=55),
             self.entry("crawl-official", model="Unknown model",
                        score=30, official=True),
             self.entry("crawl-twin", model="Ti7", score=40),
             self.entry("crawl-blocked", model="Shark", score=90),
             self.entry("crawl-software", brand="Tesla", model="FSD",
                        score=90,
                        original="Tesla FSD (Supervised) V14 coming "
                                 "soon to Malaysia. Software rollout.")],
            live, [], {"crawl-blocked"}, today="2026-12-31")
        self.assertEqual({e["id"] for e in publish},
                         {"crawl-good", "crawl-official", "crawl-twin"})
        self.assertEqual([e["id"] for e in pending], ["crawl-weak"])
        self.assertEqual(pending[0]["quarantine"]["tier"], "uncertain")
        self.assertEqual(pending[0]["quarantine"]["quarantinedAt"],
                         "2026-12-31")
        self.assertEqual(funnel["rejectedBlocked"], 1)
        self.assertEqual(funnel["rejectedHard"], 1)
        self.assertEqual(funnel["officialBypass"], 1)
        self.assertEqual(funnel["duplicateOfLive"], 1)
        self.assertEqual(funnel["quarantinePending"], 1)

    def test_second_source_promotes_quarantine(self):
        held = crawler._quarantine_wrap(
            self.entry("crawl-first", score=55,
                       source_url="https://a.example/seal"),
            "below-publish-score", "2026-12-31")
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-second", score=55,
                        source_url="https://b.example/seal")],
            [], [held], set(), today="2027-01-01")
        self.assertEqual({e["id"] for e in publish},
                         {"crawl-first", "crawl-second"})
        self.assertEqual(pending, [])
        self.assertEqual(funnel["promotedSecondSource"], 1)
        first = next(e for e in publish if e["id"] == "crawl-first")
        self.assertEqual(first["promotedBy"], "second-source")
        self.assertNotIn("quarantine", first)

    def test_same_source_twin_stays_quarantined(self):
        held = crawler._quarantine_wrap(
            self.entry("crawl-first", score=55,
                       source_url="https://a.example/seal"),
            "below-publish-score", "2026-12-31")
        publish, pending, _funnel = crawler.partition_new_entries(
            [self.entry("crawl-again", score=55,
                        source_url="https://a.example/seal")],
            [], [held], set(), today="2027-01-01")
        self.assertEqual(publish, [])
        self.assertEqual([e["id"] for e in pending], ["crawl-first"])

    def test_same_article_ref_params_not_second_source(self):
        # Night crawl 2026-12-31: the same CnEVPost article via two
        # brand feeds (?ref=rss_geely vs another ref) promoted a
        # score-60 entry out of quarantine as a "second source".
        held = crawler._quarantine_wrap(
            self.entry(
                "crawl-first", score=60,
                source_url="https://cnevpost.com/2026/12/31/lynk/"
                           "?ref=rss_geely"),
            "below-publish-score", "2026-12-31")
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry(
                "crawl-again", score=60,
                source_url="https://www.cnevpost.com/2026/12/31/lynk"
                           "?ref=rss_all&utm_source=feed")],
            [], [held], set(), today="2027-01-01")
        self.assertEqual(publish, [])
        self.assertEqual([e["id"] for e in pending], ["crawl-first"])
        self.assertEqual(funnel["promotedSecondSource"], 0)
        # Same crawl, both twins held: still one article, one entry.
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-a", score=60,
                        source_url="https://cnevpost.com/x?ref=rss_geely"),
             self.entry("crawl-b", score=60,
                        source_url="https://cnevpost.com/x?ref=rss_all")],
            [], [], set(), today="2026-12-31")
        self.assertEqual(publish, [])
        self.assertEqual([e["id"] for e in pending], ["crawl-a"])
        self.assertEqual(funnel["promotedSecondSource"], 0)
        # A genuinely different article still promotes.
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-other", score=60,
                        source_url="https://cnevpost.com/other-story")],
            [], [held], set(), today="2027-01-01")
        self.assertEqual(funnel["promotedSecondSource"], 1)
        self.assertEqual(pending, [])

    def test_low_score_entries_do_not_confirm_each_other(self):
        # 2027-01-02: a score-25 non-car reached the app via
        # second-source promotion. Low-score (<40) twins must stay
        # quarantined for the semantic check, in both shapes.
        held = crawler._quarantine_wrap(
            self.entry("crawl-low-first", score=25,
                       source_url="https://a.example/seal"),
            "below-publish-score", "2027-01-01")
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-low-second", score=55,
                        source_url="https://b.example/seal")],
            [], [held], set(), today="2027-01-02")
        self.assertEqual(publish, [])
        self.assertEqual([e["id"] for e in pending],
                         ["crawl-low-first"])
        self.assertEqual(funnel["promotedSecondSource"], 0)
        # Same crawl, both low: neither publishes.
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-low-a", score=25,
                        source_url="https://a.example/seal"),
             self.entry("crawl-low-b", score=30,
                        source_url="https://b.example/seal")],
            [], [], set(), today="2027-01-02")
        self.assertEqual(publish, [])
        self.assertEqual([e["id"] for e in pending], ["crawl-low-a"])
        self.assertEqual(funnel["promotedSecondSource"], 0)
        # Uncertain-tier twins (>=40) still confirm each other.
        publish, pending, funnel = crawler.partition_new_entries(
            [self.entry("crawl-mid-a", score=45,
                        source_url="https://a.example/seal"),
             self.entry("crawl-mid-b", score=50,
                        source_url="https://b.example/seal")],
            [], [], set(), today="2027-01-02")
        self.assertEqual({e["id"] for e in publish},
                         {"crawl-mid-a", "crawl-mid-b"})
        self.assertEqual(funnel["promotedSecondSource"], 2)

    def test_promote_and_reject_are_data_only(self):
        held = crawler._quarantine_wrap(
            self.entry("crawl-held", score=55),
            "below-publish-score", "2026-12-31")
        junk = crawler._quarantine_wrap(
            self.entry("crawl-junk", model="Whale", score=45),
            "below-publish-score", "2026-12-31")
        quarantine = crawler.quarantine_document([held, junk])
        merged, remaining, report = crawler.promote_quarantine(
            {"schemaVersion": 1, "releases": []}, quarantine,
            ids=["crawl-held", "crawl-missing"], today="2027-01-01")
        self.assertEqual(report["promoted"], ["crawl-held"])
        self.assertEqual(report["skipped"],
                         {"crawl-missing": ["not-in-quarantine"]})
        self.assertEqual([r["id"] for r in merged["releases"]],
                         ["crawl-held"])
        self.assertEqual(merged["releases"][0]["promotedBy"],
                         "daily-check")
        self.assertNotIn("quarantine", merged["releases"][0])
        remaining, rejected = crawler.reject_quarantine(
            remaining, ["crawl-junk"])
        self.assertEqual([e["id"] for e in rejected], ["crawl-junk"])
        self.assertEqual(remaining["entries"], [])

    def test_quarantine_file_disjoint_from_live(self):
        import json as _json
        root = Path(__file__).resolve().parents[2]
        quarantine = crawler.load_quarantine(
            root / "data" / "quarantine.json")
        live_ids = {r["id"] for r in _json.loads(
            (root / "data" / "releases.json").read_text(
                encoding="utf-8"))["releases"]}
        pending_ids = [e["id"] for e in quarantine["entries"]]
        self.assertEqual(len(pending_ids), len(set(pending_ids)))
        self.assertFalse(live_ids & set(pending_ids))
        for entry in quarantine["entries"]:
            self.assertIn("quarantine", entry)


class TestNightCrawl20261231(unittest.TestCase):
    """Night-crawl audit 2026-12-31: photo references nulled although
    the image files exist, photo swap stamped a false update date,
    and "Geely's Lynk & Co ..." filed as Geely / model "Lynk & Co" /
    Date TBA instead of Lynk & Co / Unknown model / 2027."""

    def test_backfill_never_nulls_existing_photo(self):
        entry = {
            "id": "crawl-raval", "brand": "Cupra", "model": "Raval",
            "isDemo": False, "createdAt": "2026-12-20",
            "releaseDate": {"start": "2027-03-01"},
            "imageUrl": "assets/photos/crawl-raval.jpg",
            "imageSource": "Wikimedia Commons",
            "imageCreditUrl": "https://commons.wikimedia.org/wiki/"
                              "File:2024_Cupra_Raval.jpg",
            "imageOriginalUrl": "https://upload.wikimedia.org/"
                                "2024_Cupra_Raval.jpg",
            "source": {"name": "Outlet",
                       "url": "https://news.example/raval"},
            "sources": [{"name": "Outlet",
                         "url": "https://news.example/raval"}]}
        before = dict(entry)
        n = crawler.backfill_press_photos(
            [entry], [], og_image_fn=lambda s, i: None,
            adapter_items_fn=lambda s: [],
            resolver_fn=lambda e, s: None)
        # Photo references kept and no update stamp; the known
        # previous-generation photo (2024 file, 2027 release) is
        # labelled as a placeholder instead (Timo, 2026-12-31).
        self.assertEqual(n, 1)
        for key, value in before.items():
            self.assertEqual(entry[key], value, key)
        self.assertTrue(entry["photoIsPlaceholder"])
        self.assertEqual(entry["photoNote"], "previous_generation")
        self.assertNotIn("updatedAt", entry)

    def test_backfill_photo_fill_no_update_badge(self):
        entry = {
            "id": "crawl-gt53", "brand": "Mercedes-AMG",
            "model": "GT 53", "isDemo": False,
            "createdAt": "2026-12-20",
            "releaseDate": {"start": "2027-03-01"},
            "imageUrl": None, "imageSource": None,
            "imageCreditUrl": None, "imageOriginalUrl": None,
            "source": {"name": "Outlet",
                       "url": "https://news.example/gt53"},
            "sources": [{"name": "Outlet",
                         "url": "https://news.example/gt53"}]}
        n = crawler.backfill_press_photos(
            [entry], [], og_image_fn=lambda s, i: None,
            adapter_items_fn=lambda s: [],
            resolver_fn=lambda e, s: (
                "https://cdn.example/gt53.jpg",
                "https://news.example/gt53", "Mercedes-AMG"))
        self.assertEqual(n, 1)
        self.assertEqual(entry["imageUrl"],
                         "https://cdn.example/gt53.jpg")
        self.assertNotIn("updatedAt", entry)
        self.assertNotIn("updateKind", entry)

    def test_geely_possessive_lynk_unnamed_2027(self):
        # Current year on purpose: "to launch in <this year>" must
        # survive (regression 2027-01-01, night crawl died in tests
        # when the hardcoded 2027 became the current year).
        from datetime import datetime, timezone
        year = datetime.now(timezone.utc).year
        sources = [{"brand": b, "country": "China", "type": "oem"}
                   for b in ("Geely", "Lynk & Co")]
        title = ("Geely's Lynk & Co to launch first battery-swap "
                 f"model in {year}")
        self.assertEqual(crawler.detect_brand(title, sources),
                         ("Lynk & Co", "China"))
        self.assertEqual(crawler.model_from_title(title, "Lynk & Co"),
                         "")
        self.assertEqual(
            crawler._clean_model("Geely's Lynk & Co", "Lynk & Co"), "")
        self.assertEqual(crawler._clean_model("Denza Z", "Denza"),
                         "Denza Z")  # keep-prefix sub-brand unaffected
        # End to end: unnamed announced model, year precision.
        feed = ("<?xml version=\"1.0\"?><rss version=\"2.0\">"
                "<channel><item><title>"
                + title.replace("&", "&amp;") + "</title>"
                "<link>https://cnevpost.com/lynk?ref=rss_geely</link>"
                "<description>The new model will support battery "
                "swapping.</description></item></channel></rss>"
                ).encode()
        news = {"brand": "CnEVPost", "country": "China",
                "type": "news", "enabled": True,
                "feedUrl": "https://cnevpost.com/feed"}
        original_fetch = crawler.fetch
        crawler.fetch = lambda url, cache: (feed, {})
        try:
            entries, _ = crawler.crawl(
                [news] + sources, {}, delay=0,
                translate_fn=lambda t, a, b: "Übersetzt.",
                og_image_fn=None, article_date_fn=None)
        finally:
            crawler.fetch = original_fetch
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["brand"], "Lynk & Co")
        self.assertEqual(entries[0]["model"], "Unknown model")
        self.assertEqual(
            (entries[0]["releaseDate"]["start"],
             entries[0]["releaseDate"]["precision"]),
            (f"{year}-01-01", "year"))

class TestPhotoPlaceholder20261231(unittest.TestCase):
    """Timo: a kept photo known to show the previous generation /
    concept car is labelled "Placeholder image", not passed off as
    the new car; a proper replacement clears the label."""

    def entry(self, **kw):
        base = {"id": "crawl-x", "brand": "Zeekr", "model": "001",
                "isDemo": False, "createdAt": "2026-12-24",
                "variantKind": "derivative",
                "derivativeType": "facelift",
                "releaseDate": {"start": "2027-01-08"},
                "imageUrl": "assets/photos/crawl-x.jpg",
                "imageSource": "Zeekr",
                "imageCreditUrl": "https://www.zeekr.eu/models/001",
                "imageOriginalUrl": "https://cdn.example/"
                                    "2025_08_zeekr001_0001.jpg?w=1920",
                "source": {"name": "Outlet",
                           "url": "https://news.example/001"},
                "sources": [{"name": "Outlet",
                             "url": "https://news.example/001"}]}
        base.update(kw)
        return base

    def test_known_wrong_evidence_only(self):
        # Pre-facelift photo on a facelift entry (any host).
        self.assertEqual(
            crawler._photo_placeholder_note(self.entry()),
            "previous_generation")
        # Official concept shot on a non-concept entry.
        corolla = self.entry(
            brand="Toyota", model="Corolla", variantKind=None,
            derivativeType=None,
            imageOriginalUrl="https://global.toyota/images/"
                             "TOYOTA_COROLLA_CONCEPT_001.png")
        self.assertEqual(crawler._photo_placeholder_note(corolla),
                         "concept")
        # A teaser shot is not a concept car.
        emta = self.entry(
            brand="EMTA", model="Kei EV", variantKind="new_model",
            derivativeType=None,
            imageOriginalUrl="https://www.emtacar.com/lineup/"
                             "teaser/gallery-02.jpg")
        self.assertIsNone(crawler._photo_placeholder_note(emta))
        # No model-year evidence alone is not "known wrong": the
        # Cupra Raval show photo passes with Commons metadata.
        raval = self.entry(
            brand="Cupra", model="Raval", variantKind=None,
            derivativeType=None,
            releaseDate={"start": "2026-09-01"},
            imageOriginalUrl="https://thumb.wikimedia.org/"
                             "Cupra_Raval_Sindelfingen_2026_IMG.jpg")
        self.assertIsNone(crawler._photo_placeholder_note(raval))
        # Widths are not years (1920px press photo, facelift entry).
        wide = self.entry(
            imageOriginalUrl="https://cdn.example/1920_zeekr001.jpg")
        self.assertIsNone(crawler._photo_placeholder_note(wide))

    def test_backfill_labels_kept_and_clears_on_replacement(self):
        entry = self.entry()
        n = crawler.backfill_press_photos(
            [entry], [], og_image_fn=lambda s, i: None,
            adapter_items_fn=lambda s: [],
            resolver_fn=lambda e, s: None)
        self.assertEqual(n, 1)
        self.assertTrue(entry["photoIsPlaceholder"])
        self.assertEqual(entry["photoNote"], "previous_generation")
        # Placeholder entries stay in the resolver todo list; a
        # proper replacement clears the label.
        n = crawler.backfill_press_photos(
            [entry], [], og_image_fn=lambda s, i: None,
            adapter_items_fn=lambda s: [],
            resolver_fn=lambda e, s: (
                "https://cdn.example/2027_zeekr001_front.jpg",
                "https://news.example/001", "Zeekr"))
        self.assertEqual(n, 1)
        self.assertNotIn("photoIsPlaceholder", entry)
        self.assertNotIn("photoNote", entry)

    def test_gate_rejects_label_without_photo(self):
        entry = self.entry(imageUrl=None, imageSource=None,
                           imageCreditUrl=None,
                           photoIsPlaceholder=True,
                           photoNote="previous_generation",
                           confidence="likely", eventPhase="launch",
                           releaseKind="market_premiere",
                           description={"en": "x", "de": "y",
                                        "original": "Zeekr 001 launch",
                                        "method": "manual"})
        self.assertIn("photo-placeholder",
                      crawler.gate_violations(entry))



class TestOgImage20261231(unittest.TestCase):
    """OG share PNG auto-generation (Timo 2026-12-31): the crawl
    renders assets/photos/car-radar-og.png from the logo so og:image
    can switch from SVG (ignored by WhatsApp/Facebook) to PNG."""

    def logo_svg(self, tmp, colour=(90, 40, 180)):
        import base64
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (512, 512), colour).save(buf, "PNG")
        svg = Path(tmp) / "logo.svg"
        svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<image xlink:href="data:image/png;base64,'
            + base64.b64encode(buf.getvalue()).decode() + '"/></svg>',
            encoding="utf-8")
        return svg

    def test_generates_1200x630_and_is_idempotent(self):
        import tempfile
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"
            logo = self.logo_svg(tmp)
            self.assertTrue(crawler.ensure_og_image(photos, logo))
            target = photos / crawler.OG_IMAGE_NAME
            with Image.open(target) as img:
                self.assertEqual(img.size, (1200, 630))
            before = target.read_bytes()
            self.assertFalse(crawler.ensure_og_image(photos, logo))
            self.assertEqual(target.read_bytes(), before)

    def test_regenerates_when_logo_changes_or_file_corrupt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"
            self.assertTrue(crawler.ensure_og_image(
                photos, self.logo_svg(tmp)))
            self.assertTrue(crawler.ensure_og_image(
                photos, self.logo_svg(tmp, colour=(20, 120, 60))))
            (photos / crawler.OG_IMAGE_NAME).write_bytes(b"not a png")
            self.assertTrue(crawler.ensure_og_image(
                photos, self.logo_svg(tmp, colour=(20, 120, 60))))

    def test_missing_logo_or_artwork_never_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            photos = Path(tmp) / "photos"
            self.assertFalse(crawler.ensure_og_image(
                photos, Path(tmp) / "nope.svg"))
            plain = Path(tmp) / "plain.svg"
            plain.write_text("<svg></svg>", encoding="utf-8")
            self.assertFalse(crawler.ensure_og_image(photos, plain))
            self.assertFalse((photos / crawler.OG_IMAGE_NAME).exists())
