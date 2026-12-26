import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from date_normalizer import normalize_date  # noqa: E402


class TestExactDates(unittest.TestCase):
    def test_iso(self):
        r = normalize_date("2027-09-15")
        self.assertEqual((r["start"], r["end"], r["precision"]), ("2027-09-15", "2027-09-15", "day"))

    def test_english(self):
        self.assertEqual(normalize_date("15 September 2027")["start"], "2027-09-15")
        self.assertEqual(normalize_date("September 15, 2027")["start"], "2027-09-15")
        self.assertEqual(normalize_date("launches on April 10, 2027 in Europe")["start"], "2027-04-10")

    def test_german(self):
        self.assertEqual(normalize_date("15. September 2027")["start"], "2027-09-15")
        self.assertEqual(normalize_date("Marktstart am 03.03.2028")["start"], "2028-03-03")


class TestVagueDates(unittest.TestCase):
    def check(self, text, start, end, precision):
        r = normalize_date(text)
        self.assertIsNotNone(r, text)
        self.assertEqual((r["start"], r["end"], r["precision"]), (start, end, precision), text)

    def test_month_en_de(self):
        self.check("September 2027", "2027-09-01", "2027-09-30", "month")
        self.check("Februar 2028", "2028-02-01", "2028-02-29", "month")  # leap year

    def test_seasons(self):
        self.check("Sommer 2026", "2026-06-01", "2026-08-31", "season")
        self.check("Summer 2027", "2027-06-01", "2027-08-31", "season")
        self.check("im Frühjahr 2027", "2027-03-01", "2027-05-31", "season")
        self.check("Herbst 2027", "2027-09-01", "2027-11-30", "season")
        self.check("Winter 2027", "2027-12-01", "2028-02-29", "season")  # wraps year

    def test_quarters(self):
        self.check("Q3 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("third quarter of 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("drittes Quartal 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("1. Quartal 2028", "2028-01-01", "2028-03-31", "quarter")

    def test_halves(self):
        self.check("H2 2027", "2027-07-01", "2027-12-31", "half")
        self.check("second half of 2027", "2027-07-01", "2027-12-31", "half")
        self.check("zweite Jahreshälfte 2027", "2027-07-01", "2027-12-31", "half")

    def test_parts_of_year(self):
        self.check("early 2028", "2028-01-01", "2028-03-31", "part_of_year")
        self.check("Anfang 2028", "2028-01-01", "2028-03-31", "part_of_year")
        self.check("Mitte 2027", "2027-05-01", "2027-08-31", "part_of_year")
        self.check("Ende 2027", "2027-10-01", "2027-12-31", "part_of_year")
        self.check("late 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_year_only(self):
        self.check("2028", "2028-01-01", "2028-12-31", "year")

    def test_label_and_original_preserved(self):
        r = normalize_date("Sommer 2026")
        self.assertEqual(r["label"], "Summer 2026")
        self.assertEqual(r["originalText"], "Sommer 2026")


class TestEuropeanLanguages(unittest.TestCase):
    """ES/FR/IT/PT/NL/PL/TR: month + season/quarter/early-late/half each."""

    def check(self, text, start, end, precision):
        r = normalize_date(text)
        self.assertIsNotNone(r, text)
        self.assertEqual((r["start"], r["end"], r["precision"]), (start, end, precision), text)

    def test_spanish(self):
        self.check("septiembre de 2027", "2027-09-01", "2027-09-30", "month")
        self.check("15 de septiembre de 2027", "2027-09-15", "2027-09-15", "day")
        self.check("verano de 2027", "2027-06-01", "2027-08-31", "season")
        self.check("tercer trimestre de 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("segundo semestre de 2027", "2027-07-01", "2027-12-31", "half")
        self.check("principios de 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("finales de 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_french(self):
        self.check("septembre 2027", "2027-09-01", "2027-09-30", "month")
        self.check("15 septembre 2027", "2027-09-15", "2027-09-15", "day")
        self.check("été 2027", "2027-06-01", "2027-08-31", "season")
        self.check("troisième trimestre 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("T3 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("second semestre 2027", "2027-07-01", "2027-12-31", "half")
        self.check("début 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("fin 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_italian(self):
        self.check("settembre 2027", "2027-09-01", "2027-09-30", "month")
        self.check("estate 2027", "2027-06-01", "2027-08-31", "season")
        self.check("terzo trimestre del 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("secondo semestre 2027", "2027-07-01", "2027-12-31", "half")
        self.check("inizio 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("fine 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_portuguese(self):
        self.check("setembro de 2027", "2027-09-01", "2027-09-30", "month")
        self.check("verão de 2027", "2027-06-01", "2027-08-31", "season")
        self.check("terceiro trimestre de 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("segundo semestre de 2027", "2027-07-01", "2027-12-31", "half")
        self.check("início de 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("fim de 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_dutch(self):
        self.check("maart 2027", "2027-03-01", "2027-03-31", "month")
        self.check("zomer 2027", "2027-06-01", "2027-08-31", "season")
        self.check("derde kwartaal 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("tweede helft van 2027", "2027-07-01", "2027-12-31", "half")
        self.check("begin 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("eind 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_polish(self):
        self.check("wrzesień 2027", "2027-09-01", "2027-09-30", "month")
        self.check("15 września 2027", "2027-09-15", "2027-09-15", "day")
        self.check("we wrześniu 2027", "2027-09-01", "2027-09-30", "month")
        self.check("latem 2027", "2027-06-01", "2027-08-31", "season")
        self.check("trzeci kwartał 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("III kwartał 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("druga połowa 2027", "2027-07-01", "2027-12-31", "half")
        self.check("na początku 2027", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("na końcu 2027", "2027-10-01", "2027-12-31", "part_of_year")

    def test_turkish(self):
        self.check("Eylül 2027", "2027-09-01", "2027-09-30", "month")
        self.check("2027 Eylül ayında", "2027-09-01", "2027-09-30", "month")
        self.check("2027 yazında", "2027-06-01", "2027-08-31", "season")
        self.check("üçüncü çeyrek 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("2027'nin üçüncü çeyreğinde", "2027-07-01", "2027-09-30", "quarter")
        self.check("2027'nin ikinci yarısında", "2027-07-01", "2027-12-31", "half")
        self.check("2027 başında", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("2027 sonunda", "2027-10-01", "2027-12-31", "part_of_year")


class TestAsianDates(unittest.TestCase):
    def check(self, text, start, end, precision):
        r = normalize_date(text)
        self.assertIsNotNone(r, text)
        self.assertEqual((r["start"], r["end"], r["precision"]), (start, end, precision), text)

    def test_chinese_japanese_numeric(self):
        self.check("2027年9月", "2027-09-01", "2027-09-30", "month")
        self.check("2027年9月15日", "2027-09-15", "2027-09-15", "day")
        self.check("2027年九月十五日", "2027-09-15", "2027-09-15", "day")
        self.check("2027年秋", "2027-09-01", "2027-11-30", "season")
        self.check("2027年秋季", "2027-09-01", "2027-11-30", "season")
        self.check("2027年第三季度", "2027-07-01", "2027-09-30", "quarter")
        self.check("2027年下半年", "2027-07-01", "2027-12-31", "half")
        self.check("2027年初", "2027-01-01", "2027-03-31", "part_of_year")
        self.check("2027年底", "2027-10-01", "2027-12-31", "part_of_year")

    def test_korean_numeric(self):
        self.check("2027년 9월", "2027-09-01", "2027-09-30", "month")
        self.check("2027년 9월 15일", "2027-09-15", "2027-09-15", "day")
        self.check("2027년 가을", "2027-09-01", "2027-11-30", "season")
        self.check("2027년 3분기", "2027-07-01", "2027-09-30", "quarter")
        self.check("2027년 하반기", "2027-07-01", "2027-12-31", "half")
        self.check("2027년 말", "2027-10-01", "2027-12-31", "part_of_year")

    def test_vietnamese_indonesian_thai(self):
        self.check("tháng 9 năm 2027", "2027-09-01", "2027-09-30", "month")
        self.check("ngày 15 tháng 9 năm 2027", "2027-09-15", "2027-09-15", "day")
        self.check("quý 3 năm 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("mùa thu năm 2027", "2027-09-01", "2027-11-30", "season")
        self.check("maret 2027", "2027-03-01", "2027-03-31", "month")
        self.check("kuartal ketiga 2027", "2027-07-01", "2027-09-30", "quarter")
        self.check("semester kedua 2027", "2027-07-01", "2027-12-31", "half")
        self.check("musim gugur 2027", "2027-09-01", "2027-11-30", "season")
        self.check("akhir 2027", "2027-10-01", "2027-12-31", "part_of_year")
        # Thai Buddhist year 2570 = 2027 CE.
        self.check("กันยายน 2570", "2027-09-01", "2027-09-30", "month")
        self.check("15 กันยายน 2570", "2027-09-15", "2027-09-15", "day")


class TestUnresolvable(unittest.TestCase):
    def test_none_cases(self):
        for text in ("", "soon", "coming soon", "the new model year 2027 edition",
                      "at the motor show", "Q5 is a model name, not a quarter"):
            self.assertIsNone(normalize_date(text), text)

class TestRelativeAndBareYear(unittest.TestCase):
    """Funnel diagnosis 2026-12-26: real announcements dropped because
    the snippet said "January 8" / "2027 launch" / "next year" instead
    of a fully specified date."""
    REF = __import__("datetime").date(2026, 12, 26)

    def check(self, text, start, end, precision):
        result = normalize_date(text, self.REF)
        self.assertIsNotNone(result, text)
        self.assertEqual((result["start"], result["end"],
                          result["precision"]), (start, end, precision), text)

    def test_month_day_without_year_infers_next(self):
        self.check("launch set for January 8", "2027-01-08", "2027-01-08", "day")
        self.check("estreia mundial em 6 de janeiro",
                   "2027-01-06", "2027-01-06", "day")
        self.check("to launch on December 29", "2026-12-29", "2026-12-29", "day")

    def test_beginning_end_of_year_and_month(self):
        self.check("will arrive in the beginning of 2027",
                   "2027-01-01", "2027-03-31", "part_of_year")
        self.check("end of December", "2026-12-21", "2026-12-31",
                   "part_of_year")

    def test_next_year_multilingual(self):
        for text in ("to go 100% hybrid next year", "明年上市", "내년 출시",
                     "kommt nächstes Jahr", "llega el próximo año"):
            self.check(text, "2027-01-01", "2027-12-31", "year")

    def test_bare_year_in_launch_context(self):
        for text in ("ahead of 2027 launch", "2027年上市", "2027년 출시",
                     "launches in 2027", "Geely E5 ahead of 2027 debut"):
            self.check(text, "2027-01-01", "2027-12-31", "year")
        # Model year is not a release date.
        self.assertIsNone(normalize_date("2027 model year", self.REF))


if __name__ == "__main__":
    unittest.main()
