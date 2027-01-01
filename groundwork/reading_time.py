"""Estimate how long a text takes to read."""
from math import ceil

WORDS_PER_MINUTE = 200


def reading_minutes(text):
    """Whole minutes needed to read `text`, rounded up. Empty text takes 0."""
    return ceil(len(text.split()) / WORDS_PER_MINUTE)


def reading_label(text):
    """Reading time as shown to the user, such as "3 min read". Empty text has no label."""
    minutes = reading_minutes(text)
    return f"{minutes} min read" if minutes else ""
