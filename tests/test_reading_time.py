from unittest import TestCase

from groundwork.reading_time import WORDS_PER_MINUTE, reading_minutes


class ReadingMinutesTests(TestCase):
    def test_empty_text_takes_no_time(self):
        self.assertEqual(reading_minutes(""), 0)
        self.assertEqual(reading_minutes("   \n"), 0)

    def test_rounds_up(self):
        self.assertEqual(reading_minutes("word"), 1)
        self.assertEqual(reading_minutes("word " * WORDS_PER_MINUTE), 1)
        self.assertEqual(reading_minutes("word " * (WORDS_PER_MINUTE + 1)), 2)
