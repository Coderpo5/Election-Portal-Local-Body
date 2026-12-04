"""Tidy the names in the results files, which mix capitals and lower case."""
import re

KEEP_UPPER = {'II', 'III', 'IV', 'VI', 'VII', 'VIII', 'IX', 'XI'}
SMALL_TITLES = {'Dr', 'Md', 'Mr', 'Sk', 'Sri', 'Smt', 'Adv'}


def tidy_name(name):
    """'M.K. STALIN' -> 'M.K. Stalin', 'S.vijayakumar' -> 'S.Vijayakumar'."""
    return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]{1,2}\b)?", _tidy_word, ' '.join(name.split()))


def tidy_seat_name(name):
    """Also drop the '(SC)' or '(ST)' ending, which is stored separately."""
    return tidy_name(re.sub(r'(\s*\((SC|ST)\))+\s*$', '', name, flags=re.IGNORECASE))


def _tidy_word(match):
    word = match[0]
    if word.upper() in KEEP_UPPER and word.isupper():
        return word
    if word.isupper() and word.capitalize() not in SMALL_TITLES and _looks_like_initials(word):
        return word
    return word.capitalize() if word.isupper() or word.islower() else word


def _looks_like_initials(word):
    return len(word) <= 3 and not set(word) & set('AEIOUY')
