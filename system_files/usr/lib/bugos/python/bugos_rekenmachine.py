"""De logica achter de Rekenmachine (bugos-rekenmachine): een som uitrekenen, zonder Qt (zodat het te testen is).

Een som is een gewone tekst, zoals 12+sqrt(9)*3. Wat je ziet, is dezelfde som mooi gemaakt: 12 + √(9) × 3.
  - Rekenen met Decimal (zoals op papier): 0,1 + 0,2 = 0,3, niet 0,30000000000000004.
  - Keer en delen gaan voor plus en min (zoals je op school leerde, en zoals een telefoon het doet).
  - Procent zoals in Windows: 200 + 10% = 220, 200 × 10% = 20, 10% = 0,1.
  - Nooit eval(): een eigen, kleine rekenregel-lezer. Wat hij niet kent, is 'Ongeldige invoer'.
"""
from __future__ import annotations

import math
import re
from decimal import (Context, Decimal, DivisionByZero, Inexact, InvalidOperation, Overflow, getcontext,
                     localcontext)

from bugos_base import t

PRECISIE = 34          # cijfers waarmee gerekend wordt
ALL_DIGITS = Decimal("1." + "0" * (PRECISIE - 1))     # times this: the same number with all its digits, zeros at the end too
TONEN = 16             # cijfers die je ziet (zoals Windows)
MAX_FACULTEIT = 3248   # 3249! past niet meer (net als in Windows)

FUNCTIES = {"sqrt", "sqr", "inv", "negate", "sin", "cos", "tan", "asin", "acos", "atan", "ln", "log", "abs"}
CONSTANTEN = {"pi": Decimal("3.141592653589793238462643383279503"), "e": Decimal("2.718281828459045235360287471352662")}
OPERATOREN = "+-*/^"
SIGN = "~"             # the minus of a negative number: an answer, the memory, or made with ±. It goes along with the number
#                        in everything you do next: (−5)^2 = 25. A - that you type counts after the power: −5^2 = −25 (B435).
# An answer or the memory with more digits than you see stands in the sum as [0.333…], with all of them, so 1 ÷ 3 = × 3 = 1
# (B454). An answer that was rounded has all PRECISIE digits there, an exact one only its own (see bereken). See answer.


class Fout(Exception):
    """Een som die niet kan. soort: 'nul' (delen door nul), 'groot' (te groot getal) of 'ongeldig'."""

    def __init__(self, soort: str):
        super().__init__(soort)
        self.soort = soort

    def uitleg(self) -> str:
        return {"nul": t("Kan niet delen door nul", "Cannot divide by zero"),
                "groot": t("Te groot getal", "Number too large")}.get(self.soort,
                                                                      t("Ongeldige invoer", "Invalid input"))


# ===================================================================================================== lezen

_TOKEN = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|\[(\d+\.?\d*(?:E[+-]\d+)?)\]|([a-z]+)|(.))")


def tokens(som: str) -> list[tuple[str, str]]:
    """De som in stukjes: ('getal', '12.5'), ('answer', '1.22E+1134'), ('naam', 'sqrt'), ('teken', '+'). Fout('ongeldig')
    bij iets onbekends."""
    uit: list[tuple[str, str]] = []
    for m in _TOKEN.finditer(som):
        getal, whole, naam, teken = m.groups()
        if getal is not None:
            uit.append(("getal", getal))
        elif whole is not None:
            uit.append(("answer", whole))
        elif naam is not None:
            if naam not in FUNCTIES and naam not in CONSTANTEN:
                raise Fout("ongeldig")
            uit.append(("naam", naam))
        elif teken is not None and teken.strip():
            if teken not in OPERATOREN + "()%!" + SIGN:
                raise Fout("ongeldig")
            uit.append(("teken", teken))
    return uit


class _Lezer:
    """Rekenregels (van laag naar hoog): + -, × ÷, - ervoor, ^ (van rechts), ! en % erachter, getallen en (...).
    Een min ervoor telt na de macht, zoals op school: −2^2 = −4 (en 2^−1 mag ook)."""

    def __init__(self, som: str, graden: bool):
        self.t = tokens(som)
        self.i = 0
        self.graden = graden

    def kijk(self) -> tuple[str, str] | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def neem(self) -> tuple[str, str]:
        tk = self.t[self.i]
        self.i += 1
        return tk

    def is_teken(self, *tekens: str) -> bool:
        tk = self.kijk()
        return tk is not None and tk[0] == "teken" and tk[1] in tekens

    def alles(self) -> Decimal:
        if not self.t:
            return Decimal(0)
        waarde = self.som()
        if self.i != len(self.t):
            raise Fout("ongeldig")
        return waarde

    def som(self) -> Decimal:
        waarde, _pct = self.term()
        while self.is_teken("+", "-"):
            plus = self.neem()[1] == "+"
            rechts, pct = self.term()
            if pct:                       # 200 + 10% = 200 + 20
                rechts = waarde * rechts
            waarde = _tidy(waarde + rechts if plus else waarde - rechts)
        return waarde

    def term(self) -> tuple[Decimal, bool]:
        waarde, pct = self.min_ervoor()
        while True:
            if self.is_teken("*", "/"):
                keer = self.neem()[1] == "*"
                rechts, _p = self.min_ervoor()
                if keer:
                    waarde *= rechts
                else:
                    if rechts == 0:
                        raise Fout("nul")
                    waarde /= rechts
                pct = False
            elif self._kan_impliciet():    # 2π, 3(4+1), 2sqrt(9): keer zonder teken
                rechts, _p = self.macht()
                waarde *= rechts
                pct = False
            else:
                return _tidy(waarde), pct

    def _kan_impliciet(self) -> bool:
        tk = self.kijk()
        if tk is None or self.i == 0:
            return False
        vorige = self.t[self.i - 1]
        na_iets = vorige[0] in ("getal", "answer") or (vorige[0] == "naam" and vorige[1] in CONSTANTEN) \
            or (vorige[0] == "teken" and vorige[1] in ")!%")
        voor_iets = tk[0] in ("naam", "getal", "answer") or (tk[0] == "teken" and tk[1] == "(")
        return na_iets and voor_iets

    def min_ervoor(self) -> tuple[Decimal, bool]:
        if self.is_teken("-"):
            self.neem()
            w, pct = self.min_ervoor()
            return -w, pct
        if self.is_teken("+"):
            self.neem()
            return self.min_ervoor()
        return self.macht()

    def macht(self) -> tuple[Decimal, bool]:
        grond, pct = self.erachter()
        if self.is_teken("^"):
            self.neem()
            exponent, _p = self.min_ervoor()   # van rechts: 2^3^2 = 2^9; en 2^-1 = 0,5
            return _macht(grond, exponent), False
        return grond, pct

    def erachter(self) -> tuple[Decimal, bool]:
        waarde = self.basis()
        pct = False
        while self.is_teken("!", "%"):
            if self.neem()[1] == "!":
                waarde = _faculteit(waarde)
                pct = False
            else:
                waarde = waarde / 100
                pct = True
        return waarde, pct

    def basis(self) -> Decimal:
        tk = self.kijk()
        if tk is None:
            raise Fout("ongeldig")
        soort, tekst = self.neem()
        if soort == "getal":
            return Decimal(tekst)
        if soort == "answer":
            waarde = Decimal(tekst)
            if len(waarde.as_tuple().digits) >= PRECISIE:
                getcontext().flags[Inexact] = True       # (it was rounded, see _tidy and bereken)
            return waarde
        if soort == "naam" and tekst in CONSTANTEN:
            return CONSTANTEN[tekst]
        if soort == "naam":
            if not self.is_teken("("):
                raise Fout("ongeldig")
            self.neem()
            binnen = self.som()
            if not self.is_teken(")"):
                raise Fout("ongeldig")
            self.neem()
            return _functie(tekst, binnen, self.graden)
        if tekst == "(":
            binnen = self.som()
            if not self.is_teken(")"):
                raise Fout("ongeldig")
            self.neem()
            return binnen
        if tekst == SIGN:
            return -self.basis()
        raise Fout("ongeldig")


def _tidy(d: Decimal) -> Decimal:
    """Take away what rounding left behind: 1 ÷ 3 × 3 is 0.999… with 34 nines, so 1; else − 1 gives −1e-34. In a sum in which
    nothing was rounded every digit is real."""
    if getcontext().flags[Inexact]:
        short = d.normalize(Context(prec=PRECISIE - 4))
        if len(short.as_tuple().digits) <= PRECISIE - 10:
            return short
    return d


def _macht(grond: Decimal, exponent: Decimal) -> Decimal:
    if grond == 0 and exponent < 0:
        raise Fout("nul")
    if grond < 0 and exponent != exponent.to_integral_value():
        raise Fout("ongeldig")
    if grond == 0 and exponent == 0:
        return Decimal(1)
    return grond ** exponent


def _faculteit(n: Decimal) -> Decimal:
    if n != n.to_integral_value() or n < 0:
        raise Fout("ongeldig")
    if n > MAX_FACULTEIT:
        raise Fout("groot")
    return Decimal(math.factorial(int(n)))


def _rond_float(x: float) -> Decimal:
    """Een uitkomst van math (sin, ln) als Decimal, op 15 cijfers: sin(30°) is dan echt 0,5 en sin(180°) echt 0."""
    if math.isnan(x) or math.isinf(x):
        raise Fout("ongeldig")
    if abs(x) < 1e-15:
        return Decimal(0)
    return Decimal(repr(float(f"{x:.15g}")))


def _functie(naam: str, x: Decimal, graden: bool) -> Decimal:
    if naam == "sqrt":
        if x < 0:
            raise Fout("ongeldig")
        return x.sqrt()
    if naam == "sqr":
        return x * x
    if naam == "inv":
        if x == 0:
            raise Fout("nul")
        return 1 / x
    if naam == "negate":
        return -x
    if naam == "abs":
        return abs(x)
    if naam in ("ln", "log"):
        if x <= 0:
            raise Fout("ongeldig")
        return x.ln() if naam == "ln" else x.log10()
    if naam in ("sin", "cos", "tan"):
        if graden:
            rest = x % 360
            # Precies op 90° of 270° bestaat tan niet (niet een heel groot getal, zoals float zou zeggen).
            if naam == "tan" and rest % 180 == 90:
                raise Fout("ongeldig")
            hoek = math.radians(float(rest))
        else:
            hoek = float(x)
        return _rond_float(getattr(math, naam)(hoek))
    if naam in ("asin", "acos", "atan"):
        if naam != "atan" and not -1 <= x <= 1:
            raise Fout("ongeldig")
        hoek = getattr(math, naam)(float(x))
        return _rond_float(math.degrees(hoek) if graden else hoek)
    raise Fout("ongeldig")


def sluit_haakjes(som: str) -> str:
    """De haakjes die nog open staan, dicht (zoals Windows bij '=')."""
    return som + ")" * max(0, som.count("(") - som.count(")"))


def bereken(som: str, graden: bool = True) -> Decimal:
    """De uitkomst van de som. Fout als het niet kan."""
    ctx = Context(prec=PRECISIE, Emax=999_999, Emin=-999_999,
                  traps=[InvalidOperation, DivisionByZero, Overflow])
    try:
        with localcontext(ctx):
            uit = _Lezer(sluit_haakjes(som), graden).alles()
            uit = +uit   # afronden op PRECISIE
            # (The next sum can see whether this one was rounded: 0.250000…, with zeros at the end, or 0.25.)
            uit = uit * ALL_DIGITS if getcontext().flags[Inexact] else uit.normalize()
    except Overflow:
        raise Fout("groot") from None
    except DivisionByZero:
        raise Fout("nul") from None
    except (InvalidOperation, IndexError, ValueError, OverflowError):
        raise Fout("ongeldig") from None
    if uit.is_nan() or uit.is_infinite():
        raise Fout("groot")
    return uit


def probeer(som: str, graden: bool = True) -> Decimal | None:
    """Zoals bereken, maar None als het (nog) niet kan: voor de grijze uitkomst onder een som die je nog typt."""
    try:
        return bereken(som, graden)
    except Fout:
        return None


# ===================================================================================================== tonen

def toon_getal(d: Decimal, komma: str = ",", punt: str = ".") -> str:
    """Een getal zoals je het ziet: 1.234.567,89 (Nederlands) of met e+20 als hij heel groot of klein is."""
    if d.is_zero():
        return "0"
    with localcontext(Context(prec=TONEN)):
        d = +d
    teken = "-" if d < 0 else ""
    d = abs(d)
    exp = d.adjusted()
    if exp >= TONEN or exp < -12:
        cijfers = f"{d:.{TONEN - 1}e}"
        mantisse, macht = cijfers.split("e")
        mantisse = mantisse.rstrip("0").rstrip(".").replace(".", komma)
        return f"{teken}{mantisse}e{'+' if int(macht) >= 0 else '-'}{abs(int(macht))}"
    tekst = format(d, "f")
    if "." in tekst:
        tekst = tekst.rstrip("0").rstrip(".")
    heel, _, rest = tekst.partition(".")
    heel = _groepen(heel, punt)
    return teken + heel + (komma + rest if rest else "")


def answer(d: Decimal) -> str:
    """An answer or the memory as a piece of the next sum: its digits, or [the whole value] when it has more than you see."""
    shown = toon_getal(d.copy_abs(), ".", "")
    if "e" in shown or Decimal(shown) != d.copy_abs():
        shown = f"[{d.copy_abs()}]"
    return (SIGN if d < 0 else "") + shown


def _typed(som: str) -> str:
    """The sum with an answer at its end as the digits that you see, to go on typing in them. One that you see with an
    exponent (1.22e+1134) has no digits to type in: it goes."""
    if not som.endswith("]"):
        return som
    shown = toon_getal(Decimal(som[som.rindex("[") + 1:-1]), ".", "")
    return wis_invoer(som) if "e" in shown else som[:som.rindex("[")] + shown


def _groepen(heel: str, punt: str) -> str:
    if len(heel) <= 3 or not punt:
        return heel
    delen = []
    while len(heel) > 3:
        delen.insert(0, heel[-3:])
        heel = heel[:-3]
    return punt.join([heel] + delen)


_MOOI = {"sqrt": "√", "sqr": "sqr", "inv": "1/", "negate": "negate", "pi": "π", "e": "e", "abs": "abs",
         "sin": "sin", "cos": "cos", "tan": "tan", "asin": "sin⁻¹", "acos": "cos⁻¹", "atan": "tan⁻¹",
         "ln": "ln", "log": "log"}


def toon_som(som: str, komma: str = ",", punt: str = ".") -> str:
    """De som zoals je hem ziet: 12 + √(9) × 3, −5, 1.234,5 ÷ 2."""
    try:
        stukken = tokens(som)
    except Fout:
        return som
    uit = []
    vorige: tuple[str, str] | None = None
    close = ""
    for i, (soort, tekst) in enumerate(stukken):
        if soort == "getal":
            heel, punt_erin, rest = tekst.partition(".")
            uit.append(_groepen(heel, punt) + (komma if punt_erin else "") + rest + close)
            close = ""
        elif soort == "answer":
            number = toon_getal(Decimal(tekst), komma, punt)
            if "e" in number and not close and stukken[i + 1:i + 2] in ([("teken", "^")], [("teken", "!")]):
                number = f"({number})"                 # (1e+20)^2
            uit.append(number + close)
            close = ""
        elif tekst == SIGN:
            # Between brackets where the minus would read as something else: (−5)^2 and 10 − (−5).
            number, after = (*stukken[i + 1:i + 3], ("", ""), ("", ""))[:2]
            if number[0] in ("getal", "answer") and (after[1] in ("^", "!") or vorige == ("teken", "-")):
                uit.append("(")
                close = ")"
            uit.append("−")
        elif soort == "naam":
            uit.append(_MOOI.get(tekst, tekst))
        elif tekst in "+-*/^":
            # Een min aan het begin, na een teken of na '(' hoort bij het getal: geen spaties.
            los = vorige is None or (vorige[0] == "teken" and vorige[1] in "+-*/^(")
            if tekst == "-" and los:
                uit.append("−")
            elif tekst == "^":
                uit.append("^")
            else:
                uit.append({"+": " + ", "-": " − ", "*": " × ", "/": " ÷ "}[tekst])
        else:
            uit.append(tekst)
        vorige = (soort, tekst)
    return "".join(uit)


# ===================================================================================================== typen

def _laatste_getal(som: str) -> str:
    """The number at the end of the sum that you are typing ("" when it ends with something else)."""
    i = len(som)
    while i and (som[i - 1].isdigit() or som[i - 1] == "."):     # (from the end: a sum can have a very long number, B467)
        i -= 1
    return som[i:]


def is_number(som: str) -> bool:
    """Is this sum just one number, with nothing to work out?"""
    return bool(re.fullmatch(rf"[-{SIGN}]?(\d+\.?\d*|\.\d+|\[[^\[\]]*\])", som))


def begin_laatste(som: str) -> int | None:
    """Waar het laatste 'ding' van de som begint (een getal, π, (…), √(…), met ! of % erachter). None: geen.
    The minus of a negative number (SIGN) is part of it."""
    b = _begin_without_sign(som)
    return b - 1 if b and som[b - 1] == SIGN else b


def _begin_without_sign(som: str) -> int | None:
    i = len(som)
    while i > 0 and som[i - 1] in "!%":
        i -= 1
    if i == 0:
        return None
    if som[i - 1] == "]":
        return som.rindex("[", 0, i)
    if som[i - 1] == ")":
        diepte = 0
        j = i - 1
        while j >= 0:
            if som[j] == ")":
                diepte += 1
            elif som[j] == "(":
                diepte -= 1
                if diepte == 0:
                    break
            j -= 1
        if j < 0:
            return None
        while j > 0 and som[j - 1].isalpha():
            j -= 1
        return j
    if som[i - 1].isdigit() or som[i - 1] == ".":
        j = i
        while j > 0 and (som[j - 1].isdigit() or som[j - 1] == "."):
            j -= 1
        return j
    if som[i - 1].isalpha():
        j = i
        while j > 0 and som[j - 1].isalpha():
            j -= 1
        return j if som[j:i] in CONSTANTEN else None
    return None


def open_haakjes(som: str) -> int:
    return som.count("(") - som.count(")")


def tik(som: str, teken: str) -> str:
    """Typ één teken (cijfer, komma als '.', + - * / ^ ( ) % !). Wat niet kan, doet niets."""
    if som.endswith(SIGN) and not teken.isdigit() and teken not in ".(":
        som = som[:-1]                       # ± and then no number: the minus goes
    if teken.isdigit() or (teken == "." and "." not in _laatste_getal(_typed(som))):
        som = _typed(som)
    laatste = som[-1:] if som else ""
    if teken.isdigit():
        if laatste in (")", "!", "%"):
            return som + "*" + teken
        getal = _laatste_getal(som)
        if getal == "0" and not (len(som) > 1 and som[-2].isalnum()):
            return som[:-1] + teken          # geen 007: een 0 vooraan wordt vervangen
        return som + teken
    if teken == ".":
        getal = _laatste_getal(som)
        if "." in getal or laatste == "]":
            return som
        if not getal:
            if laatste in (")", "!", "%") or (laatste.isalpha() and begin_laatste(som) is not None):
                return som + "*0."
            return som + "0."
        return som + "."
    if teken in "+*/^":
        if not som:
            return "0" + teken
        if laatste == "(":
            return som
        if laatste in OPERATOREN:
            # Een ander teken: het vorige vervangen (ook een min erachter: 5*- en dan + wordt 5+).
            kort = som.rstrip(OPERATOREN)
            return (kort + teken) if kort else "0" + teken
        if laatste == ".":
            som = som[:-1]
        return som + teken
    if teken == "-":
        if laatste == "-":
            return som
        if laatste == "+":
            return som[:-1] + "-"
        if laatste == ".":
            som = som[:-1]
        return som + "-"
    if teken == "(":
        if laatste and (laatste.isdigit() or laatste in ").!%" or begin_laatste(som) is not None):
            return som.rstrip(".") + "*("
        return som + "("
    if teken == ")":
        if open_haakjes(som) <= 0 or laatste in OPERATOREN + "(" or not som:
            return som
        return som.rstrip(".") + ")"
    if teken in "%!":
        if begin_laatste(som.rstrip(".")) is None:
            return som
        return som.rstrip(".") + teken
    return som


def constante(som: str, naam: str) -> str:
    """π of e erbij (na een getal: keer)."""
    if som and begin_laatste(som.rstrip(".")) is not None:
        return som.rstrip(".") + "*" + naam
    return som + naam


def functie_open(som: str, naam: str) -> str:
    """Wetenschappelijk: 'sin(' en dan typ je verder (na een getal: keer)."""
    if som and begin_laatste(som.rstrip(".")) is not None:
        return som.rstrip(".") + "*" + naam + "("
    return som + naam + "("


def pas_toe(som: str, naam: str) -> str:
    """√, x², 1/x, ± op het laatste ding van de som, zoals Windows: 9 → √(9), 5 + 4 → 5 + sqr(4).
    Staat er een teken achteraan (5 +), dan op het getal ervoor: 5 + √(5)."""
    som = som.rstrip(".")
    b = begin_laatste(som)
    if b is None:
        kort = som.rstrip(OPERATOREN)
        if kort != som:
            b2 = begin_laatste(kort)
            stuk = kort[b2:] if b2 is not None else "0"
            return som + f"{naam}({stuk})"
        if som.endswith("("):
            return som + f"{naam}(0)"
        return f"{naam}({som or '0'})" if not som else som + f"{naam}(0)"
    return som[:b] + f"{naam}(" + som[b:] + ")"


def wissel_teken(som: str) -> str:
    """± (F9): een gewoon getal krijgt een min (of raakt hem kwijt); iets anders wordt negate(…)."""
    som = som.rstrip(".")
    b = begin_laatste(som)
    if b is None:
        return som if som else SIGN
    stuk = som[b:]
    if stuk.startswith(SIGN):
        return som[:b] + stuk[1:]
    if is_number(stuk):
        if b > 0 and som[b - 1] == "-" and (b == 1 or som[b - 2] in OPERATOREN + "("):
            return som[:b - 1] + stuk
        return som[:b] + SIGN + stuk
    if stuk.startswith("negate(") and stuk.endswith(")") and begin_laatste(som[:-1] + ")") == b:
        return som[:b] + stuk[len("negate("):-1]
    return som[:b] + "negate(" + stuk + ")"


def weg(som: str) -> str:
    """Backspace: het laatste teken weg; 'sqrt(' of 'pi' in één keer."""
    if not som:
        return ""
    if som.endswith("]"):
        digits = _typed(som)
        return digits[:-1] if digits != wis_invoer(som) else digits
    m = re.search(r"([a-z]+\(|pi|e)$", som)
    if m and (m.group(1).endswith("(") or m.group(1) in CONSTANTEN):
        return som[: m.start(1)]
    return som[:-1]


def wis_invoer(som: str) -> str:
    """CE: het getal dat je nu typt weg (de rest van de som blijft)."""
    b = begin_laatste(som)
    if b is None:
        return som
    return som[:b]


def put(som: str, piece: str) -> str:
    """The memory or a pasted sum behind this one, in the place of the number you were typing (if any)."""
    if som and som[-1] not in OPERATOREN + SIGN + "(":
        som = wis_invoer(som)
    if som.endswith(SIGN) and piece.startswith(SIGN):
        return som[:-1] + piece[1:]
    return som + (f"({piece})" if som and piece.startswith("-") else piece)


# A number as it was written somewhere: digits with points, commas, spaces or ' in them.
_WRITTEN = re.compile(r"[\d.,]+(?:[ \u00a0\u2009\u202f'’](?=\d)[\d.,]+)*")
_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:([., \u00a0\u2009\u202f'’])\d{3})(?:\1\d{3})*|[1-9]\d?(?:,\d\d)+,\d{3}")     # (or India: 1,23,456)
# Two numbers next to each other, or the ends of two lines or cells with no sign between them.
_TWO = re.compile(r"[\d.]\s+[\d.]|[\d.)!%a-z]\s*[\t\n\v\f\r\x85\u2028\u2029]\s*[\d.(a-z]")


def _written_number(n: str, komma: str) -> str | None:
    """1,234.56 or 1.234,56 or 1 234,56 as digits with a point; None when it is not one number. The region decides only
    when it can be both: 1.234."""
    mark = re.sub(r"\d", "", n)[-1:]
    whole, point, decimals = n, "", ""
    if mark in (".", ",") and n.count(mark) == 1 and (mark == komma or not _THOUSANDS.fullmatch(n)):
        whole, _, decimals = n.partition(mark)
        point = "."
    if whole.isdigit() or _THOUSANDS.fullmatch(whole) or (decimals and not whole):
        return re.sub(r"\D", "", whole) + point + decimals
    return None


def plak(tekst: str, komma: str = ",") -> str | None:
    """Iets geplakt (Ctrl+V): als het een getal of som is, die som; anders None."""
    s = tekst.strip().replace("×", "*").replace("÷", "/").replace("−", "-").replace("π", "pi").replace("√", "sqrt")
    s = s.replace("x", "*").replace("X", "*")
    if SIGN in s or "[" in s or len(s) > 2000:
        return None
    s = _WRITTEN.sub(lambda m: _written_number(m[0], komma) or "?", s)           # (a ? is in no sum)
    if _TWO.search(s):
        return None
    s = re.sub(r"\s", "", s).removesuffix("=")
    # 1.5e+20, as the Calculator shows it: one number.
    s = re.sub(r"(\d+\.?\d*|\.\d+)[eE]([+-]?)(\d+)", lambda m: f"[0{m[1]}E{m[2] or '+'}{m[3]}]", s)
    if not s or len(s) > 500:
        return None
    if s[0] == "-" and is_number(s):
        s = SIGN + s[1:]
    try:
        tokens(s)
    except Fout:
        return None
    return s if probeer(s) is not None else None
