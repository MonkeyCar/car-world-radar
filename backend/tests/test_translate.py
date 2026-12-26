import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import translate  # noqa: E402

ENTRY = {"brand": "BYD", "model": "Ti 7", "isDemo": False,
         "releaseDate": {"label": "Early 2027", "originalText": "내년 초 출시"},
         "releaseKind": "market_premiere",
         "market": {"code": "KR", "label": "South Korea"},
         "source": {"name": "CarGuy Korea", "url": "https://example.kr/1"},
         "details": None}
KOREAN = "내년 초 국내 출시할 BYD 준대형 SUV Ti7. BYD코리아가 2027년 초 출시할 예정이다."


class TestDetectLanguage(unittest.TestCase):
    def test_hint_wins(self):
        self.assertEqual(translate.detect_language(KOREAN, "ko"), "ko")
        self.assertEqual(translate.detect_language("Hello", "es"), "es")
        self.assertEqual(translate.detect_language("Hello", "en-US"), "en")

    def test_scripts(self):
        self.assertEqual(translate.detect_language(KOREAN), "ko")
        self.assertEqual(translate.detect_language("東京オートサロン2027で日本初公開"), "ja")
        self.assertEqual(translate.detect_language("全球首发新车上市发布"), "zh")
        self.assertEqual(translate.detect_language("Премьера нового автомобиля"), "ru")
        self.assertEqual(translate.detect_language("World premiere in 2027"), "en")


class TestCleanText(unittest.TestCase):
    def test_boilerplate_stripped(self):
        text = ("Zeekr unveils 2027 plan. Read the full article on CnEVPost .")
        self.assertEqual(translate.clean_text(text), "Zeekr unveils 2027 plan.")
        text = "Voyah spied […] The post Voyah appeared first on Paultan.org ."
        self.assertEqual(translate.clean_text(text), "Voyah spied")

    def test_truncates_long_text(self):
        text = "Sentence one is here. " * 60
        cleaned = translate.clean_text(text, 200)
        self.assertLessEqual(len(cleaned), 201)
        self.assertTrue(cleaned.endswith("."))


class TestTemplate(unittest.TestCase):
    def test_en_and_de_from_fields(self):
        en = translate.template_description(ENTRY, "en")
        de = translate.template_description(ENTRY, "de")
        self.assertIn("BYD Ti 7", en)
        self.assertIn("market premiere in South Korea", en)
        self.assertIn("Early 2027", en)
        self.assertIn("Marktpremiere in South Korea", de)
        self.assertNotIn("국내", en + de)  # never foreign text as description


class TestBuildDescription(unittest.TestCase):
    def test_foreign_source_translated_both(self):
        fake = lambda text, src, dst: f"[{src}->{dst}] translated"
        desc = translate.build_description(ENTRY, KOREAN, "ko", fake)
        self.assertEqual(desc["sourceLang"], "ko")
        self.assertIn("ko->en", desc["en"])
        self.assertIn("ko->de", desc["de"])
        self.assertEqual(desc["original"], KOREAN)
        self.assertEqual(desc["method"], "mymemory")

    def test_translation_failure_falls_back_to_template(self):
        desc = translate.build_description(ENTRY, KOREAN, "ko",
                                           lambda *a: None)
        self.assertEqual(desc["method"], "template")
        self.assertIn("BYD Ti 7", desc["en"])
        self.assertIn("Marktpremiere", desc["de"])
        self.assertNotIn("국내", desc["en"] + desc["de"])

    def test_english_source_only_de_translated(self):
        calls = []
        def fake(text, src, dst):
            calls.append((src, dst))
            return "Deutsche Übersetzung."
        desc = translate.build_description(
            ENTRY, "BYD will launch the Ti 7 in early 2027.", "en", fake)
        self.assertEqual(calls, [("en", "de")])
        self.assertTrue(desc["en"].startswith("BYD will launch"))
        self.assertEqual(desc["de"], "Deutsche Übersetzung.")


class TestProviderParsing(unittest.TestCase):
    def _opener(self, payload):
        def opener(req, timeout=0):
            return io.BytesIO(json.dumps(payload).encode())
        return opener

    def test_mymemory_warning_rejected(self):
        opener = self._opener({"responseStatus": "429", "responseData": {
            "translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE "
                              "FREE TRANSLATIONS FOR TODAY"}})
        self.assertIsNone(translate.translate_text("안녕", "ko", "en", opener))

    def test_mymemory_success(self):
        opener = self._opener({"responseStatus": "200", "responseData": {
            "translatedText": "Hello world."}})
        self.assertEqual(
            translate.translate_text("안녕 세상", "ko", "en", opener),
            "Hello world.")


class TestEnrich(unittest.TestCase):
    def test_cached_description_not_retranslated(self):
        entry = dict(ENTRY, description={
            "en": "Cached.", "de": "Gespeichert.", "original": KOREAN,
            "sourceLang": "ko", "method": "manual"})
        calls = translate.enrich_descriptions(
            [entry], [], translate_fn=lambda *a: "SHOULD NOT BE USED",
            delay=0)
        self.assertEqual(calls, 0)
        self.assertEqual(entry["description"]["en"], "Cached.")

    def test_missing_description_filled_via_source_language(self):
        entry = {k: v for k, v in ENTRY.items()}
        sources = [{"brand": "CarGuy Korea", "language": "ko"}]
        translate.enrich_descriptions(
            [entry], sources,
            translate_fn=lambda text, src, dst: f"[{src}->{dst}]",
            delay=0)
        self.assertEqual(entry["description"]["sourceLang"], "ko")
        self.assertIn("ko->de", entry["description"]["de"])

    def test_template_attempts_capped(self):
        entry = dict(ENTRY, description={
            "en": "x", "de": "y", "original": KOREAN, "sourceLang": "ko",
            "method": "template", "attempts": translate.MAX_ATTEMPTS})
        calls = translate.enrich_descriptions(
            [entry], [], translate_fn=lambda *a: "new", delay=0)
        self.assertEqual(calls, 0)

    def test_demo_gets_template_both_languages(self):
        entry = {"brand": "BYD", "model": "Seal 08 (Demo)", "isDemo": True,
                 "releaseDate": {"label": "September 2027",
                                 "originalText": "September 2027"},
                 "releaseKind": None, "market": None,
                 "source": {"name": "Demo entry", "url": None},
                 "details": {"vehicleType": "Sedan",
                             "drivetrain": "Electric (BEV)"}}
        translate.enrich_descriptions([entry], [], delay=0)
        self.assertIn("Sedan", entry["description"]["en"])
        self.assertIn("Limousine", entry["description"]["de"])


if __name__ == "__main__":
    unittest.main()
