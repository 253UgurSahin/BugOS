#!/usr/bin/env python3
"""Test van de Rekenmachine (bugos-rekenmachine): de rekenregels, wat je ziet, typen met het toetsenbord,
geschiedenis en geheugen.

Gebruik:  QT_QPA_PLATFORM=offscreen python3 tools/test_rekenmachine.py
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bugos-rekenmachine-test-"))
(TMP / "thuis" / ".config").mkdir(parents=True)
os.environ.update(HOME=str(TMP / "thuis"), XDG_CONFIG_HOME=str(TMP / "thuis" / ".config"), LC_ALL="nl_NL.UTF-8",
                  LANGUAGE="nl", XDG_RUNTIME_DIR=str(TMP), BUGOS_PYTHON=str(ROOT / "system_files/usr/lib/bugos/python"),
                  BUGOS_MEERDERE="1")
sys.path.insert(0, str(ROOT / "system_files/usr/lib/bugos/python"))

fouten = 0


def klopt(voorwaarde: bool, wat: str) -> None:
    global fouten
    print(("OK    " if voorwaarde else "FOUT  ") + wat)
    if not voorwaarde:
        fouten += 1


import bugos_rekenmachine as rm  # noqa: E402


def uit(som: str, graden: bool = True) -> str:
    try:
        return rm.toon_getal(rm.bereken(som, graden))
    except rm.Fout as e:
        return "!" + e.soort


SOMMEN = [
    ("0.1+0.2", "0,3", "geen afrondingsfoutjes zoals 0,30000000000000004"),
    ("12+3*4", "24", "keer gaat voor plus"),
    ("(12+3)*4", "60", "haakjes eerst"),
    ("10-4-3", "3", "min van links naar rechts"),
    ("100/4/5", "5", "delen van links naar rechts"),
    ("200+10%", "220", "procent zoals Windows: 200 + 10% = 220"),
    ("200-10%", "180", "200 − 10% = 180"),
    ("200*10%", "20", "200 × 10% = 20"),
    ("10%", "0,1", "10% = 0,1"),
    ("2^10", "1.024", "macht, met een punt per duizendtal"),
    ("2^3^2", "512", "machten van rechts: 2^(3^2)"),
    ("-2^2", "-4", "−2² = −4 (zoals op school)"),
    ("(-2)^2", "4", "(−2)² = 4"),
    ("2^-1", "0,5", "een negatieve macht"),
    ("2*-3", "-6", "keer een negatief getal"),
    ("3(4+1)", "15", "keer zonder teken voor haakjes"),
    ("2pi", "6,283185307179586", "2π"),
    ("5!", "120", "faculteit"),
    ("0!", "1", "0! = 1"),
    ("1/3*3", "1", "1/3 × 3 = 1 (niet 0,999…)"),
    ("sqrt(2)", "1,414213562373095", "wortel, 16 cijfers"),
    ("sqr(-3)", "9", "kwadraat"),
    ("inv(8)", "0,125", "1/x"),
    ("negate(5)+1", "-4", "negate"),
    ("abs(-7)", "7", "|x|"),
    ("sin(30)", "0,5", "sin 30° = 0,5 (precies)"),
    ("cos(90)", "0", "cos 90° = 0 (niet 6e-17)"),
    ("sin(180)", "0", "sin 180° = 0"),
    ("tan(45)", "1", "tan 45° = 1"),
    ("asin(1)", "90", "sin⁻¹(1) = 90°"),
    ("ln(e)", "1", "ln(e) = 1"),
    ("log(1000)", "3", "log(1000) = 3"),
    ("((2+3", "5", "open haakjes gaan vanzelf dicht"),
    ("9999999999999999*10", "9,999999999999999e+16", "heel groot: met e+16"),
    ("1/7", "0,1428571428571429", "1/7 op 16 cijfers"),
    ("0.000000000000001", "1e-15", "heel klein: met e-15"),
    ("1/0", "!nul", "delen door nul"),
    ("inv(0)", "!nul", "1/0 via 1/x"),
    ("0^-1", "!nul", "0 tot de macht −1"),
    ("sqrt(-1)", "!ongeldig", "wortel van een negatief getal"),
    ("ln(0)", "!ongeldig", "ln(0)"),
    ("tan(90)", "!ongeldig", "tan 90° bestaat niet"),
    ("(-8)^(1/3)", "!ongeldig", "een gebroken macht van een negatief getal"),
    ("2.5!", "!ongeldig", "faculteit van een kommagetal"),
    ("3249!", "!groot", "3249! is te groot (zoals in Windows)"),
    ("10^999999999", "!groot", "veel te groot"),
    ("2+", "!ongeldig", "een halve som"),
    ("import os", "!ongeldig", "geen Python: alleen sommen"),
    ("__import__('os')", "!ongeldig", "geen eval"),
]
for som, verwacht, wat in SOMMEN:
    kreeg = uit(som)
    klopt(kreeg == verwacht, f"{wat}: {som} = {kreeg}")
klopt(uit("sin(pi/2)", graden=False) == "1" and uit("cos(pi)", graden=False) == "-1", "radialen: sin(π/2) = 1")
klopt(uit("") == "0", "een lege som is 0")

klopt(rm.toon_getal(Decimal("1234567.891")) == "1.234.567,891" and rm.toon_getal(Decimal("-0.5")) == "-0,5"
      and rm.toon_getal(Decimal("1234.5"), ".", ",") == "1,234.5", "getallen tonen: Nederlands en Engels")
klopt(rm.toon_som("12+sqrt(9)*3-(-5)/2^2") == "12 + √(9) × 3 − (−5) ÷ 2^2" and rm.toon_som("1234.50*-2") == "1.234,50 × −2"
      and rm.toon_som("2*pi") == "2 × π", "de som tonen: × ÷ −, √, π, en een min die bij het getal hoort")


def typ(tekst: str, som: str = "") -> str:
    for c in tekst:
        som = rm.tik(som, c)
    return som


klopt(typ("007") == "7" and typ("0.5") == "0.5" and typ("1..2") == "1.2" and typ(".5") == "0.5",
      "typen: geen 007, één komma per getal, ,5 wordt 0,5")
klopt(typ("5+*") == "5*" and typ("*3") == "0*3" and typ("5*-3") == "5*-3" and typ("5-+") == "5+",
      "twee tekens na elkaar: het laatste telt (maar 5 × −3 mag)")
klopt(typ("2(3") == "2*(3" and typ("(2)3") == "(2)*3" and typ("5)") == "5" and typ("(5+)") == "(5+",
      "haakjes: keer ertussen; geen ) zonder (")
klopt(typ("%") == "" and typ("50%") == "50%" and typ("5!") == "5!", "% en ! alleen na een getal")
klopt(rm.pas_toe("9", "sqrt") == "sqrt(9)" and rm.pas_toe("5+4", "sqr") == "5+sqr(4)" and rm.pas_toe("5+", "sqrt") == "5+sqrt(5)"
      and rm.pas_toe("(1+2)", "inv") == "inv((1+2))" and rm.pas_toe("sqrt(9)", "sqr") == "sqr(sqrt(9))" and rm.pas_toe("", "sqrt") == "sqrt(0)",
      "√, x², 1/x op het laatste getal, zoals Windows (5 + √ = 5 + √(5))")
klopt(rm.wissel_teken("12+3") == "12+~3" and rm.wissel_teken("12+~3") == "12+3" and rm.wissel_teken("12+-3") == "12+3"
      and rm.wissel_teken("5") == "~5" and rm.wissel_teken("~5") == "5"
      and rm.wissel_teken("-5") == "5" and rm.wissel_teken("sqrt(9)") == "negate(sqrt(9))"
      and rm.wissel_teken("negate(sqrt(9))") == "sqrt(9)" and uit(rm.wissel_teken("10-3")) == "13", "± (F9)")
# B435: ~ is the minus of a negative number (an answer, the memory, or made with ±); a - that you type still counts after
# the power, as at school.
klopt([uit(s) for s in ("~5^2", "-5^2", "sqr(~5)", "2+~3^2", "2^~1", "200+~10%", "~5!", "sqrt(~5)", "10-~5", "~(2+3)", "~", "5~")]
      == ["25", "-25", "25", "11", "0,5", "180", "!ongeldig", "!ongeldig", "15", "-5", "!ongeldig", "!ongeldig"],
      "a negative number takes its minus along")
klopt([rm.toon_som(s) for s in ("~5", "12+~3*2", "~5^2", "10-~5", "sqr(~5)", "~5!", "2^~1", "~")]
      == ["−5", "12 + −3 × 2", "(−5)^2", "10 − (−5)", "sqr(−5)", "(−5)!", "2^−1", "−"], "and shows brackets where they matter")
klopt(typ("+", "5*~") == "5+" and typ("-3", "5*~") == "5*-3" and typ("3.5", "~") == "~3.5" and typ("(2", "~") == "~(2"
      and typ(")", "(5+~") == "(5+" and typ("%", "~") == "" and rm.weg("~5") == "~" and rm.weg("~") == ""
      and rm.wis_invoer("12+~3") == "12+" and rm.plak("~5") is None and rm.plak("-5") == "~5" and rm.plak("-5+3") == "-5+3",
      "typing goes on after ±, and an operator takes a loose minus away")
klopt([rm.put(*x) for x in (("", "~5"), ("2+", "~5"), ("2+3", "7"), ("2*~", "7"), ("2*~", "~7"), ("2*", "-1+3"), ("", "-1+3"))]
      == ["~5", "2+~5", "2+7", "2*~7", "2*7", "2*(-1+3)", "-1+3"], "MR and paste: in the place of the number you were typing")
klopt(rm.weg("5+sqrt(") == "5+" and rm.weg("2*pi") == "2*" and rm.weg("12") == "1" and rm.weg("") == "",
      "Backspace: 'sqrt(' en π in één keer")
klopt(rm.wis_invoer("12+345") == "12+" and rm.wis_invoer("12+") == "12+", "CE: alleen het laatste getal weg")
# B467: after a long number and + the next key looked for "the last number" at every digit of it (500! ÷ 2: 3 seconds).
_long = "7" * 1200 + "+"
_begin = time.monotonic()
_got = [rm.tik(_long, "5") == _long + "5", rm.tik(_long, ".") == _long + "0."]
_took = time.monotonic() - _begin
klopt(all(_got) and _took < .2, f"a key after a very long number is quick ({_took:.2f} s)")
klopt([rm._laatste_getal(x) for x in ("12+3.45", "12+.5", "12+", "5.", "", "sqrt(9)", "7")] == ["3.45", ".5", "", "5.", "", "", "7"],
      "and the last number of a sum is still the same")
# B454: an answer with more digits than you see goes on with all of them, as [0.333…] in the sum.
_third, _huge = rm.answer(rm.bereken("1/3")), rm.answer(rm.bereken("500!"))
klopt([rm.answer(Decimal(x)) for x in ("40", "-5", "1246.50", "0", "0.0000001")] == ["40", "~5", "1246.5", "0", "0.0000001"]
      and _third == f"[0.{'3' * 34}]" and rm.answer(rm.bereken("0-1/3")) == "~" + _third and _huge.endswith("E+1134]"),
      f"an answer in the next sum: the digits, or the whole value when it has more than you see ({_third}, {_huge})")
klopt([uit(s) for s in (_third + "*3", "~" + _third + "*3", f"sqr({_third})*9", f"inv({_third})", _huge + "/500!", "2^" + _third + "^3-2^(1/27)")]
      == ["1", "-1", "1", "3", "1", "0"], "and the next sum works with that")
klopt([rm.toon_som(s) for s in (_third + "*3", "2-~" + _third, "~" + _third + "^2", _huge + "+1", _huge + "^2", "~" + _huge + "^2")]
      == ["0,3333333333333333 × 3", "2 − (−0,3333333333333333)", "(−0,3333333333333333)^2", "1,22013682599111e+1134 + 1",
          "(1,22013682599111e+1134)^2", "(−1,22013682599111e+1134)^2"], "you see it as a number like the others")
klopt([typ("5", _third), typ(".", _third), typ(".", "2+" + rm.answer(Decimal("12345678901234567"))), typ("+2", _third), typ("(", _third),
       rm.weg("2+~" + _third), rm.weg("2+~" + _huge), typ("5", "2+~" + _huge)]
      == ["0.33333333333333335", _third, "2+0.", _third + "+2", _third + "*(", "2+~0.333333333333333", "2+", "2+5"],
      "typing on goes in the digits that you see; a number with an exponent goes as a whole")
klopt([rm.pas_toe("2+" + _third, "sqr"), rm.wissel_teken("2+" + _third), rm.wissel_teken("2+~" + _third), rm.wis_invoer("2+~" + _third),
       rm.put("2+7", _third), rm.constante(_third, "pi")]
      == [f"2+sqr({_third})", f"2+~{_third}", f"2+{_third}", "2+", f"2+{_third}", f"{_third}*pi"]
      and rm.is_number("~" + _third) and rm.plak("[5]") is None and uit("[5") == uit("[x]") == uit("5]") == "!ongeldig",
      "and √, ±, CE, MR and π see one number")
klopt([uit(s) for s in ("1/3*3-1", "1/3+1/3+1/3-1", "sqr(sqrt(2))-2", "(10/3-3)*3-1", _third + "*3-1", "(1/3*3)!", "1/(1/3*3-1)", "ln(e)-1")]
      == ["0", "0", "0", "0", "0", "1", "!nul", "0"], "nothing is left of the rounding: 1 ÷ 3 × 3 − 1 = 0")
klopt([uit(s) for s in ("1000000000000000000000000000000001-10^33", "1+10^-33-1", "1/3-0.3333333333333333", "10^40+1-10^40")]
      == ["1", "1e-33", "3,333333333333333e-17", "0"], "and what is really there stays")
klopt(rm.plak("1.234,56") == "1234.56" and rm.plak("3 × 4") == "3*4" and rm.plak("hallo") is None
      and rm.plak("1.234.567") == "1234567" and rm.plak("1,5e+20") is not None and rm.plak("12+3=") == "12+3"
      and rm.plak("3.5", ".") == "3.5", "plakken: Nederlandse getallen, × en =; tekst niet")
# B455: a pasted number stays the number that you copied, whichever way it was written. What is not one number is not pasted.
# (the text, its value when the decimal sign of your region is a point, and when it is a comma; None: nothing is pasted)
PASTED = [
    ("12.50", "12.5", "12.5"), ("12,50", "12.5", "12.5"), ("0.125", "0.125", "0.125"), ("0,125", "0.125", "0.125"),
    ("1.234", "1.234", "1234"), ("1,234", "1234", "1.234"), ("1234,567", "1234.567", "1234.567"), (",5", "0.5", "0.5"), ("12.", "12", "12"),
    ("1,234.56", "1234.56", "1234.56"), ("1.234,56", "1234.56", "1234.56"), ("1,234,567.89", "1234567.89", "1234567.89"),
    ("1.234.567", "1234567", "1234567"), ("1,234,567", "1234567", "1234567"), ("1,23,456.78", "123456.78", "123456.78"),
    ("1 234 567", "1234567", "1234567"), ("1\u202f234,56", "1234.56", "1234.56"), ("1\u00a0234.56", "1234.56", "1234.56"),
    ("1'234.50", "1234.5", "1234.5"), ("1\u2019234,50", "1234.5", "1234.5"),
    ("12\t13", None, None), ("12\n13", None, None), ("12\r\n13\r\n", None, None), ("12  13", None, None), ("12 13", None, None),
    ("(1+2)\n(3+4)", None, None), ("5!\n3", None, None), ("1.2.3", None, None), ("1, 2, 3", None, None), ("1.234.56", None, None), ("192.168.1.1", None, None),
    ("12.50\r\n", "12.5", "12.5"), ("\t12.50\t", "12.5", "12.5"), ("12 +\n13", "25", "25"), ("12\n+ 13 =", "25", "25"), ("2 (3+4)", "14", "14"),
    ("1,000.5+1", "1001.5", "1001.5"), ("2.000 x 3", "6", "6000"), ("1.5e+20", "150000000000000000000", "150000000000000000000"),
    ("-1,5e+20", "-150000000000000000000", "-150000000000000000000"), (".5e3", "500", "500"), ("2e-3", "0.002", "0.002"), ("1e9999999", None, None),
]
for _text, *_values in PASTED:
    for _mark, _value in zip(".,", _values):
        _sum = rm.plak(_text, _mark)
        klopt(_sum is None if _value is None else _sum is not None and rm.bereken(_sum) == Decimal(_value),
              f"paste {_text!r} where the decimal sign is {_mark!r}: {_value} ({_sum!r})")
klopt(uit("sqr(" + rm.plak("1,5e+20") + ")") == "2,25e+40", "a pasted number with an exponent is one number in what you do with it")
_begin = time.monotonic()
klopt(rm.plak("1" + " \n" * 200000 + "2") is None and rm.plak("1" * 2000000) is None and time.monotonic() - _begin < 1,
      f"a very long text on the clipboard costs no time ({time.monotonic() - _begin:.1f} s)")

# ------------------------------------------------------------------------------------------------ het programma
lader = importlib.machinery.SourceFileLoader("rekenmachine", str(ROOT / "system_files/usr/bin/bugos-rekenmachine"))
spec = importlib.util.spec_from_loader("rekenmachine", lader)
rk = importlib.util.module_from_spec(spec)
lader.exec_module(rk)

from PySide6.QtCore import QPoint, QSize, Qt  # noqa: E402
from PySide6.QtGui import QAccessible  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = rk.maak_app("bugos-rekenmachine", "bugos-rekenmachine.desktop", ["test"])
w = rk.Rekenmachine()
w.show()
QTest.qWait(50)
klopt(w.groot.text() == "0" and w.windowTitle() == "Rekenmachine" and not w.wet.isVisible() and w.strook.isVisible(),
      "starts at 0, standard, with the adding-machine strip")
klopt(w.k_menu.objectName() == "titlebar_menu" and w.soort.nummer() == 0 and w.hasFocus(),
      "the menu button top left, 'Standard' chosen, and the keyboard goes to the sum (not to the menu button)")
# The window's own title bar (design step 9): ≡ at x=8, Standard | Scientific in the middle, minimize and close
# (no maximize), no hairline, and no other row above the strip.
_bar = w.titlebar
_kp = w.k_menu.mapTo(w, QPoint(0, 0))
_sp = w.soort.mapTo(w, QPoint(0, 0))
_knoppen = [k.objectName() for k in _bar.window_buttons.buttons()]
klopt(_bar.mapTo(w, QPoint(0, 0)) == QPoint(0, 0) and _bar.width() == w.width() and _bar.height() == 38
      and not _bar.line, "title bar: on top, full width, 38 px, no hairline")
klopt((_kp.x(), _kp.y(), w.k_menu.width(), w.k_menu.height()) == (8, 6, 28, 26) and w.k_menu.menu_ is w.menu,
      f"title bar: the ≡ 28x26 at x=8 opens the calculator menu ({_kp.toTuple()})")
_vrij = (_kp.x() + w.k_menu.width(), _bar.window_buttons.mapTo(w, QPoint(0, 0)).x())
klopt(w.soort.parentWidget() is _bar.centre_zone and abs(_sp.x() + w.soort.width() / 2 - sum(_vrij) / 2) <= 1
      and _sp.y() == 6 and w.soort.height() == 26 and all(k.height() == 22 for k in w.soort.knoppen),
      f"title bar: the Standard | Scientific segment centred between ≡ and the window buttons, as on the canvas, "
      f"22 px items ({_sp.toTuple()}, {w.soort.width()}, room {_vrij})")
# At its narrowest the window still fits the whole segment ('Wetenschap' was cut off at 300 px in Dutch).
_breed = w.size()
w.resize(200, w.height())
QTest.qWait(30)
_sp = w.soort.mapTo(w, QPoint(0, 0))
klopt(w.width() >= 300 and w.width() >= _bar.minimumSizeHint().width()
      and w.soort.width() >= w.soort.sizeHint().width() and _sp.x() >= _kp.x() + w.k_menu.width()
      and _sp.x() + w.soort.width() <= _bar.window_buttons.mapTo(w, QPoint(0, 0)).x(),
      f"title bar: at the minimum width ({w.width()} px) the segment is whole and between ≡ and the window buttons "
      f"({w.soort.width()} of {w.soort.sizeHint().width()} px at x={_sp.x()})")
w.resize(_breed)
QTest.qWait(30)
klopt(_knoppen == ["titlebar_min", "titlebar_close"]
      and _bar.window_buttons.buttons()[-1].mapTo(w, QPoint(0, 0)).x() + 32 == w.width() - 6,
      f"title bar: minimize and close (32x26, no maximize) flush right ({_knoppen})")
klopt(w.strook.mapTo(w, QPoint(0, 0)).y() >= 38, "the strip starts under the bar")


def toetsen(tekst: str) -> None:
    QTest.keyClicks(w, tekst)


def enter() -> None:
    QTest.keyClick(w, Qt.Key.Key_Return)


toetsen("1234,5+3*4")
klopt(w.boven_regel.text() == "1.234,5 + 3 × 4" and w.groot.text() == "1.246,5" and w.groot._is
      and w.groot._kleur == "tekst2",
      f"typing: the whole sum above, the answer already below it, lighter ({w.boven_regel.text()} {w.groot.text()})")
enter()
klopt(w.groot.text() == "1.246,5" and w.groot._kleur == "tekst" and w.boven_regel.text() == ""
      and w.geschiedenis == [("1.234,5 + 3 × 4", Decimal("1246.5"))],
      "Enter: the answer stands firm, the sum goes into the strip")
toetsen("+1")
enter()
klopt(w.groot.text() == "1.247,5", "after =: an operator goes on with the answer")
toetsen("7")
klopt(w.groot.text() == "7" and w.boven_regel.text() == "" and not w.groot._is, "after =: a digit starts a new sum")
QTest.keyClick(w, Qt.Key.Key_Escape)
klopt(w.groot.text() == "0", "Esc: all gone")

for k in ("9", "sqrt"):
    w.druk(k)
klopt(w.boven_regel.text() == "√(9)" and w.groot.text() == "3", "√ key: on the number")
w.druk("=")
w.druk("sqr")
klopt(w.boven_regel.text() == "sqr(3)" and w.groot.text() == "9", "after =: x² on the answer")

# B435: the keys x², √, |x|, ^, cos and n! on a negative number: the minus goes along.
_strip = list(w.geschiedenis)


def read_out(painted) -> str:
    """What a screen reader finds in a part that the app draws itself: the item that the keyboard is at, else the part."""
    node = QAccessible.queryAccessibleInterface(painted)
    return (node.focusChild() or node).text(QAccessible.Text.Name)


def with_keys(*codes: str) -> tuple[str, str]:
    w.druk("C")
    for c in codes:
        w.druk(c)
    return w.boven_regel.text(), w.groot.text()


for _name, _codes, _expect in (
        ("3 − 8 = x²", ("3", "-", "8", "=", "sqr"), ("sqr(−5)", "25")),
        ("3 − 8 = |x|", ("3", "-", "8", "=", "abs"), ("abs(−5)", "5")),
        ("0 − 60 = cos", ("0", "-", "6", "0", "=", "cos"), ("cos(−60)", "0,5")),
        ("3 − 8 = √ =", ("3", "-", "8", "=", "sqrt", "="), ("√(−5) =", "Ongeldige invoer")),
        ("0 − 5 = n! =", ("0", "-", "5", "=", "!", "="), ("(−5)! =", "Ongeldige invoer")),
        ("3 − 8 = ^ 2", ("3", "-", "8", "=", "^", "2"), ("(−5)^2", "25")),
        ("3 − 8 = + 1", ("3", "-", "8", "=", "+", "1"), ("−5 + 1", "-4")),
        ("5 ± x²", ("5", "±", "sqr"), ("sqr(−5)", "25")),
        ("5 ± 3 (typing goes on)", ("5", "±", "3"), ("", "−53")),
        ("± 5 x²", ("±", "5", "sqr"), ("sqr(−5)", "25")),
        ("2 + 3 ± ^ 2", ("2", "+", "3", "±", "^", "2"), ("2 + (−3)^2", "11")),
        ("5 ± MS C MR x²", ("5", "±", "MS", "C", "MR", "sqr"), ("sqr(−5)", "25")),
        ("10 − MR", ("5", "±", "MS", "C", "1", "0", "-", "MR"), ("10 − (−5)", "15")),
        ("10 × 3, then MR", ("5", "±", "MS", "C", "1", "0", "*", "3", "MR"), ("10 × −5", "-50")),
        ("8 = MR", ("5", "±", "MS", "C", "8", "=", "MR"), ("", "−5")),
        ("a minus that you type: − 5 ^ 2", ("-", "5", "^", "2"), ("−5^2", "-25"))):
    _got = with_keys(*_codes)
    klopt(_got == _expect, f"{_name}: {_got}")
w.druk("MC")
# B454: go on with an answer or with the memory: with the whole value, not with the digits on the screen.
for _name, _codes, _expect in (
        ("1 ÷ 3 = × 3 =", "1/3=*3=", ("", "1")), ("10 ÷ 3 = × 3 = − 10 =", "10/3=*3=-10=", ("", "0")),
        ("2 ÷ 3 = × 3 = − 2 =", "2/3=*3=-2=", ("", "0")), ("√2 = x² = − 2 =", ("2", "sqrt", "=", "sqr", "=", "-", "2", "="), ("", "0")),
        ("1 ÷ 3 = × 3", "1/3=*3", ("0,3333333333333333 × 3", "1")),
        ("1 ÷ 3 = MS, then MR × 3 =", (*"1/3=", "MS", "C", "MR", "*", "3", "="), ("", "1")),
        ("0 − 1 ÷ 3 = MS, 5 + MR", (*"0-1/3=", "MS", "C", "5", "+", "MR"), ("5 + −0,3333333333333333", "4,666666666666667")),
        ("1 ÷ 3 = ⌫", (*"1/3=", "weg"), ("", "0,3333333333333333")),
        ("1 ÷ 3 = ⌫ ⌫ × 3", (*"1/3=", "weg", "weg", "*", "3"), ("0,333333333333333 × 3", "0,999999999999999")),
        ("20! × 20! = ÷ 20! =", ("2", "0", "!", "*", "2", "0", "!", "=", "/", "2", "0", "!", "="), ("", "2,43290200817664e+18")),
        # What rounding leaves behind goes, but only in a sum that was rounded: these digits are real.
        ("4 + 10^30 = − 10^30 =", "4+10^30=-10^30=", ("", "4")), ("10^30 = + 1 = + 1 = − 10^30 =", "10^30=+1=+1=-10^30=", ("", "2")),
        ("5.8 + 10^30 = − 10^30 =", "5.8+10^30=-10^30=", ("", "5,8")), ("4 ÷ 3 = − 1 = × 3 = − 1 =", "4/3=-1=*3=-1=", ("", "0")),
        ("1000 ÷ 7 = − 142 = × 7 = − 6 =", "1000/7=-142=*7=-6=", ("", "0"))):
    _got = with_keys(*_codes)
    klopt(_got == _expect, f"{_name}: {_got}")
w.druk("MC")
w.druk("C")
QApplication.clipboard().setText("-5")
w.plak()
w.druk("sqr")
klopt(w.groot.text() == "25", f"a negative number that you paste, too ({w.boven_regel.text()} {w.groot.text()})")
w.druk("C")
for _text, _expect in (("1.234,56\r\n", "1.234,56"), ("12\t13", "1.234,56"), ("1,234.56", "1.234,56"), ("0.125", "0,125"), ("1.5e+20", "1,5e+20")):
    QApplication.clipboard().setText(_text)
    w.plak()
    klopt((w.boven_regel.text(), w.groot.text()) == ("", _expect), f"paste {_text!r}: {w.boven_regel.text()!r} {w.groot.text()!r}")
w.geschiedenis[:] = _strip
w.druk("C")
toetsen("8/0")
enter()
klopt(w.groot.text() == "Kan niet delen door nul" and not w.knoppen["+"].isEnabled() and not w.acties["M+"].isEnabled(),
      "divide by zero: a clear message, and the operators are off for a moment")
toetsen("5")
klopt(w.groot.text() == "5" and w.knoppen["+"].isEnabled(), "after an error: a digit starts again")
QTest.keyClick(w, Qt.Key.Key_F9)
klopt(w.groot.text() == "−5", "F9: plus or minus")
QTest.keyClick(w, Qt.Key.Key_Backspace)
QTest.keyClick(w, Qt.Key.Key_Backspace)
klopt(w.groot.text() == "0", "Backspace: one character at a time")
toetsen("12+345")
QTest.keyClick(w, Qt.Key.Key_Delete)
klopt(w.boven_regel.text() == "12 + ", f"Delete (CE): only the last number goes ({w.boven_regel.text()!r})")
w.druk("C")

# Memory: in the menu, with a small 'M' next to the number while something is in it.
toetsen("40")
w.druk("MS")
klopt(w.acties["MR"].isEnabled() and w.geheugen == 40 and not w.geheugen_label.isHidden()
      and w.geheugen_label.text() == "M  40", "MS: into memory (MR and MC turn on, 'M 40' shows)")
w.druk("C")
toetsen("2")
w.druk("M+")
toetsen("+")
w.druk("MR")
klopt(w.boven_regel.text() == "2 + 42", f"M+ and MR ({w.boven_regel.text()})")
QTest.keyClick(w, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
klopt(w.geheugen is None and not w.acties["MR"].isEnabled() and w.geheugen_label.isHidden(), "Ctrl+L (MC): memory empty")
w.druk("C")

# B466: M+ and M− with a number so small (or large) that Python writes it with an exponent, and with a negative one.
_wrong, _strip = [], list(w.geschiedenis)
for _in, _key, _next, _right in (("0,0000001", "M+", "5", "5.0000001"), ("0,0000001", "M-", "5", "-4.9999999"), ("5", "M-", "0,0000002", "4.9999998"),
                                 ("5", "M-", "8", "-3"), ("10^30", "M+", "1", "1000000000000000000000000000001"),
                                 ("1/3", "M+", "1/3", "0." + "6" * rm.PRECISIE), ("0-5", "M+", "0-0,0000001", "-5.0000001")):
    w.druk("MC")
    for _sum, _code in ((_in, "MS"), (_next, _key)):
        w.druk("C")
        toetsen(_sum)
        enter()
        w.druk(_code)
    if w.geheugen != Decimal(_right):
        _wrong.append((_in, _key, _next, str(w.geheugen)))
klopt(not _wrong, f"M+ and M− add the numbers themselves, however small ({_wrong})")
w.druk("MC")
w.druk("C")
toetsen("1/30000000")
enter()
w.druk("M+")
klopt(w.geheugen is not None and not w.geheugen_label.isHidden(), f"a very small answer goes into an empty memory with M+ ({w.geheugen})")
w.druk("MC")
w.druk("C")
w.geschiedenis[:] = _strip
w._hist_bij()
_menu = [a.text() for a in w.menu.actions()]
klopt(any("geheugen" in x for x in _menu) and any("Rekenstrook" in x for x in _menu) and any("Kopi" in x for x in _menu),
      f"the menu has memory, the strip and copy ({_menu})")

# Copy and paste.
toetsen("6*7")
enter()
QTest.keyClick(w, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
klopt(QApplication.clipboard().text() == "42", "Ctrl+C: the answer")
QApplication.clipboard().setText("1.000,5")
QTest.keyClick(w, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
klopt(w.groot.text() == "1.000,5", "Ctrl+V: a Dutch number")
w.druk("C")

# The strip.
klopt([s for s, _ in w.geschiedenis] == ["6 × 7", "√(9)", "1.246,5 + 1", "1.234,5 + 3 × 4"],
      f"the strip: newest first ({[s for s, _ in w.geschiedenis]})")
QTest.mouseClick(w.strook, Qt.MouseButton.LeftButton, pos=w.strook.rect().bottomLeft() + QPoint(10, -5))
klopt(w.groot.text() == "42" and w.klaar, "click the bottom line of the strip: go on with that answer")
# B468: the same with the keyboard, and the sum that you are at has a name for a screen reader.
w.activateWindow()
QTest.qWaitForWindowActive(w)
w.setFocus()
for _ in range(20):
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    if w.strook.hasFocus():
        break
klopt(w.strook.hasFocus(), "Tab goes to the strip")
_heard = [read_out(w.strook)]
_looks = [w.strook.grab().toImage()]
for _key in (Qt.Key.Key_Up,) * 4 + (Qt.Key.Key_Down, Qt.Key.Key_End, Qt.Key.Key_Home):
    QTest.keyClick(w.strook, _key)
    _heard.append(read_out(w.strook))
    _looks.append(w.strook.grab().toImage())
klopt(_heard == ["6 × 7 = 42", "√(9) = 3", "1.246,5 + 1 = 1.247,5", "1.234,5 + 3 × 4 = 1.246,5", "1.234,5 + 3 × 4 = 1.246,5",
                 "1.246,5 + 1 = 1.247,5", "6 × 7 = 42", "1.234,5 + 3 × 4 = 1.246,5"],
      f"Up and Down, Home and End go along the sums that you see ({_heard})")
_row = [next((i for i in range(4) if _p.pixelColor(0, int(_p.height() - (i + .5) * _p.devicePixelRatio() * rk.bugos_ui.px(w.strook.REGEL))).name()
              == rk.QColor(rk.K["accent"]).name()), None) for _p in _looks]
klopt(_row == [0, 1, 2, 3, 3, 2, 0, 3], f"with a ring around the one you are at, also at the faded top ({_row})")
QTest.keyClick(w.strook, Qt.Key.Key_Return)
klopt(w.groot.text() == "1.246,5" and w.klaar and w.hasFocus(), "Enter takes its answer, and the keyboard goes back to the sum")
w.strook.setFocus()
QTest.keyClicks(w.strook, "8")
QTest.keyClicks(QApplication.focusWidget(), "+1")
QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
klopt(w.groot.text() == "9" and w.hasFocus(), f"when you type while the strip has the keyboard, that goes to the sum ({w.groot.text()})")
del w.geschiedenis[0]
w.strook.gekozen.emit(3)
klopt(w.groot.text() == "1.246,5" and w.klaar, "an older sum: go on with its answer")
toetsen("*2")
enter()
klopt(w.groot.text() == "2.493", "and keep going")
QTest.keyClick(w, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
klopt(not w.strook.isVisible() and not rk.lees_instellingen()["strook"] and not w.a_strook.isChecked(),
      "Ctrl+H: strip hidden, remembered")
w.druk("C")
toetsen("2+2")
enter()
klopt(w.boven_regel.text() == "2 + 2", "without the strip the sum stays above the answer")
QTest.keyClick(w, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
klopt(w.strook.isVisible() and rk.lees_instellingen()["strook"], "Ctrl+H again: strip back")

# B611: = lets the screen reader say the answer, or what is wrong; what you type is no news.
_said, _real_announce = [], getattr(rk, "announce", None)
rk.announce = lambda widget, text: _said.append(text if widget is w.groot else None)
for _sum in ("12+3", "1000*1,5-2000", "7", "1/0", ""):
    w.druk("C")
    toetsen(_sum)
    _said.append("|")
    enter()
klopt(_said == ["|", "15", "|", "-500", "|", "7", "|", "Kan niet delen door nul", "|"], f"= says the answer ({_said})")
rk.announce = _real_announce
w.wis_geschiedenis()
klopt(not w.geschiedenis and not w.a_wis_strook.isEnabled(), "clear the strip")
klopt(w.strook.focusPolicy() == Qt.FocusPolicy.NoFocus and read_out(w.strook) == "Rekenstrook",
      f"an empty strip is no stop for Tab ({read_out(w.strook)})")

# Scientific.
w.soort.knoppen[1].click()
klopt(w.wet.isVisible() and w.graden.isVisible() and w.graden.nummer() == 0 and rk.lees_instellingen()["wetenschappelijk"],
      "scientific: extra keys, degrees, remembered")
w.druk("C")
for k in ("sin", "3", "0", ")", "+", "pi"):
    w.druk(k)
klopt(w.boven_regel.text() == "sin(30) + π" and w.groot.text() == "3,641592653589793",
      f"type sin(, then the number ({w.boven_regel.text()} {w.groot.text()})")
w.graden.knoppen[1].click()
klopt(not rk.lees_instellingen()["graden"] and w.groot.text().startswith("2,1"), "radians: a different answer at once")
w.graden.knoppen[0].click()
w.druk("C")
toetsen("2^8")
enter()
klopt(w.groot.text() == "256", "^ from the keyboard")
# B473: on most keyboards in Europe ^ is a dead key: it has no text, and waits for a letter that never comes here.
w.druk("C")
toetsen("5")
QTest.keyClick(w, Qt.Key.Key_Dead_Circumflex, Qt.KeyboardModifier.ShiftModifier)
toetsen("2")
klopt((w.boven_regel.text(), w.groot.text()) == ("5^2", "25"), f"^ as a dead key too ({w.boven_regel.text()} {w.groot.text()})")
w.druk("C")
w.druk("exp")
w.druk("2")
klopt(w.groot.text().startswith("7,389"), f"eˣ: e to the power of what you type ({w.groot.text()})")
w.soort.knoppen[0].click()
klopt(not w.wet.isVisible() and not rk.lees_instellingen()["wetenschappelijk"], "back to standard")
QTest.keyClick(w, Qt.Key.Key_Escape)
toetsen("s")
klopt(w.groot.text() == "0", "standard: 's' does nothing (no sin)")
w.close()

# B471: no key ever lies over another, however small the screen is and however large the scale and the letters are. In a
# window that is too low for the strip with earlier sums, the strip goes, and comes back when there is room again.
from PySide6.QtCore import QRect  # noqa: E402


def key_faults(v) -> list[tuple[str, str]]:
    keys = [(n, QRect(k.mapTo(v, QPoint(0, 0)), k.size())) for n, k in v.knoppen.items() if k.isVisible()]
    top = v.groot.mapTo(v, QPoint(0, v.groot.height())).y()
    return ([(a, b) for i, (a, ra) in enumerate(keys) for b, rb in keys[i + 1:] if ra.intersects(rb)]
            + [(a, "outside") for a, ra in keys if not v.rect().contains(ra) or ra.top() < top]
            + [(a, "tiny") for a, ra in keys if min(ra.width(), ra.height()) < 20])


_real_free, _real_scale = rk.bugos_ui.vrije_ruimte, rk.bugos_ui.SCHAAL
_bad, _strips, _sizes = [], [], []
for _name, _width, _height, _scale in (
        ("Full HD at 100 %", 1920, 1032, 1), ("Full HD at 150 %", 1280, 672, 1), ("the same, large letters", 1280, 672, 1.2),
        ("the smallest of Settings, largest letters", 1024, 652, 1.5), ("Full HD at 200 %", 960, 492, 1), ("the same, largest letters", 960, 492, 1.5)):
    rk.bugos_ui.vrije_ruimte = lambda screen=None, size=(_width, _height): QRect(0, 0, *size)
    rk.bugos_ui.SCHAAL = _scale
    for _science in (False, True):
        rk.bewaar_instellingen({**rk.STANDAARD, "wetenschappelijk": not _science})
        v = rk.Rekenmachine()
        rk.bugos_ui.pas_in_scherm(v)
        v.show()
        QTest.qWait(20)
        _sizes.append((v.width() / _scale, v.height() / _scale))
        v.soort.knoppen[int(_science)].click()
        QTest.qWait(20)
        _strips.append(v.strook.isVisible())
        for _what, _size in (("", v.size()), ("lowest", QSize(v.width(), 1)), ("narrowest", QSize(1, v.height())), ("smallest", QSize(1, 1))):
            v.resize(_size)
            QTest.qWait(20)
            if key_faults(v) or v.width() > _width or v.height() > _height:
                _bad.append((_name, "scientific" if _science else "standard", _what, v.width(), v.height(), key_faults(v)[:2]))
        v.close()
klopt(not _bad, f"every key stays whole and free, on every screen ({len(_bad)} not: {_bad[:4]})")
klopt(_strips == [True] * 4 + [False] * 8, f"the strip is there when it has room ({_strips})")
klopt(_sizes[:6] == [(580, 620), (360, 620)] * 2 + [(580, 632 / 1.2), (360, 632 / 1.2)], f"the window opens at its usual size, or as high as the screen ({_sizes[:6]})")

rk.bugos_ui.vrije_ruimte, rk.bugos_ui.SCHAAL = lambda screen=None: QRect(0, 0, 1280, 672), 1
rk.bewaar_instellingen(rk.STANDAARD)
v = rk.Rekenmachine()
v.show()
QTest.keyClicks(v, "2+2")
QTest.keyClick(v, Qt.Key.Key_Return)
_low = []
for _height in (620, 500, 620):
    v.resize(v.width(), _height)
    QTest.qWait(20)
    _low.append((v.strook.isVisible(), v.a_strook.isChecked(), v.boven_regel.text(), rk.lees_instellingen()["strook"]))
klopt(_low == [(True, True, "", True), (False, False, "2 + 2", True), (True, True, "", True)],
      f"a low window: no strip, so the sum stands above the answer; higher again: the strip is back ({_low})")
v.resize(v.width(), 500)
QTest.qWait(20)
QTest.keyClick(v, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
QTest.qWait(20)
klopt(v.strook.isVisible() and v.height() > 500 and not key_faults(v), f"Ctrl+H in a low window: it grows to show the strip ({v.height()})")
rk.bugos_ui.vrije_ruimte = lambda screen=None: QRect(0, 0, 960, 492)
v.setMinimumHeight(300)
v.resize(v.width(), 450)
QTest.qWait(20)
QTest.keyClick(v, Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
klopt(not v.strook.isVisible() and not v.a_strook.isEnabled() and rk.lees_instellingen()["strook"] and v.height() == 450,
      "a screen without room for the strip: it cannot be chosen, and your setting stays")
v.close()
rk.bugos_ui.vrije_ruimte, rk.bugos_ui.SCHAAL = _real_free, _real_scale

print()
print("Alles goed." if not fouten else f"{fouten} fout(en).")
sys.exit(1 if fouten else 0)
