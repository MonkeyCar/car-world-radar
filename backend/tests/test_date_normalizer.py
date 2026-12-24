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


class TestUnresolvable(unittest.TestCase):
    def test_none_cases(self):
        for text in ("", "soon", "coming soon", "the new model year 2027 edition",
                      "at the motor show", "Q5 is a model name, not a quarter"):
            self.assertIsNone(normalize_date(text), text)


if __name__ == "__main__":
    unittest.main()
