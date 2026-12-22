"""BugOS Speciale tekens: de logica (zonder Qt), los te testen.

  - GROEPEN: de tekens per groep (accenten, valuta, pijlen, wiskunde, emoji...), uit de Unicode-tabel van Python.
  - naam(teken): een Nederlandse naam voor de bekende tekens (€ = 'Euroteken'), anders de Unicode-naam.
  - zoek(term): zoeken in het Nederlands of Engels ('euro', 'pijl omhoog', 'hartje', 'e met accent'), op code
    ('U+20AC', '20ac') of op het teken zelf.
  - Recent: wat je het laatst kopieerde, bewaard in ~/.config/bugos/tekens.json.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

VS16 = "\ufe0f"   # 'toon als emoji' (een ❤ zonder dit is een zwart hartje als letter)
ZWJ = "\u200d"   # plakt emoji aan elkaar (🏳️‍🌈)
MAX_RECENT = 40
MAX_TREFFERS = 600


def _cfg() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bugos" / "tekens.json"


# ================================================================ groepen ===

@dataclass
class Groep:
    sleutel: str
    icoon: str
    nl: str
    en: str
    emoji: bool = False
    bronnen: tuple = ()          # (begin, eind) of een str met losse tekens
    _tekens: list[str] | None = field(default=None, repr=False)

    @property
    def tekens(self) -> list[str]:
        if self._tekens is None:
            self._tekens = _maak(self.bronnen, self.emoji)
        return self._tekens


def _bruikbaar(c: str, emoji: bool) -> bool:
    if not unicodedata.name(c, ""):
        return False
    soort = unicodedata.category(c)
    if soort[0] in "MCZ":   # combinerende tekens, besturing, spaties: niets te zien
        return False
    if emoji and 0x1F3FB <= ord(c) <= 0x1F3FF:   # huidskleuren (alleen een vlakje)
        return False
    return True


def _maak(bronnen: tuple, emoji: bool) -> list[str]:
    uit: list[str] = []
    gezien: set[str] = set()
    for b in bronnen:
        if isinstance(b, str):
            reeks = b.split(" ") if " " in b else list(b)
        else:
            reeks = [chr(i) for i in range(b[0], b[1] + 1)]
        for c in reeks:
            if not c or c in gezien:
                continue
            kaal = c.replace(VS16, "")
            if len(kaal) == 1 and not _bruikbaar(kaal, emoji):
                continue
            # Een emoji onder U+1F000 (☀ ❤ ✈) is van zichzelf een zwart letterteken: met VS16 erachter is het een
            # gekleurde emoji, zoals in de emojikiezer van Windows.
            if emoji and len(c) == 1 and ord(c) < 0x1F000:
                c += VS16
            gezien.add(c)
            uit.append(c)
    return uit


VEELGEBRUIKT = ("€ £ $ ¢ ¥ © ® ™ ° ± × ÷ … – — • · ‘ ’ “ ” „ « » ‹ › ¡ ¿ § ¶ † ‰ µ ½ ¼ ¾ ¹ ² ³ ⁴ √ ∞ ≈ ≠ ≤ ≥ "
                "π Ω Δ ∑ ← → ↑ ↓ ↔ ⇒ ✓ ✔ ✗ ✘ ★ ☆ ♥ ♡ ♪ ♫ ☀ ☁ ☂ ☎ ✉ ✂ ✏ ⌘ ⌥ ⏎ ⌫ ℃ № ¬ ¦ ß ẞ ĳ Ĳ é ë è ê ç ñ")
VLAGGEN = ("NL", "BE", "SR", "CW", "AW", "DE", "FR", "GB", "IE", "ES", "PT", "IT", "CH", "AT", "PL", "TR", "MA",
           "DZ", "TN", "EG", "SY", "IQ", "IR", "AF", "UA", "RU", "GR", "SE", "NO", "DK", "FI", "US", "CA", "MX",
           "BR", "AR", "CN", "JP", "KR", "IN", "ID", "PK", "AU", "NZ", "ZA", "NG", "GH", "EU", "UN")
LANDEN = {"NL": "Nederland", "BE": "België", "SR": "Suriname", "CW": "Curaçao", "AW": "Aruba", "DE": "Duitsland",
          "FR": "Frankrijk", "GB": "Verenigd Koninkrijk", "IE": "Ierland", "ES": "Spanje", "PT": "Portugal",
          "IT": "Italië", "CH": "Zwitserland", "AT": "Oostenrijk", "PL": "Polen", "TR": "Turkije", "MA": "Marokko",
          "DZ": "Algerije", "TN": "Tunesië", "EG": "Egypte", "SY": "Syrië", "IQ": "Irak", "IR": "Iran",
          "AF": "Afghanistan", "UA": "Oekraïne", "RU": "Rusland", "GR": "Griekenland", "SE": "Zweden",
          "NO": "Noorwegen", "DK": "Denemarken", "FI": "Finland", "US": "Verenigde Staten", "CA": "Canada",
          "MX": "Mexico", "BR": "Brazilië", "AR": "Argentinië", "CN": "China", "JP": "Japan", "KR": "Zuid-Korea",
          "IN": "India", "ID": "Indonesië", "PK": "Pakistan", "AU": "Australië", "NZ": "Nieuw-Zeeland",
          "ZA": "Zuid-Afrika", "NG": "Nigeria", "GH": "Ghana", "EU": "Europese Unie", "UN": "Verenigde Naties"}
COUNTRIES = {"NL": "Netherlands", "BE": "Belgium", "SR": "Suriname", "CW": "Curaçao", "AW": "Aruba", "DE": "Germany",
             "FR": "France", "GB": "United Kingdom", "IE": "Ireland", "ES": "Spain", "PT": "Portugal", "IT": "Italy",
             "CH": "Switzerland", "AT": "Austria", "PL": "Poland", "TR": "Türkiye", "MA": "Morocco", "DZ": "Algeria",
             "TN": "Tunisia", "EG": "Egypt", "SY": "Syria", "IQ": "Iraq", "IR": "Iran", "AF": "Afghanistan",
             "UA": "Ukraine", "RU": "Russia", "GR": "Greece", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
             "FI": "Finland", "US": "United States", "CA": "Canada", "MX": "Mexico", "BR": "Brazil", "AR": "Argentina",
             "CN": "China", "JP": "Japan", "KR": "South Korea", "IN": "India", "ID": "Indonesia", "PK": "Pakistan",
             "AU": "Australia", "NZ": "New Zealand", "ZA": "South Africa", "NG": "Nigeria", "GH": "Ghana",
             "EU": "European Union", "UN": "United Nations"}
ALSO_CALLED = {"NL": "holland", "GB": "uk great britain", "US": "usa america", "TR": "turkey"}      # (only to find them)


def vlag(land: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in land.upper())


def country(teken: str) -> str:
    """'🇧🇪' -> 'BE'; for a character that is no flag of a country ''."""
    if len(teken) == 2 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in teken):
        return "".join(chr(ord(c) - 0x1F1E6 + ord("A")) for c in teken)
    return ""


GROEPEN: list[Groep] = [
    Groep("veel", "ster", "Veelgebruikt", "Popular", bronnen=(VEELGEBRUIKT,)),
    Groep("accenten", "letter", "Letters met accenten", "Accented letters",
          bronnen=((0xC0, 0xFF), (0x100, 0x17F), (0x180, 0x24F), (0x1E00, 0x1EFF))),
    Groep("leestekens", "aanhaling", "Leestekens", "Punctuation",
          bronnen=("¡ ¿ « » § ¶ · ¦ ¨ ´ ¸ ¯ ˆ ˜", (0x2010, 0x2027), (0x2030, 0x205E), (0x2E00, 0x2E2E))),
    Groep("valuta", "euro", "Geld", "Currency", bronnen=("$ ¢ £ ¤ ¥ ƒ ฿ ₿", (0x20A0, 0x20C0))),
    Groep("wiskunde", "som", "Wiskunde", "Maths",
          bronnen=("± × ÷ ¬ ° µ ‰ ‱ ′ ″ ‴", (0x2200, 0x22FF), (0x27C0, 0x27EF), (0x2A00, 0x2AFF))),
    Groep("getallen", "getal", "Getallen en breuken", "Numbers and fractions",
          bronnen=("¹ ² ³ ¼ ½ ¾", (0x2070, 0x209C), (0x2150, 0x218B), (0x2460, 0x24FF), (0x2776, 0x2793))),
    Groep("pijlen", "pijlen", "Pijlen", "Arrows",
          bronnen=((0x2190, 0x21FF), (0x27F0, 0x27FF), (0x2900, 0x297F), (0x2B00, 0x2B2F))),
    Groep("grieks", "omega", "Grieks en meer", "Greek and more",
          bronnen=((0x391, 0x3A9), (0x3B1, 0x3C9), (0x3D0, 0x3FF), (0x2100, 0x214F))),
    Groep("vormen", "vormen", "Vormen en symbolen", "Shapes and symbols",
          bronnen=((0x25A0, 0x25FF), (0x2600, 0x26FF), (0x2700, 0x27BF), (0x2300, 0x23FF), (0x2B50, 0x2B59))),
    Groep("kader", "kader", "Lijntjes en blokjes", "Lines and blocks", bronnen=((0x2500, 0x259F),)),
    # Emoji (gekleurd: dat is wat je kopieert, net als de kleuren van een foto).
    Groep("smileys", "smiley", "Smileys", "Smileys", True,
          ((0x1F600, 0x1F644), (0x1F910, 0x1F917), (0x1F920, 0x1F92F), (0x1F970, 0x1F97A), (0x1FAE0, 0x1FAE8),
           "☺ ☹ 💩 👻 💀 👽 🤖 😺 😸 😹 😻 😼 😽 🙀 😿 😾")),
    Groep("mensen", "persoon", "Mensen en handen", "People and hands", True,
          ((0x1F440, 0x1F450), (0x1F466, 0x1F487), (0x1F645, 0x1F64F), (0x1F90C, 0x1F90F), (0x1F918, 0x1F91F),
           (0x1F926, 0x1F926), (0x1F930, 0x1F93E), (0x1F9B5, 0x1F9BB), (0x1F9D1, 0x1F9DF), (0x1FAF0, 0x1FAF8),
           "✋ ✌ ☝ ✊ ✍ 💪 🫶 👣")),
    Groep("hartjes", "hart", "Hartjes en tekens", "Hearts and signs", True,
          ("❤ 🧡 💛 💚 💙 💜 🤎 🖤 🤍 🩷 🩵 🩶 ❣ 💔 💕 💞 💓 💗 💖 💘 💝 💟 💯 💢 💥 💫 💦 💨 💬 💭 💤 "
           "✅ ❌ ❎ ❓ ❔ ❗ ❕ ⚠ 🚫 ⛔ 🔞 ♻ ✳ ❇ ⭐ 🌟 ✨ ⚡ 🔥 🎵 🎶 ➕ ➖ ➗ ✖ 🆗 🆕 🆓 🆒 🆘 ℹ 🔴 🟠 🟡 🟢 🔵 🟣 "
           "🟤 ⚫ ⚪ 🟥 🟧 🟨 🟩 🟦 🟪 🟫 ⬛ ⬜ 🔶 🔷 🔸 🔹 🔺 🔻 💠 🔘 🔳 🔲",)),
    Groep("natuur", "dier", "Dieren en natuur", "Animals and nature", True,
          ((0x1F400, 0x1F43F), (0x1F980, 0x1F9AE), (0x1FAB0, 0x1FABD), (0x1F330, 0x1F344), (0x1F337, 0x1F33F),
           (0x1F300, 0x1F320), (0x1FAB7, 0x1FABD), "🕊 🕷 🕸 🦂 ☀ ☁ ⛅ ⛈ 🌤 🌥 🌦 🌧 🌨 🌩 🌪 🌫 🌬 ☂ ☔ ❄ ☃ ⛄ 💧 🌊")),
    Groep("eten", "eten", "Eten en drinken", "Food and drink", True,
          ((0x1F345, 0x1F37F), (0x1F950, 0x1F96F), (0x1F9C0, 0x1F9CB), (0x1FAD0, 0x1FADB), "☕ 🫖 🍽")),
    Groep("activiteiten", "spel", "Feest, sport en spel", "Party, sport and games", True,
          ((0x1F380, 0x1F393), (0x1F3A0, 0x1F3CA), (0x1F3CF, 0x1F3D3), (0x1F93A, 0x1F94F), (0x1FA80, 0x1FA88),
           "⚽ ⚾ ⛳ ⛸ ⛷ 🎖 🎗 🎟 🎞 ♟ 🧩 🧸 🪅 🪩 🪄")),
    Groep("reizen", "kaart", "Reizen en plaatsen", "Travel and places", True,
          ((0x1F680, 0x1F6C5), (0x1F6E9, 0x1F6FC), (0x1F3E0, 0x1F3F0), (0x1F5FA, 0x1F5FF), (0x1F3D4, 0x1F3DF),
           "✈ ⛵ ⛴ ⛽ ⛲ ⛪ ⛺ ⛰ 🌋 🗺 🌍 🌎 🌏 🌐 🧭 🏝 🏖 🏜")),
    Groep("voorwerpen", "doos", "Voorwerpen", "Objects", True,
          ((0x1F4A1, 0x1F4A1), (0x1F4B0, 0x1F4FF), (0x1F500, 0x1F53D), (0x1F550, 0x1F567), (0x1F9F0, 0x1F9FF),
           (0x1FA90, 0x1FAAF), "⌚ ⌛ ⏰ ⏱ ⏲ ☎ ✉ ✏ ✒ ✂ 💡 🔦 🕯 🖊 🖋 🖌 🖍 🖥 🖨 🖱 🗂 🗃 🗑 🗒 🗓 🗝 🛒 🛋 🛏")),
    Groep("vlaggen", "vlag", "Vlaggen", "Flags", True, (" ".join(vlag(v) for v in VLAGGEN), "🏳 🏴 🏁 🚩 🏳️‍🌈")),
]
GROEP = {g.sleutel: g for g in GROEPEN}


# ================================================================== namen ===

NL_NAMEN = {
    "€": "Euroteken", "£": "Pond", "$": "Dollar", "¢": "Cent", "¥": "Yen", "©": "Copyright",
    "®": "Geregistreerd merk", "™": "Handelsmerk", "°": "Graden", "±": "Plus of min", "×": "Keer", "÷": "Gedeeld door",
    "…": "Puntje puntje puntje (beletselteken)", "–": "Kort streepje (en-dash)", "—": "Lang streepje (em-dash)",
    "•": "Opsommingsteken (bolletje)", "·": "Middenpunt", "‘": "Enkel aanhalingsteken openen",
    "’": "Enkel aanhalingsteken sluiten (apostrof)", "“": "Aanhalingsteken openen", "”": "Aanhalingsteken sluiten",
    "„": "Aanhalingsteken laag (Nederlands openen)", "«": "Aanhalingsteken punthaken openen",
    "»": "Aanhalingsteken punthaken sluiten", "¡": "Omgekeerd uitroepteken", "¿": "Omgekeerd vraagteken",
    "§": "Paragraaf (artikel)", "¶": "Alinea-teken", "†": "Kruisje (overleden)", "‰": "Promille", "µ": "Micro",
    "½": "Een half", "¼": "Een kwart", "¾": "Driekwart", "¹": "Tot de macht 1", "²": "Kwadraat (tot de macht 2)",
    "³": "Tot de derde macht", "√": "Wortel", "∞": "Oneindig", "≈": "Ongeveer gelijk aan", "≠": "Niet gelijk aan",
    "≤": "Kleiner dan of gelijk aan", "≥": "Groter dan of gelijk aan", "π": "Pi", "Ω": "Omega (ohm)",
    "Δ": "Delta (verschil)", "∑": "Som (sigma)", "←": "Pijl naar links", "→": "Pijl naar rechts",
    "↑": "Pijl omhoog", "↓": "Pijl omlaag", "↔": "Pijl naar links en rechts", "⇒": "Dubbele pijl naar rechts (dus)",
    "✓": "Vinkje", "✔": "Dik vinkje", "✗": "Kruisje", "✘": "Dik kruisje", "★": "Ster (dicht)", "☆": "Ster (open)",
    "♥": "Hartje", "♡": "Hartje (open)", "♪": "Muzieknoot", "♫": "Muzieknoten", "☀": "Zon", "☁": "Wolk",
    "☂": "Paraplu", "☎": "Telefoon", "✉": "Envelop (brief)", "✂": "Schaar", "✏": "Potlood",
    "⌘": "Command-toets (Mac)", "⌥": "Option-toets (Mac)", "⏎": "Enter-toets", "⌫": "Backspace-toets",
    "℃": "Graden Celsius", "№": "Nummerteken", "¬": "Niet (logica)", "¦": "Onderbroken streep", "ß": "Ringel-s (Duits)",
    "ẞ": "Ringel-s hoofdletter (Duits)", "ĳ": "ij (één letter)", "Ĳ": "IJ (één letter)",
    "❤️": "Rood hartje", "👍": "Duim omhoog", "👎": "Duim omlaag",
    "😀": "Lachend gezicht", "😂": "Tranen van het lachen",
    "😊": "Blij gezicht", "😉": "Knipoog", "😍": "Verliefd", "😢": "Huilend gezicht", "😮": "Verbaasd",
    "😡": "Boos gezicht", "🙏": "Handen gevouwen (dank je)", "👏": "Klappende handen", "👋": "Zwaaiende hand",
    "🎉": "Feest (toeter)", "🎂": "Verjaardagstaart", "🎁": "Cadeautje", "🔥": "Vuur", "✅": "Groen vinkje",
    "❌": "Rood kruis", "⚠️": "Let op", "💯": "Honderd punten", "🙂": "Glimlach", "🤔": "Nadenkend",
    "🏳️‍🌈": "Regenboogvlag",
}

# Nederlandse zoekwoorden -> stukjes van de Engelse Unicode-naam. Een woord past als het in de Nederlandse naam
# staat, of als een van deze Engelse woorden in de Unicode-naam staat.
NL_WOORDEN = {
    "euro": ["euro"], "pond": ["pound"], "geld": ["currency", "money", "dollar", "euro", "pound", "yen", "coin"],
    "valuta": ["currency", "sign"], "pijl": ["arrow"], "pijltje": ["arrow"], "omhoog": ["up", "upwards"],
    "omlaag": ["down", "downwards"], "links": ["left", "leftwards"], "rechts": ["right", "rightwards"],
    "hart": ["heart"], "hartje": ["heart"], "ster": ["star"], "sterretje": ["star", "asterisk"],
    "vinkje": ["check mark", "check"], "vink": ["check"], "kruis": ["cross", "x", "multiplication"],
    "kruisje": ["cross", "ballot x", "multiplication x"], "lach": ["smil", "grin", "laugh", "joy"],
    "lachen": ["smil", "grin", "laugh", "joy"], "blij": ["smil", "grin", "happy"], "glimlach": ["smil"],
    "huilen": ["cry", "tear"], "verdrietig": ["sad", "cry", "disappointed", "frown"], "boos": ["angry", "pouting",
    "rage"],
    "knipoog": ["wink"], "kus": ["kiss"], "verliefd": ["heart eyes", "heart-eyes", "love", "smiling face with heart"],
    "duim": ["thumbs"], "hand": ["hand"], "handen": ["hands"], "zwaai": ["waving"], "klap": ["clapping"],
    "vuur": ["fire"], "zon": ["sun"], "maan": ["moon"], "wolk": ["cloud"], "regen": ["rain"], "sneeuw": ["snow"],
    "paraplu": ["umbrella"], "bliksem": ["lightning", "high voltage", "zap"], "water": ["water", "droplet", "wave"],
    "boom": ["tree"], "bloem": ["flower", "blossom", "tulip", "rose", "sunflower", "hibiscus"], "blad": ["leaf"],
    "kat": ["cat"], "poes": ["cat"], "hond": ["dog"], "paard": ["horse"], "koe": ["cow"], "varken": ["pig"],
    "vis": ["fish"], "vogel": ["bird"], "muis": ["mouse"], "konijn": ["rabbit"], "beer": ["bear"], "aap": ["monkey"],
    "slang": ["snake"], "kip": ["chicken"], "eend": ["duck"], "uil": ["owl"], "vlinder": ["butterfly"],
    "bij": ["bee"], "appel": ["apple"], "peer": ["pear"], "banaan": ["banana"], "druif": ["grape"],
    "aardbei": ["strawberry"], "citroen": ["lemon"], "taart": ["cake"], "brood": ["bread"], "kaas": ["cheese"],
    "koffie": ["coffee", "hot beverage"], "thee": ["tea"], "bier": ["beer"], "wijn": ["wine"], "pizza": ["pizza"],
    "ijs": ["ice", "ice cream"], "eten": ["food", "fork", "plate"], "feest": ["party", "confetti", "balloon", "tada"],
    "verjaardag": ["birthday", "cake"], "cadeau": ["gift", "wrapped present"], "kerst": ["christmas", "santa"],
    "muziek": ["music", "musical", "note"], "noot": ["note", "musical"], "telefoon": ["telephone", "phone"],
    "brief": ["envelope", "letter"], "mail": ["envelope", "e-mail", "mail"], "huis": ["house", "home"],
    "auto": ["automobile", "car"], "fiets": ["bicycle"], "trein": ["train", "railway"], "vliegtuig": ["airplane"],
    "boot": ["boat", "ship", "sailboat"], "bus": ["bus"], "klok": ["clock"], "tijd": ["clock", "hourglass", "watch"],
    "sleutel": ["key"], "slot": ["lock"], "boek": ["book"], "potlood": ["pencil"], "pen": ["pen"],
    "schaar": ["scissors"],
    "computer": ["computer", "laptop", "desktop"], "lamp": ["bulb", "lamp"],
    "bal": ["ball"], "voetbal": ["soccer"], "wereld": ["globe", "earth", "world"], "vlag": ["flag"],
    "plus": ["plus"], "min": ["minus", "hyphen"], "keer": ["multiplication", "times"], "gedeeld": ["division"],
    "delen": ["division"], "is": ["equal"], "gelijk": ["equal"], "ongelijk": ["not equal"],
    "ongeveer": ["almost equal"],
    "kleiner": ["less"], "groter": ["greater"], "wortel": ["root"], "oneindig": ["infinity"], "som": ["summation"],
    "graden": ["degree"], "procent": ["percent"], "promille": ["per mille"], "half": ["half"], "kwart": ["quarter"],
    "breuk": ["fraction", "vulgar"], "macht": ["superscript"], "kwadraat": ["superscript two"], "rond": ["circle"],
    "cirkel": ["circle"], "rondje": ["circle"], "bolletje": ["bullet", "circle"], "vierkant": ["square"],
    "blokje": ["block", "square"], "driehoek": ["triangle"], "ruit": ["diamond", "lozenge"], "lijn": ["line",
    "box drawings"],
    "streepje": ["dash", "hyphen"], "punt": ["dot", "point", "full stop"],
    "aanhalingsteken": ["quotation"], "aanhalingstekens": ["quotation"], "apostrof": ["apostrophe", "right single"],
    "accent": ["acute", "grave", "circumflex", "diaeresis", "tilde", "cedilla", "ring", "caron", "macron", "breve"],
    "trema": ["diaeresis"], "umlaut": ["diaeresis"], "dakje": ["circumflex"], "cedille": ["cedilla"],
    "streep": ["stroke", "dash", "bar", "line"], "griekse": ["greek"], "grieks": ["greek"], "romeins": ["roman"],
    "letter": ["letter"], "hoofdletter": ["capital"], "klein": ["small"], "kleine": ["small"], "teken": ["sign"],
    "copyright": ["copyright"], "handelsmerk": ["trade mark"], "paragraaf": ["section"], "vraagteken": ["question"],
    "uitroepteken": ["exclamation"], "omgekeerd": ["inverted", "reversed", "upside-down"], "spade": ["spade"],
    "schoppen": ["spade"], "harten": ["heart suit"], "klaver": ["club", "clover"], "klaveren": ["club suit"],
    "ruiten": ["diamond suit"], "schaak": ["chess"], "dobbelsteen": ["die face", "game die"], "sneeuwpop": ["snowman"],
    "smiley": ["smil", "face"], "gezicht": ["face"], "oog": ["eye"], "ogen": ["eyes"], "mond": ["mouth"],
    "man": ["man"], "vrouw": ["woman"], "kind": ["child", "baby", "boy", "girl"], "jongen": ["boy"], "meisje": ["girl"],
    "baby": ["baby"], "familie": ["family"], "spier": ["muscle", "biceps"], "ok": ["ok"], "goed": ["ok", "check",
    "thumbs up"],
    "fout": ["cross", "x", "prohibited"], "let": ["warning"], "waarschuwing": ["warning"], "verboden": ["prohibited",
                                                                                                           "no entry"],
    "recycle": ["recycl"], "kaart": ["map", "card"], "bord": ["plate"], "beker": ["cup", "trophy"],
    "medaille": ["medal"],
    "regenboog": ["rainbow"], "nederland": ["netherlands"], "belgie": ["belgium"], "enter": ["return", "enter"],
    "toets": ["key"],
}


def naam(teken: str, english: bool = False) -> str:
    """De naam van een teken: Nederlands als we hem kennen, anders de Unicode-naam (met een hoofdletter).

    english=True: always the Unicode name, for an English screen (a flag is 'Flag: Belgium')."""
    if not english and teken in NL_NAMEN:
        return NL_NAMEN[teken]
    kaal = teken.replace(VS16, "")
    if not english and kaal in NL_NAMEN:
        return NL_NAMEN[kaal]
    land = country(kaal)
    if land:
        return f"Flag: {COUNTRIES.get(land, land)}" if english else f"Vlag: {LANDEN.get(land, land)}"
    if len(kaal) == 1 and not english:
        letter = _letter_naam(kaal)
        if letter:
            return letter
    delen = [unicodedata.name(c, "") for c in kaal if c != ZWJ]
    tekst = " + ".join(d for d in delen if d) or "?"
    return tekst[:1] + tekst[1:].lower()


ACCENTEN = {"ACUTE": "accent aigu (´)", "GRAVE": "accent grave (`)", "CIRCUMFLEX": "dakje (^)",
            "DIAERESIS": "trema (¨)", "TILDE": "tilde (~)", "CEDILLA": "cedille", "RING ABOVE": "rondje erboven",
            "CARON": "haakje erboven (háček)", "STROKE": "streep erdoor", "MACRON": "streep erboven",
            "BREVE": "boogje erboven", "OGONEK": "staartje", "DOT ABOVE": "punt erboven",
            "DOUBLE ACUTE": "dubbel accent"}


def _letter_naam(c: str) -> str:
    """'é' -> 'Kleine e met accent aigu (´)'; alleen voor de gewone Latijnse letters met één accent."""
    m = re.fullmatch(r"LATIN (SMALL|CAPITAL) LETTER ([A-Z]) WITH (.+)", unicodedata.name(c, ""))
    if not m or m.group(3) not in ACCENTEN:
        return ""
    soort = "Kleine" if m.group(1) == "SMALL" else "Hoofdletter"
    letter = m.group(2).lower() if m.group(1) == "SMALL" else m.group(2)
    return f"{soort} {letter} met {ACCENTEN[m.group(3)]}"


def code(teken: str) -> str:
    """'€' -> 'U+20AC'; meer tekens (een vlag) -> 'U+1F1F3 U+1F1F1'."""
    return " ".join(f"U+{ord(c):04X}" for c in teken)


def html_code(teken: str) -> str:
    return "".join(f"&#{ord(c)};" for c in teken)


# ================================================================== zoeken ===

def alle_tekens() -> list[str]:
    """Elk teken één keer, in de volgorde van de groepen. Staat een teken er als letter én als emoji in (✅ bij de
    symbolen en bij de hartjes), dan telt de emoji (zoals je hem in de emojigroep ziet)."""
    volgorde: list[str] = []
    vorm: dict[str, str] = {}
    for g in GROEPEN:
        for c in g.tekens:
            kaal = c.replace(VS16, "") if len(c.replace(VS16, "")) == 1 else c
            if kaal not in vorm:
                volgorde.append(kaal)
                vorm[kaal] = c
            elif VS16 in c:
                vorm[kaal] = c
    return [vorm[k] for k in volgorde]


def _schoon(tekst: str) -> str:
    """Kleine letters, zonder accenten (zodat 'belgie' ook 'België' vindt)."""
    return "".join(c for c in unicodedata.normalize("NFD", tekst.lower()) if unicodedata.category(c) != "Mn")


def _engels(teken: str) -> str:
    land = country(teken)
    if land:
        return _schoon(f"flag {COUNTRIES.get(land, land)} {ALSO_CALLED.get(land, '')}")
    return " ".join(unicodedata.name(c, "") for c in teken).lower()


def _past(woord: str, nl_woorden: list[str], en: str, en_woorden: set[str]) -> bool:
    """Past dit zoekwoord? Altijd aan het begin van een woord: 'kat' vindt geen 'multiplication' (cat), 'ij' geen
    'gelijk'. Eén letter moet een heel woord zijn ('e met accent' vindt é, niet elk teken met een e)."""
    if len(woord) == 1:
        return woord in en_woorden or woord in nl_woorden
    if any(w.startswith(woord) for w in nl_woorden) or any(w.startswith(woord) for w in en_woorden):
        return True
    return any(re.search(r"(?<![a-z])" + re.escape(stuk), en) for stuk in NL_WOORDEN.get(woord, ()))


_VULWOORDEN = {"met", "en", "de", "het", "een", "naar", "van", "with", "and", "the", "a", "to", "of"}


def zoek(term: str, tekens: list[str] | None = None) -> list[str]:
    """Alle tekens die bij de zoekterm passen. Leeg -> []."""
    term = term.strip()
    if not term:
        return []
    bron = tekens if tekens is not None else alle_tekens()
    uit: list[str] = []
    # Een code: 'U+20AC' of '20ac' (vier tot zes hexcijfers, met minstens één cijfer: 'cafe' is een woord).
    m = re.fullmatch(r"(?:u\+|0x)?([0-9a-fA-F]{2,6})", term, re.IGNORECASE)
    if m and (term.lower().startswith(("u+", "0x")) or (len(m.group(1)) >= 4 and re.search(r"\d", m.group(1)))):
        try:
            c = chr(int(m.group(1), 16))
            if unicodedata.name(c, ""):
                uit.append(c)
        except (ValueError, OverflowError):
            pass
    # Tekens zelf (geplakt): die tekens, ook een vlag of 🏳️‍🌈 (meer codepunten, één teken).
    if not any(ch.isalnum() for ch in term):
        for c in splits(term.replace(" ", "")):
            if c not in uit:
                uit.append(c)
        return uit
    woorden = [w for w in _schoon(term).replace("-", " ").split() if w not in _VULWOORDEN] or [_schoon(term)]
    for c in bron:
        nl_woorden = re.findall(r"\w+", _schoon(naam(c)))
        en = _engels(c)
        en_woorden = set(re.split(r"[\s-]+", en))
        if all(_past(w, nl_woorden, en, en_woorden) for w in woorden):
            if c not in uit:
                uit.append(c)
            if len(uit) >= MAX_TREFFERS:
                break
    return uit


def splits(tekst: str) -> list[str]:
    """Tekst in losse tekens, met een emoji van meer codepunten als één geheel (een vlag, ❤️ of 🏳️‍🌈)."""
    uit: list[str] = []
    for c in tekst:
        vorige = uit[-1] if uit else ""
        vast = vorige and (c in (VS16, ZWJ) or vorige.endswith(ZWJ)
                           or (0x1F1E6 <= ord(c) <= 0x1F1FF and len(vorige) == 1 and 0x1F1E6 <= ord(vorige) <= 0x1F1FF))
        if vast:
            uit[-1] += c
        else:
            uit.append(c)
    return uit


# ================================================================== recent ===

def lees_recent() -> list[str]:
    try:
        data = json.loads(_cfg().read_text(encoding="utf-8"))
        r = data.get("recent", []) if isinstance(data, dict) else []
        return [c for c in r if isinstance(c, str) and 0 < len(c) <= 16][:MAX_RECENT]
    except (OSError, ValueError):
        return []


def bewaar_recent(recent: list[str]) -> None:
    pad = _cfg()
    try:
        pad.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = json.loads(pad.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        data["recent"] = recent[:MAX_RECENT]
        nieuw = pad.with_suffix(".nieuw")
        nieuw.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(nieuw, pad)
    except OSError:
        pass


def voeg_recent(recent: list[str], teken: str) -> list[str]:
    """Zet het teken vooraan (één keer), en houd er MAX_RECENT."""
    return ([teken] + [c for c in recent if c != teken])[:MAX_RECENT]


def is_emoji(teken: str) -> bool:
    kaal = teken.replace(VS16, "")
    return VS16 in teken or any(ord(c) >= 0x1F000 for c in kaal)
