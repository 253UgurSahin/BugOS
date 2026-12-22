// decoration-test: the painting and the rules of the BugOS window decoration, without KWin.
// Build with -DBUGOS_TESTS=ON, run with QT_QPA_PLATFORM=offscreen ./decoration-test
#include "bugos_tokens.h"
#include "ownbar.h"
#include "painter.h"
#include "palette.h"

#include <QFontDatabase>
#include <QDir>
#include <QGuiApplication>
#include <QPainter>
#include <QTest>

#include <algorithm>
#include <cmath>

using namespace BugOS;

namespace
{

QColor at(const QImage &img, qreal x, qreal y)
{
    const qreal s = img.devicePixelRatio();
    return img.pixelColor(int(x * s), int(y * s));
}

bool near(const QColor &a, const QColor &b, int tolerance = 2)
{
    return std::abs(a.red() - b.red()) <= tolerance && std::abs(a.green() - b.green()) <= tolerance && std::abs(a.blue() - b.blue()) <= tolerance;
}

// The bar of the canvas' 'other app' (558 px wide), with its buttons in the given states.
QImage bar(const Tokens::ColourSet &set, qreal scale, bool active, int hovered = -1, int pressed = -1)
{
    const Colours c = coloursFor(set);
    const qreal width = 558;
    const BarLayout l = layoutBar(width, 3, true);
    BarLook look;
    look.size = QSizeF(width, Tokens::BarHeight);
    look.active = active;
    look.caption = QStringLiteral("Downloads");
    look.titleRect = l.titleRect;
    QFont font(QStringLiteral("Inter"));
    font.setPointSizeF(Tokens::TitleFontPoints);   // the default [WM] activeFont (build_files/style.sh)
    font.setWeight(QFont::Medium);
    const Tokens::Glyph *glyphs[] = {&Tokens::GlyphMinimize, &Tokens::GlyphMaximize, &Tokens::GlyphClose};
    for (int i = 0; i < 3; ++i) {
        ButtonLook b;
        b.glyph = glyphs[i];
        b.rect = l.buttons[i];
        b.close = i == 2;
        b.hovered = i == hovered;
        b.pressed = i == pressed;
        look.buttons << b;
    }
    QImage img((QSizeF(width, Tokens::BarHeight) * scale).toSize(), QImage::Format_ARGB32_Premultiplied);
    img.setDevicePixelRatio(scale);
    img.fill(Qt::magenta);
    QPainter p(&img);
    look.font = titleFont(font, &img);
    paintBar(p, look, c);
    p.end();
    return img;
}

// Device pixels of one row that differ from the background, from x0 to x1 (device pixels).
QList<int> inkColumns(const QImage &img, int row, int x0, int x1, const QColor &background)
{
    QList<int> columns;
    for (int x = x0; x < x1; ++x) {
        if (!near(img.pixelColor(x, row), background, 8)) {
            columns << x;
        }
    }
    return columns;
}

} // namespace

class DecorationTest : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void initTestCase()
    {
        for (const QString &font : QDir(QStringLiteral(BUGOS_FONTS)).entryList({QStringLiteral("*.ttf")})) {
            QFontDatabase::addApplicationFont(QStringLiteral(BUGOS_FONTS "/") + font);
        }
    }

    // The canvas, step 2, 'other app': icon at 14, 11; title from 40; buttons 32 x 26 at 436, 478 and 520.
    void layoutFollowsTheCanvas()
    {
        const BarLayout l = layoutBar(558, 3, true);
        QCOMPARE(l.iconRect, QRectF(14, 11, 16, 16));
        QCOMPARE(l.titleRect.left(), 40.0);
        QCOMPARE(l.buttons.size(), 3);
        QCOMPARE(l.buttons[0], QRectF(436, 6, 32, 26));
        QCOMPARE(l.buttons[1], QRectF(478, 6, 32, 26));
        QCOMPARE(l.buttons[2], QRectF(520, 6, 32, 26));
        QCOMPARE(l.titleRect.right(), 426.0);
        // No icon: the title starts where the canvas puts it for a title-only bar.
        QCOMPARE(layoutBar(558, 3, false).titleRect.left(), Tokens::PadLeftTitleOnly);
    }

    void colours_data()
    {
        QTest::addColumn<int>("set");
        QTest::addColumn<qreal>("scale");
        for (int set = 0; set < int(std::size(Tokens::Themes)); ++set) {
            for (qreal scale : {1.0, 1.25, 1.5, 2.0}) {
                QTest::addRow("%s@%.2f", Tokens::Themes[set]->scheme, scale) << set << scale;
            }
        }
    }

    // Every colour is a token of the theme: the bar, the hairline, the glyphs, hover, pressed and close.
    void colours()
    {
        QFETCH(int, set);
        QFETCH(qreal, scale);
        const Tokens::ColourSet &s = *Tokens::Themes[set];
        const BarLayout l = layoutBar(558, 3, true);
        const QImage rest = bar(s, scale, true);
        QVERIFY(near(at(rest, 300, 4), rgb(s.achter)));
        // The hairline: the last row of device pixels, one row thick up to 175 % (rounded down: crisp, and closer
        // to the weight of the canvas' 1 px line than two rows at 150 %), two at 200 %.
        const int last = rest.height() - 1;
        const int thick = int(std::max<qreal>(1, std::floor(scale)));
        QCOMPARE(qreal(thick), edgePixels(scale));
        QVERIFY(near(rest.pixelColor(int(300 * scale), last), rgb(s.rand)));
        QVERIFY(near(rest.pixelColor(int(300 * scale), last - thick + 1), rgb(s.rand)));
        QVERIFY(near(rest.pixelColor(int(300 * scale), last - thick), rgb(s.achter)));
        // The minimize line, in the middle: the glyph colour exactly (it lies on whole device pixels).
        QVERIFY2(near(at(rest, l.buttons[0].center().x(), l.buttons[0].center().y()), rgb(s.tekst2), 3), qPrintable(at(rest, l.buttons[0].center().x(), l.buttons[0].center().y()).name()));
        // No button background at rest.
        QVERIFY(near(at(rest, l.buttons[0].left() + 3, l.buttons[0].top() + 3), rgb(s.achter)));

        const QImage hover = bar(s, scale, true, 0);
        QVERIFY(near(at(hover, l.buttons[0].left() + 3, l.buttons[0].top() + 3), rgb(s.knop_hover)));
        QVERIFY(near(at(hover, l.buttons[0].center().x(), l.buttons[0].center().y()), rgb(s.tekst), 3));
        const QImage pressed = bar(s, scale, true, -1, 0);
        QVERIFY(near(at(pressed, l.buttons[0].left() + 3, l.buttons[0].top() + 3), rgb(s.knop_druk)));
        const QImage close = bar(s, scale, true, 2);
        QVERIFY(near(at(close, l.buttons[2].left() + 3, l.buttons[2].top() + 3), rgb(s.knop_hoofd)));
        const QImage closePressed = bar(s, scale, true, -1, 2);
        QVERIFY(near(at(closePressed, l.buttons[2].left() + 3, l.buttons[2].top() + 3), rgb(s.knop_hoofd_druk)));
        // The button corners are round (radius 6): the very corner pixel is still the bar.
        QVERIFY(near(at(close, l.buttons[2].left() + 0.4, l.buttons[2].top() + 0.4), rgb(s.achter), 40));

        // An inactive window: the glyphs dim to tekst3.
        const QImage inactive = bar(s, scale, false);
        QVERIFY(near(at(inactive, l.buttons[0].center().x(), l.buttons[0].center().y()), rgb(s.tekst3), 3));
    }

    // The rounded top corners: outside the radius nothing is painted.
    void roundCorners()
    {
        const QImage img = bar(Tokens::Light, 1, true);
        QCOMPARE(img.pixelColor(0, 0), QColor(Qt::magenta));
        QCOMPARE(img.pixelColor(557, 0), QColor(Qt::magenta));
        QVERIFY(near(img.pixelColor(10, 0), rgb(Tokens::Light.achter)));
        QVERIFY(near(img.pixelColor(0, 12), rgb(Tokens::Light.achter)));
    }

    void crispGlyphs_data()
    {
        QTest::addColumn<qreal>("scale");
        QTest::addColumn<int>("line");
        QTest::newRow("100%") << 1.0 << 2;
        QTest::newRow("125%") << 1.25 << 2;
        QTest::newRow("150%") << 1.5 << 2;
        QTest::newRow("175%") << 1.75 << 3;
        QTest::newRow("200%") << 2.0 << 3;
    }

    // The glyph lines are whole device pixels thick (1.6 px rounded) and fully covered: crisp, also at 125 %/150 %.
    void crispGlyphs()
    {
        QFETCH(qreal, scale);
        QFETCH(int, line);
        QCOMPARE(glyphLinePixels(scale), qreal(line));
        const Tokens::ColourSet &s = Tokens::Light;
        const BarLayout l = layoutBar(558, 3, true);
        const QImage img = bar(s, scale, true);
        // The minimize line: a column through its middle has exactly `line` pixels of full glyph colour.
        const int x = int(l.buttons[0].center().x() * scale);
        int full = 0;
        int partial = 0;
        for (int y = int(l.buttons[0].top() * scale); y < int(l.buttons[0].bottom() * scale); ++y) {
            const QColor c = img.pixelColor(x, y);
            if (near(c, rgb(s.tekst2), 3)) {
                ++full;
            } else if (!near(c, rgb(s.achter), 3)) {
                ++partial;
            }
        }
        QCOMPARE(full, line);
        QCOMPARE(partial, 0);
        // The maximize square: its left and right sides are equally thick and the square is centred in the button.
        const QRectF b = l.buttons[1];
        const int row = int(b.center().y() * scale);
        const QList<int> ink = inkColumns(img, row, int(b.left() * scale), int(b.right() * scale), rgb(s.achter));
        QVERIFY(ink.size() == 2 * line);
        QCOMPARE(ink[line - 1] - ink[0], line - 1);
        const qreal middle = (ink.first() + ink.last() + 1) / 2.0;
        // Centred in the button as it lies on the pixel grid, within half a device pixel.
        const qreal buttonMiddle = (std::round(b.left() * scale) + std::round(b.right() * scale)) / 2;
        QVERIFY2(std::abs(middle - buttonMiddle) <= 0.5, qPrintable(QStringLiteral("%1 vs %2").arg(middle).arg(buttonMiddle)));
        // The width of the square is a whole number of pixels and the same as its height (it is a square).
        const int column = int(b.center().x() * scale);
        QList<int> inkY;
        for (int y = int(b.top() * scale); y < int(b.bottom() * scale); ++y) {
            if (!near(img.pixelColor(column, y), rgb(s.achter), 8)) {
                inkY << y;
            }
        }
        QCOMPARE(inkY.size(), 2 * line);
        QCOMPARE(inkY.last() - inkY.first(), ink.last() - ink.first());
    }

    void restoreGlyphStaysTwoShapes_data()
    {
        QTest::addColumn<qreal>("scale");
        for (qreal scale : {1.0, 1.25, 1.5, 1.75, 2.0}) {
            QTest::addRow("%d%%", int(std::lround(scale * 100))) << scale;
        }
    }

    // The restore glyph (every maximized window shows it): the front window and the stroke of the one behind it must
    // stay two shapes. Between them, along the column through the top edges, the row through the right edges and the
    // diagonal between the two top-right corners, there is at least one device pixel of plain background.
    void restoreGlyphStaysTwoShapes()
    {
        QFETCH(qreal, scale);
        const Tokens::ColourSet &s = Tokens::Light;
        const BarLayout l = layoutBar(558, 3, true);
        const QRectF button = l.buttons[1];
        QImage img((QSizeF(558, Tokens::BarHeight) * scale).toSize(), QImage::Format_ARGB32_Premultiplied);
        img.setDevicePixelRatio(scale);
        img.fill(rgb(s.achter));
        QPainter p(&img);
        ButtonLook b;
        b.glyph = &Tokens::GlyphRestore;
        b.rect = button;
        paintButton(p, b, coloursFor(s), true);
        p.end();

        // The glyph box as paintButton lays it out (in device pixels); grid points are mapped linearly, which is
        // within half a pixel of where the snapping puts them: enough, as each probe starts and ends on a stroke.
        const QRectF r = QRectF(std::round(button.left() * scale), std::round(button.top() * scale), std::round(button.right() * scale) - std::round(button.left() * scale),
                                std::round(button.bottom() * scale) - std::round(button.top() * scale));
        const QPointF origin = r.center() - QPointF(Tokens::GlyphSize, Tokens::GlyphSize) * scale / 2;
        const qreal unit = Tokens::GlyphSize * scale / 24;
        auto grid = [&](qreal x, qreal y) {
            return origin + QPointF(x, y) * unit;
        };
        const QColor bg = rgb(s.achter);
        const QColor ink = rgb(s.tekst2);
        auto coverage = [&](const QPointF &d) {
            const QColor c = img.pixelColor(int(std::floor(d.x())), int(std::floor(d.y())));
            return (bg.redF() - c.redF()) / (bg.redF() - ink.redF());
        };
        // From a point on the front window to a point on the back stroke: ink, then a clear pixel, then ink again.
        auto separated = [&](const QPointF &from, const QPointF &to, const char *what) {
            const QPointF a = grid(from.x(), from.y());
            const QPointF z = grid(to.x(), to.y());
            const int steps = int(std::ceil(QLineF(a, z).length() * 8));
            QList<qreal> cover;
            for (int i = 0; i <= steps; ++i) {
                cover << coverage(a + (z - a) * (qreal(i) / steps));
            }
            const qsizetype first = std::find_if(cover.begin(), cover.end(), [](qreal v) { return v > 0.75; }) - cover.begin();
            const qsizetype last = cover.size() - 1 - (std::find_if(cover.rbegin(), cover.rend(), [](qreal v) { return v > 0.75; }) - cover.rbegin());
            qreal lowest = 1;
            for (qsizetype i = first; i <= last && i < cover.size(); ++i) {
                lowest = std::min(lowest, cover[i]);
            }
            QVERIFY2(first < last, qPrintable(QStringLiteral("%1: both strokes are drawn").arg(QLatin1String(what))));
            QVERIFY2(lowest <= 0.1, qPrintable(QStringLiteral("%1 at %2x: no clear pixel between the two windows (darkest gap %3)")
                                                   .arg(QLatin1String(what)).arg(scale).arg(lowest)));
        };
        // Each probe starts inside the front window and ends outside the glyph, so its first ink is the front window
        // and its last ink the back stroke.
        separated({11, 13}, {11, 2.5}, "the column through the two top edges");
        separated({11, 13}, {21.5, 13}, "the row through the two right edges");
        separated({11, 13}, {20.5, 3.5}, "the diagonal through the two top-right corners");
    }

    // The title: Inter at 12.5 px for the default font size, proportionally larger with Settings > Large text.
    void titleFontSize()
    {
        QImage img(10, 10, QImage::Format_ARGB32_Premultiplied);
        QFont wm(QStringLiteral("Inter"));
        // The default [WM] activeFont (build_files/style.sh, 9.375 pt) gives the title of the design, 12.5 px; Large
        // letters (bugos_config_zien: 1.2 times, 11.25 pt) give 15 px.
        wm.setPointSizeF(Tokens::TitleFontPoints);
        wm.setWeight(QFont::Medium);
        const QFont f = titleFont(wm, &img);
        QCOMPARE(f.pointSizeF() * img.logicalDpiY() / 72.0, Tokens::TitlePx);
        QCOMPARE(f.weight(), QFont::Medium);
        wm.setPointSizeF(Tokens::TitleFontPoints * 1.2);
        QCOMPARE(titleFont(wm, &img).pointSizeF() * img.logicalDpiY() / 72.0, 15.0);
    }

    void tokenSets()
    {
        QCOMPARE(tokenSetFor(rgb(Tokens::Light.achter)).scheme, "BugOSLight");
        QCOMPARE(tokenSetFor(rgb(Tokens::Dark.achter)).scheme, "BugOSDark");
        QCOMPARE(tokenSetFor(rgb(Tokens::Black.achter)).scheme, "BugOSBlack");
        // Another scheme: by brightness; the bar and title keep that scheme's own colours.
        QCOMPARE(tokenSetFor(QColor(0xEF, 0xF0, 0xF1)).scheme, "BugOSLight");
        QCOMPARE(tokenSetFor(QColor(0x2A, 0x2E, 0x32)).scheme, "BugOSDark");
        const Colours c = coloursForScheme(QColor(0x2A, 0x2E, 0x32), QColor(0xFC, 0xFC, 0xFC));
        QCOMPARE(c.scheme, nullptr);
        QCOMPARE(c.bar, QColor(0x2A, 0x2E, 0x32));
        QCOMPARE(c.title, QColor(0xFC, 0xFC, 0xFC));
        QCOMPARE(c.close, rgb(Tokens::Dark.knop_hoofd));
        // Hover, pressed and the hairline stand out on that scheme's bar (the BugOS ones would vanish: the dark
        // knop_hover #2C2D32 on Breeze Dark's #2A2E32, the light knop_druk #DDD8D8 on Breeze Light's #DEE0E2).
        auto apart = [](const QColor &a, const QColor &b) {
            return std::max({std::abs(a.red() - b.red()), std::abs(a.green() - b.green()), std::abs(a.blue() - b.blue())});
        };
        const QList<std::pair<QColor, QColor>> others = {{QColor(0x2A, 0x2E, 0x32), QColor(0xFC, 0xFC, 0xFC)},  // Breeze Dark
                                                         {QColor(0xDE, 0xE0, 0xE2), QColor(0x23, 0x26, 0x29)},  // Breeze Light
                                                         {QColor(0x31, 0x36, 0x3B), QColor(0xEF, 0xF0, 0xF1)}}; // Breeze Dark, older
        for (const auto &[barColour, fg] : others) {
            const Colours o = coloursForScheme(barColour, fg);
            QVERIFY2(apart(o.hover, o.bar) >= 12, qPrintable(o.hover.name() + QStringLiteral(" on ") + o.bar.name()));
            QVERIFY2(apart(o.pressed, o.hover) >= 8, qPrintable(o.pressed.name() + QStringLiteral(" after ") + o.hover.name()));
            QVERIFY2(apart(o.hairline, o.bar) >= 10, qPrintable(o.hairline.name() + QStringLiteral(" under ") + o.bar.name()));
        }
        // The BugOS schemes: exactly the tokens.
        QCOMPARE(coloursForScheme(rgb(Tokens::Black.achter), rgb(Tokens::Black.tekst)), coloursFor(Tokens::Black));
        QCOMPARE(coloursFor(Tokens::Black).outline, rgb(Tokens::Black.outline));
    }

    // The contrast themes promise 7:1 for everything you read. The bar and the active title came from the theme, but the titles of the
    // other windows and the window buttons were the grey of light or dark: 3.8:1 in Dusk (B344).
    void contrastThemes()
    {
        auto contrast = [](const QColor &a, const QColor &b) {
            auto light = [](const QColor &c) {
                auto lin = [](qreal v) { return v <= 0.04045 ? v / 12.92 : std::pow((v + 0.055) / 1.055, 2.4); };
                return 0.2126 * lin(c.redF()) + 0.7152 * lin(c.greenF()) + 0.0722 * lin(c.blueF()) + 0.05;
            };
            return std::max(light(a), light(b)) / std::min(light(a), light(b));
        };
        // What KWin gives for [Colors:Header] of these colour schemes.
        const QList<std::tuple<const char *, QColor, QColor>> themes = {{"BugOSContrastAquatic", rgb(0x202020), rgb(0xFFFFFF)},
                                                                        {"BugOSContrastDesert", rgb(0xFFFAEF), rgb(0x3D3D3D)},
                                                                        {"BugOSContrastDusk", rgb(0x2D3236), rgb(0xFFFFFF)},
                                                                        {"BugOSContrastNightSky", rgb(0x000000), rgb(0xFFFFFF)}};
        for (const auto &[name, barColour, title] : themes) {
            const Colours c = coloursForScheme(barColour, title);
            QCOMPARE(c.bar, barColour);
            QCOMPARE(c.title, title);
            const QList<std::tuple<const char *, QColor, QColor>> pairs = {
                {"title of another window", c.titleInactive, c.bar}, {"window button", c.glyph, c.bar}, {"window button of another window", c.glyphInactive, c.bar},
                {"window button under the mouse", c.glyphStrong, c.hover}, {"window button pressed", c.glyphStrong, c.pressed},
                {"close under the mouse", c.closeGlyph, c.close}, {"close pressed", c.closeGlyph, c.closePressed}, {"line around the window", c.outline, c.bar}};
            for (const auto &[what, front, back] : pairs)
                QVERIFY2(contrast(front, back) >= 7, qPrintable(QStringLiteral("%1, %2: %3 on %4 is %5:1").arg(QLatin1String(name), QLatin1String(what), front.name(), back.name()).arg(contrast(front, back), 0, 'f', 1)));
            QCOMPARE(QByteArray(c.scheme), QByteArray(name));
        }
        // Night sky has the window colour of true black, and so may a colour scheme of someone else: the title tells them apart.
        QCOMPARE(QByteArray(coloursForScheme(rgb(0x000000), rgb(Tokens::Black.tekst)).scheme), QByteArray("BugOSBlack"));
        const Colours other = coloursForScheme(rgb(0x000000), rgb(0x00FF00));
        QCOMPARE(other.scheme, nullptr);
        QCOMPARE(other.title, rgb(0x00FF00));
        QCOMPARE(other.close, rgb(Tokens::Black.knop_hoofd));
        // A dark scheme that happens to have the window colour of Aquatic does not get its bright blue close button.
        QCOMPARE(coloursForScheme(rgb(0x202020), rgb(0xE0E0E0)).close, rgb(Tokens::Dark.knop_hoofd));
    }

    void ownTitleBarList()
    {
        const QSet<QString> ids = OwnBarList::parse("# BugOS apps\nbugos-files\nbugos-help.desktop  # comment\n\n  \nnot an id\n");
        QCOMPARE(ids, (QSet<QString>{QStringLiteral("bugos-files"), QStringLiteral("bugos-help")}));
        QCOMPARE(OwnBarList::appId(QStringLiteral("bugos-files bugos-files")), QStringLiteral("bugos-files"));
        QCOMPARE(OwnBarList::appId(QStringLiteral("dolphin org.kde.dolphin")), QStringLiteral("org.kde.dolphin"));
        QCOMPARE(OwnBarList::appId(QStringLiteral("solo")), QStringLiteral("solo"));
        OwnBarList list;
        list.setIds(ids);
        QVERIFY(list.ownsBar(QStringLiteral("bugos-files bugos-files"), false));
        QVERIFY(!list.ownsBar(QStringLiteral("bugos-files bugos-files"), true)); // its dialogs keep KWin's bar
        QVERIFY(!list.ownsBar(QStringLiteral("dolphin org.kde.dolphin"), false));
        QVERIFY(!list.ownsBar(QString(), false));
        // BugOS apps (no line under KWin's bar) and other apps (a line).
        QVERIFY(OwnBarList::isBugOSApp(QStringLiteral("bugos-task-manager bugos-task-manager")));
        QVERIFY(OwnBarList::isBugOSApp(QStringLiteral("python3 bugos-rekenmachine")));
        QVERIFY(!OwnBarList::isBugOSApp(QStringLiteral("dolphin org.kde.dolphin")));
        QVERIFY(!OwnBarList::isBugOSApp(QStringLiteral("bugos-files org.kde.kate")));
        QVERIFY(!OwnBarList::isBugOSApp(QString()));
        // A missing list: every window gets a bar.
        qputenv("BUGOS_OWN_TITLE_BAR_LIST", "/nonexistent/own-title-bar");
        OwnBarList missing;
        missing.reload();
        QVERIFY(!missing.ownsBar(QStringLiteral("bugos-files bugos-files"), false));
        qunsetenv("BUGOS_OWN_TITLE_BAR_LIST");
    }

    void frame()
    {
        // Floating, with a bar: four round corners, the content round only at the bottom, outline and shadow.
        FrameRules f = frameRules(9, false, {}, true, false);
        QCOMPARE(f.window, (Corners{9, 9, 9, 9}));
        QCOMPARE(f.clip, (Corners{0, 0, 9, 9}));
        QVERIFY(f.outline && f.shadow);
        // An app with its own bar: the content is round at the top too.
        QCOMPARE(frameRules(9, false, {}, false, false).clip, (Corners{9, 9, 9, 9}));
        // Maximized: square, no outline, no shadow.
        f = frameRules(9, true, {}, true, false);
        QCOMPARE(f.window, (Corners{0, 0, 0, 0}));
        QVERIFY(!f.outline && !f.shadow);
        // Tiled to the left: square on the left, the top and bottom corners square as they touch the screen.
        f = frameRules(9, false, Qt::LeftEdge | Qt::TopEdge | Qt::BottomEdge, true, false);
        QCOMPARE(f.window, (Corners{0, 0, 0, 0}));
        QVERIFY(f.outline);
        f = frameRules(9, false, Qt::LeftEdge, true, false);
        QCOMPARE(f.window, (Corners{0, 9, 9, 0}));
        // A bottom frame: the content is not rounded (the frame is).
        QCOMPARE(frameRules(9, false, {}, true, true).clip, (Corners{0, 0, 0, 0}));
    }

    void shadow()
    {
        // The canvas: box-shadow 0 12px 30px; a Gaussian with sigma 15 reaches 45 px, plus the 1 px outline.
        const ShadowTexture t = renderShadow(coloursFor(Tokens::Light), 1.0, Tokens::WindowRadius, Tokens::Outline);
        QVERIFY(!t.image.isNull());
        QCOMPARE(t.padding, QMarginsF(46, 34, 46, 58));
        // Under the window: nothing (the middle of the texture).
        const QRectF frame(t.padding.left(), t.padding.top(), t.image.width() - t.padding.left() - t.padding.right(),
                           t.image.height() - t.padding.top() - t.padding.bottom());
        QCOMPARE(qAlpha(t.image.pixel(frame.center().toPoint())), 0);
        QCOMPARE(qAlpha(t.image.pixel(int(frame.left()) + 5, int(frame.top()) + 20)), 0);
        // Below the window it is darker than above (offset 12 down), and it fades out to nothing at the edge.
        const int below = qAlpha(t.image.pixel(int(frame.center().x()), int(frame.bottom()) + 6));
        const int above = qAlpha(t.image.pixel(int(frame.center().x()), int(frame.top()) - 6));
        QVERIFY2(below > above, qPrintable(QStringLiteral("%1 %2").arg(below).arg(above)));
        QVERIFY(below <= int(std::ceil(0.10 * 255)));
        QCOMPARE(qAlpha(t.image.pixel(0, 0)), 0);
        QCOMPARE(qAlpha(t.image.pixel(int(frame.center().x()), t.image.height() - 1)), 0);
        // KWin stretches the middle: the inner rect lies inside the texture, the parts around it are not empty.
        QVERIFY(QRectF(QPointF(0, 0), t.image.size()).contains(t.innerRect));
        QVERIFY(t.innerRect.width() >= 1 && t.innerRect.height() >= 1);
        // Inactive windows: weaker.
        const ShadowTexture weak = renderShadow(coloursFor(Tokens::Light), Tokens::InactiveShadow, Tokens::WindowRadius, Tokens::Outline);
        QVERIFY(qAlpha(weak.image.pixel(int(frame.center().x()), int(frame.bottom()) + 6)) < below);
        // True black: no shadow at all; the outline is the edge.
        QVERIFY(renderShadow(coloursFor(Tokens::Black), 1.0, Tokens::WindowRadius, Tokens::Outline).image.isNull());
        // Dark: stronger than light.
        const ShadowTexture dark = renderShadow(coloursFor(Tokens::Dark), 1.0, Tokens::WindowRadius, Tokens::Outline);
        QVERIFY(qAlpha(dark.image.pixel(int(frame.center().x()), int(frame.bottom()) + 6)) > below);
    }

    // Every glyph of the generated header can be painted (no empty or broken paths).
    void allGlyphs()
    {
        const Tokens::Glyph *glyphs[] = {&Tokens::GlyphMinimize, &Tokens::GlyphMaximize, &Tokens::GlyphRestore, &Tokens::GlyphClose,
                                         &Tokens::GlyphMenu, &Tokens::GlyphBack, &Tokens::GlyphOnAllDesktops, &Tokens::GlyphKeepAbove,
                                         &Tokens::GlyphKeepBelow, &Tokens::GlyphShade, &Tokens::GlyphContextHelp, &Tokens::GlyphExcludeFromCapture};
        for (const Tokens::Glyph *g : glyphs) {
            QVERIFY(g->count > 0);
            QImage img(48, 48, QImage::Format_ARGB32_Premultiplied);
            img.setDevicePixelRatio(2);
            img.fill(Qt::white);
            QPainter p(&img);
            paintGlyph(p, *g, QRectF(6, 6, 12, 12), Qt::black);
            p.end();
            int ink = 0;
            for (int y = 0; y < img.height(); ++y) {
                for (int x = 0; x < img.width(); ++x) {
                    ink += img.pixelColor(x, y) != QColor(Qt::white);
                }
            }
            QVERIFY(ink > 10);
            // And nothing outside the 12 px glyph box (plus half a line).
            for (int y = 0; y < img.height(); ++y) {
                QCOMPARE(img.pixelColor(0, y), QColor(Qt::white));
                QCOMPARE(img.pixelColor(img.width() - 1, y), QColor(Qt::white));
            }
        }
    }
};

QTEST_MAIN(DecorationTest)
#include "decoration_test.moc"
