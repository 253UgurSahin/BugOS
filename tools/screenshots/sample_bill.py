#!/usr/bin/env python3
"""A realistic example PDF for the screenshots: a two-page energy bill, A4, with real (vector) text.

The company, the customer, the address and every number are made up. Written with Qt's own PDF writer, so the
text stays sharp at every zoom level in the PDF reader, like a real bill from a real company.

    python3 tools/screenshots/sample_bill.py <file.pdf>
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)

FONTS = Path(__file__).resolve().parents[2] / "system_files" / "usr" / "share" / "fonts" / "bugos"

INK = QColor(24, 32, 38)
MUTED = QColor(96, 108, 116)
LINE = QColor(214, 221, 224)
BRAND = QColor(14, 116, 112)       # the made-up energy company's own teal (not BugOS red)
BRAND_SOFT = QColor(228, 242, 240)
ACCENT = QColor(240, 160, 40)

MONTHS = ["Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]
USAGE_KWH = [312, 334, 301, 268, 221, 188, 164, 158, 171, 207, 256, 289]

CHARGES = [  # description, detail, amount in euro
    ("Electricity, day rate", "196 kWh × €0.2840", 55.66),
    ("Electricity, night rate", "93 kWh × €0.2190", 20.37),
    ("Standing charge", "30 days × €0.3150", 9.45),
    ("Gas", "61 m³ × €1.1620", 70.88),
    ("Gas standing charge", "30 days × €0.2410", 7.23),
    ("Energy tax refund", "Your share for November", -38.42),
]
VAT_RATE = 0.21


class Page:
    """Drawing on one A4 page in millimetres, with the fonts and colours of the bill."""

    def __init__(self, painter: QPainter, family: str, dpmm: float):
        self.p, self.family, self.k = painter, family, dpmm

    def pt(self, x: float, y: float) -> QPointF:
        return QPointF(x * self.k, y * self.k)

    def rect(self, x: float, y: float, w: float, h: float) -> QRectF:
        return QRectF(x * self.k, y * self.k, w * self.k, h * self.k)

    def font(self, size: float, weight: QFont.Weight = QFont.Weight.Normal) -> None:
        f = QFont(self.family)
        f.setPointSizeF(size)
        f.setWeight(weight)
        self.p.setFont(f)

    def text(self, x: float, y: float, s: str, size: float = 9, colour: QColor = INK,
             weight: QFont.Weight = QFont.Weight.Normal, align: str = "left", width: float = 0) -> None:
        """Text with its baseline at y. align right or centre needs a width."""
        self.font(size, weight)
        self.p.setPen(colour)
        if align == "left":
            self.p.drawText(self.pt(x, y), s)
            return
        flag = Qt.AlignmentFlag.AlignRight if align == "right" else Qt.AlignmentFlag.AlignHCenter
        self.p.drawText(self.rect(x, y - size * 0.45, width, size * 0.6),
                        flag | Qt.AlignmentFlag.AlignVCenter, s)

    def para(self, x: float, y: float, w: float, h: float, s: str, size: float = 8.5,
             colour: QColor = MUTED) -> None:
        self.font(size)
        self.p.setPen(colour)
        self.p.drawText(self.rect(x, y, w, h), Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft, s)

    def box(self, x: float, y: float, w: float, h: float, fill: QColor | None = None,
            stroke: QColor | None = None, radius: float = 0) -> None:
        self.p.setPen(QPen(stroke, 0.3 * self.k) if stroke else Qt.PenStyle.NoPen)
        self.p.setBrush(QBrush(fill) if fill else Qt.BrushStyle.NoBrush)
        self.p.drawRoundedRect(self.rect(x, y, w, h), radius * self.k, radius * self.k)

    def hline(self, x: float, y: float, w: float, colour: QColor = LINE, width: float = 0.3) -> None:
        self.p.setPen(QPen(colour, width * self.k))
        self.p.drawLine(self.pt(x, y), self.pt(x + w, y))

    def logo(self, x: float, y: float) -> None:
        """A made-up mark: a drop with a small spark, then the name."""
        k = self.k
        path = QPainterPath()
        path.moveTo((x + 5) * k, y * k)
        path.cubicTo((x + 5) * k, y * k, (x + 10) * k, (y + 6) * k, (x + 10) * k, (y + 9) * k)
        path.cubicTo((x + 10) * k, (y + 12) * k, (x + 7.8) * k, (y + 14) * k, (x + 5) * k, (y + 14) * k)
        path.cubicTo((x + 2.2) * k, (y + 14) * k, x * k, (y + 12) * k, x * k, (y + 9) * k)
        path.cubicTo(x * k, (y + 6) * k, (x + 5) * k, y * k, (x + 5) * k, y * k)
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(BRAND)
        self.p.drawPath(path)
        spark = QPainterPath()
        spark.moveTo((x + 5.6) * k, (y + 5.5) * k)
        spark.lineTo((x + 3.4) * k, (y + 9.6) * k)
        spark.lineTo((x + 5.2) * k, (y + 9.6) * k)
        spark.lineTo((x + 4.4) * k, (y + 12.4) * k)
        spark.lineTo((x + 6.8) * k, (y + 8.2) * k)
        spark.lineTo((x + 5) * k, (y + 8.2) * k)
        spark.closeSubpath()
        self.p.setBrush(QColor("white"))
        self.p.drawPath(spark)
        self.text(x + 13, y + 7.4, "Northfield", 15, INK, QFont.Weight.Bold)
        self.text(x + 13, y + 12.6, "ENERGY", 7, BRAND, QFont.Weight.DemiBold)

    def footer(self, number: int) -> None:
        self.hline(18, 280, 174)
        self.text(18, 285, "Northfield Energy Ltd · 2 Harbour Street, Port Elm · Company no. 0482 1157 · "
                  "VAT no. NF 7731 0042 B01", 6.5, MUTED)
        self.text(152, 285, f"Page {number} of 2", 6.5, MUTED, align="right", width=40)


def euro(v: float) -> str:
    return ("−" if v < 0 else "") + f"€{abs(v):,.2f}"


def page_one(pg: Page) -> None:
    bold, semi = QFont.Weight.Bold, QFont.Weight.DemiBold
    pg.logo(18, 16)
    for i, s in enumerate(["Northfield Energy", "PO Box 4410", "Port Elm PE1 9QA", "",
                           "help@northfield-energy.example", "0800 041 2290 · Mon–Fri 8:00–20:00"]):
        pg.text(132, 20 + i * 4.2, s, 7.5, MUTED if i else INK, semi if i == 0 else QFont.Weight.Normal,
                align="right", width=60)

    for i, s in enumerate(["Alex Morgan", "14 Willow Lane", "Riverton RV2 7LP"]):
        pg.text(18, 52 + i * 5, s, 10, INK)

    pg.text(18, 82, "Your energy bill", 24, INK, bold)
    meta = [("Bill date", "3 December 2026"), ("Account number", "4471 0928 31"),
            ("Bill period", "1 – 30 November 2026"), ("Bill number", "NF-2026-118204")]
    for i, (k, v) in enumerate(meta):
        x = 18 + i * 44
        pg.text(x, 92, k, 7.5, MUTED)
        pg.text(x, 97, v, 9, INK, semi)

    pg.box(18, 106, 174, 34, BRAND_SOFT, radius=3)
    pg.text(26, 117, "Amount due", 9, BRAND, semi)
    total = sum(c[2] for c in CHARGES)
    total_vat = round(total * (1 + VAT_RATE), 2)
    pg.text(26, 131, euro(total_vat), 26, INK, bold)
    pg.para(104, 112, 82, 24, "We will collect this by Direct Debit on or just after 15 December 2026 from "
            "your account ending 0271. You don't need to do anything.", 8.5, INK)

    pg.text(18, 152, "What you used this year", 12, INK, bold)
    pg.text(112, 152, "Electricity, kWh per month", 7.5, MUTED, align="right", width=80)
    base, top, x0, bw, gap, scale = 190, 157, 22, 10.2, 3.9, 400
    for kwh in (0, 100, 200, 300, 400):
        y = base - (base - top) * kwh / scale
        pg.hline(18, y, 174, LINE if kwh else QColor(160, 170, 175), 0.2)
        pg.text(6, y + 1.2, str(kwh), 6.5, MUTED, align="right", width=11)
    for i, (m, v) in enumerate(zip(MONTHS, USAGE_KWH, strict=True)):
        h = (base - top) * v / scale
        x = x0 + i * (bw + gap)
        pg.box(x, base - h, bw, h, BRAND if i == len(MONTHS) - 1 else QColor(160, 205, 200), radius=1)
        pg.text(x - 2, base + 5, m, 6.5, INK if i == len(MONTHS) - 1 else MUTED, align="centre", width=bw + 4)
    pg.text(22, 202, "289 kWh in November: 13% more than in October, and 7% less than November last year.",
            8, MUTED)

    pg.text(18, 216, "Your charges", 12, INK, bold)
    y = 224
    for name, detail, amount in CHARGES:
        pg.text(18, y, name, 9, INK)
        pg.text(88, y, detail, 8.5, MUTED)
        pg.text(152, y, euro(amount), 9, INK, align="right", width=40)
        pg.hline(18, y + 2.6, 174)
        y += 7
    pg.text(18, y, "VAT at 21%", 9, INK)
    pg.text(152, y, euro(total_vat - total), 9, INK, align="right", width=40)
    pg.hline(18, y + 2.6, 174, INK, 0.4)
    y += 8
    pg.text(18, y, "Total for this period", 10, INK, bold)
    pg.text(142, y, euro(total_vat), 10, INK, bold, align="right", width=50)
    pg.footer(1)


def page_two(pg: Page) -> None:
    bold, semi = QFont.Weight.Bold, QFont.Weight.DemiBold
    pg.logo(18, 16)
    pg.text(192, 25, "Account 4471 0928 31 · Bill NF-2026-118204", 7.5, MUTED, align="right", width=100)

    pg.text(18, 50, "How we worked out your bill", 16, INK, bold)
    pg.para(18, 55, 174, 14, "We use the meter readings below. A reading marked 'Actual' is one you or your "
            "smart meter sent us; 'Estimated' means we had no reading and used your usual pattern.")

    heads = ["Meter", "Previous reading", "Latest reading", "Used", "Type"]
    xs = [18, 62, 102, 142, 168]
    for h, x in zip(heads, xs, strict=True):
        pg.text(x, 78, h, 7.5, MUTED, semi)
    pg.hline(18, 80.5, 174, INK, 0.4)
    rows = [("Electricity, day", "18 204 (1 Nov)", "18 400 (30 Nov)", "196 kWh", "Actual"),
            ("Electricity, night", "7 911 (1 Nov)", "8 004 (30 Nov)", "93 kWh", "Actual"),
            ("Gas", "5 402.6 (1 Nov)", "5 463.6 (30 Nov)", "61 m³", "Actual")]
    y = 87
    for r in rows:
        for s, x in zip(r, xs, strict=True):
            pg.text(x, y, s, 9, INK)
        pg.hline(18, y + 2.6, 174)
        y += 7

    pg.box(18, 116, 84, 52, BRAND_SOFT, radius=3)
    pg.text(24, 126, "Your plan", 11, INK, bold)
    for i, (k, v) in enumerate([("Tariff", "Northfield Steady 2026"), ("Ends", "31 August 2027"),
                                ("Exit fee", "None"), ("Payment", "Direct Debit, monthly")]):
        pg.text(24, 135 + i * 7.5, k, 8, MUTED)
        pg.text(52, 135 + i * 7.5, v, 8.5, INK, semi)

    pg.box(108, 116, 84, 52, None, LINE, radius=3)
    pg.p.setPen(Qt.PenStyle.NoPen)
    pg.p.setBrush(ACCENT)
    pg.p.drawEllipse(pg.rect(114, 121.5, 5, 5))
    pg.text(122, 126, "Three ways to save this winter", 9.5, INK, bold)
    pg.para(114, 131, 74, 34, "• Wash at 30 °C: about €40 a year.\n• Turn the heating down by one degree: up "
            "to €110 a year.\n• Switch off standby at night: about €55 a year.", 8.5, INK)

    pg.text(18, 184, "Questions about your bill?", 12, INK, bold)
    pg.para(18, 189, 84, 30, "Most answers are in your online account. Or call us free on 0800 041 2290, "
            "Monday to Friday from 8:00 to 20:00.")
    pg.text(108, 184, "Can't pay the full amount?", 12, INK, bold)
    pg.para(108, 189, 84, 30, "Tell us early. We can spread the cost, and there is help from the Winter "
            "Support Fund for households that need it.")

    pg.box(18, 222, 174, 28, None, LINE, radius=3)
    pg.text(24, 232, "Moving house?", 10, INK, bold)
    pg.para(24, 235, 120, 14, "Let us know at least two days before you move, with a meter reading on the day. "
            "We'll send your final bill within two weeks.", 8.5, MUTED)
    pg.box(152, 231, 34, 10, BRAND, radius=2)
    pg.text(152, 237.4, "Tell us online", 8, QColor("white"), semi, align="centre", width=34)
    pg.footer(2)


def make(out: Path) -> Path:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (fonts need an app)
    fid = QFontDatabase.addApplicationFont(str(FONTS / "InterVariable.ttf"))
    family = QFontDatabase.applicationFontFamilies(fid)[0] if fid >= 0 else "Sans Serif"
    writer = QPdfWriter(str(out))
    writer.setResolution(300)
    writer.setTitle("Your energy bill, November 2026")
    writer.setCreator("Northfield Energy")
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                     QMarginsF(0, 0, 0, 0)))
    painter = QPainter(writer)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pg = Page(painter, family, 300 / 25.4)
    page_one(pg)
    writer.newPage()
    page_two(pg)
    painter.end()
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    print("bill:", make(Path(sys.argv[1])))
