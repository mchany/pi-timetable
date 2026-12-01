LEADS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
VOWELS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
TAILS = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"
VOWEL_PAIRS = dict(zip(
    ("ㅗㅏ", "ㅗㅐ", "ㅗㅣ", "ㅜㅓ", "ㅜㅔ", "ㅜㅣ", "ㅡㅣ"), "ㅘㅙㅚㅝㅞㅟㅢ"
))
TAIL_PAIRS = dict(zip(
    ("ㄱㅅ", "ㄴㅈ", "ㄴㅎ", "ㄹㄱ", "ㄹㅁ", "ㄹㅂ", "ㄹㅅ", "ㄹㅌ", "ㄹㅍ", "ㄹㅎ", "ㅂㅅ"),
    "ㄳㄵㄶㄺㄻㄼㄽㄾㄿㅀㅄ",
))
SPLIT_TAILS = {joined: pair for pair, joined in TAIL_PAIRS.items()}
KEY_ROWS = ("ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔ", "ㅁㄴㅇㄹㅎㅗㅓㅏㅣ", "ㅋㅌㅊㅍㅠㅜㅡ")
SHIFTED = dict(zip("ㅂㅈㄷㄱㅅㅐㅔ", "ㅃㅉㄸㄲㅆㅒㅖ"))
LATIN_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")


def compose(keys):
    parts = []
    lead = vowel = tail = ""

    def emit():
        if lead and vowel:
            index = (LEADS.index(lead) * 21 + VOWELS.index(vowel)) * 28
            parts.append(chr(0xAC00 + index + TAILS.index(tail or " ")))
        else:
            parts.append(lead or vowel)

    for key in keys:
        if key in VOWELS:
            combined = VOWEL_PAIRS.get(vowel + key)
            if tail:
                previous, new_lead = SPLIT_TAILS.get(tail, " " + tail)
                tail = previous.strip()
                emit()
                lead, vowel, tail = new_lead, key, ""
            elif not vowel or combined:
                vowel = combined or key
            else:
                emit()
                lead, vowel, tail = "", key, ""
        elif key in LEADS:
            combined = TAIL_PAIRS.get(tail + key)
            if lead and vowel and ((not tail and key in TAILS) or combined):
                tail = combined or key
            else:
                emit()
                lead, vowel, tail = key, "", ""
        else:
            emit()
            parts.append(key)
            lead = vowel = tail = ""
    emit()
    return "".join(parts)
