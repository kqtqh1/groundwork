import csv
from pathlib import Path
from unittest import TestCase

from groundwork.reading_time import WORDS_PER_MINUTE, reading_label, reading_minutes

TABLE = Path(__file__).resolve().parents[1] / "evaluation_data" / "reading_time.csv"


class ReadingMinutesTests(TestCase):
    def test_empty_text_takes_no_time(self):
        self.assertEqual(reading_minutes(""), 0)
        self.assertEqual(reading_minutes("   \n"), 0)

    def test_rounds_up(self):
        self.assertEqual(reading_minutes("word"), 1)
        self.assertEqual(reading_minutes("word " * WORDS_PER_MINUTE), 1)
        self.assertEqual(reading_minutes("word " * (WORDS_PER_MINUTE + 1)), 2)

    def test_matches_the_generated_table(self):
        with TABLE.open(newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 460)
        for row in rows:
            self.assertEqual(reading_minutes("word " * int(row["words"])), int(row["minutes"]), row)


class ReadingLabelTests(TestCase):
    def test_label(self):
        self.assertEqual(reading_label(""), "")
        self.assertEqual(reading_label("word"), "1 min read")
        self.assertEqual(reading_label("word " * (WORDS_PER_MINUTE * 2 + 1)), "3 min read")
