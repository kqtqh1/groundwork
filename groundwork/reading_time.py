"""Estimate how long a text takes to read."""
from math import ceil

WORDS_PER_MINUTE = 200


def reading_minutes(text):
    """Whole minutes needed to read `text`, rounded up. Empty text takes 0."""
    return ceil(len(text.split()) / WORDS_PER_MINUTE)
