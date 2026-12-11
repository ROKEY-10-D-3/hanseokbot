"""Hangul syllable decomposition and standard stroke counts.

Counts follow the Tegaki composed-Hangul templates (tegaki-generator 1.1.0,
packages/generator/src/stroke-order/hangul.ts), ㅇ/ㅎ ring 1, except ㅈ 3 strokes
and ㅊ 4 (team convention): in 조선궁서체 the ㅈ 삐침 starts mid-bar, so a 2-stroke
ㅈ always needs a retrace (R5) or a right-to-left start (R2b).
"""
INITIALS = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
VOWELS = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
FINALS = ['', *'ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ']
VERT = set('ㅏㅐㅑㅒㅓㅔㅕㅖㅣ')   # vowels beside the initial
HORI = set('ㅗㅛㅜㅠㅡ')           # vowels under the initial

CONSONANT_STROKES = dict(zip('ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ', (1, 1, 2, 3, 3, 4, 2, 1, 3, 4, 2, 3, 4, 3)))
PAIRS = {'ㄲ': 'ㄱㄱ', 'ㄸ': 'ㄷㄷ', 'ㅃ': 'ㅂㅂ', 'ㅆ': 'ㅅㅅ', 'ㅉ': 'ㅈㅈ', 'ㄳ': 'ㄱㅅ', 'ㄵ': 'ㄴㅈ', 'ㄶ': 'ㄴㅎ',
         'ㄺ': 'ㄹㄱ', 'ㄻ': 'ㄹㅁ', 'ㄼ': 'ㄹㅂ', 'ㄽ': 'ㄹㅅ', 'ㄾ': 'ㄹㅌ', 'ㄿ': 'ㄹㅍ', 'ㅀ': 'ㄹㅎ', 'ㅄ': 'ㅂㅅ'}
VOWEL_STROKES = dict(zip('ㅏㅐㅑㅒㅓㅔㅕㅖㅣㅗㅛㅜㅠㅡ', (2, 3, 3, 4, 2, 3, 3, 4, 1, 2, 3, 2, 3, 1)))
COMPOUND = {'ㅘ': 'ㅗㅏ', 'ㅙ': 'ㅗㅐ', 'ㅚ': 'ㅗㅣ', 'ㅝ': 'ㅜㅓ', 'ㅞ': 'ㅜㅔ', 'ㅟ': 'ㅜㅣ', 'ㅢ': 'ㅡㅣ'}


def decompose(c):
    """(initial, vowel, final) of a precomposed syllable; final is '' when absent."""
    s = ord(c) - 0xAC00
    if not 0 <= s < 11172:
        raise ValueError(f'not a Hangul syllable: {c!r}')
    return INITIALS[s // 588], VOWELS[(s % 588) // 28], FINALS[s % 28]


def consonant_strokes(j):
    return sum(CONSONANT_STROKES[x] for x in PAIRS.get(j, j)) if j else 0


def vowel_strokes(v):
    return sum(VOWEL_STROKES[x] for x in COMPOUND.get(v, v))


def standard_strokes(c):
    i, v, f = decompose(c)
    return consonant_strokes(i) + vowel_strokes(v) + consonant_strokes(f)
