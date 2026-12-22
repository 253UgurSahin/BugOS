#include "palette.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>

namespace BugOS
{

Colours coloursFor(const Tokens::ColourSet &set)
{
    Colours c;
    c.scheme = set.scheme;
    c.bar = rgb(set.achter);
    c.title = rgb(set.tekst);
    c.titleInactive = rgb(set.tekst3);
    c.glyph = rgb(set.tekst2);
    c.glyphStrong = rgb(set.tekst);
    c.glyphInactive = rgb(set.tekst3);
    c.hover = rgb(set.knop_hover);
    c.pressed = rgb(set.knop_druk);
    c.close = rgb(set.knop_hoofd);
    c.closePressed = rgb(set.knop_hoofd_druk);
    c.closeGlyph = rgb(set.accent_tekst);
    c.hairline = rgb(set.rand);
    c.outline = rgb(set.outline);
    c.shadow = rgb(set.shadow);
    c.shadowAlpha = set.shadowAlpha;
    c.shadowY = set.shadowY;
    c.shadowBlur = set.shadowBlur;
    return c;
}

static bool same(const QColor &a, unsigned b)
{
    const QColor t = rgb(b);
    // A colour scheme stores 8-bit values; allow a step of rounding.
    return std::abs(a.red() - t.red()) <= 1 && std::abs(a.green() - t.green()) <= 1 && std::abs(a.blue() - t.blue()) <= 1;
}

// Both colours: Night sky has the same window colour as true black, and another scheme can have one of these too.
static const Tokens::ColourSet *exactSet(const QColor &titleBar, const QColor &foreground)
{
    if (!titleBar.isValid()) {
        return nullptr;
    }
    for (const Tokens::ColourSet *set : Tokens::Themes) {
        if (same(titleBar, set->achter) && (!foreground.isValid() || same(foreground, set->tekst))) {
            return set;
        }
    }
    return nullptr;
}

const Tokens::ColourSet &tokenSetFor(const QColor &titleBar)
{
    if (!titleBar.isValid()) {
        return Tokens::Light;
    }
    for (const Tokens::ColourSet *set : {&Tokens::Light, &Tokens::Dark, &Tokens::Black}) {
        if (same(titleBar, set->achter)) {
            return *set;
        }
    }
    // Relative luminance (WCAG): light above the middle grey.
    auto lin = [](qreal v) {
        return v <= 0.04045 ? v / 12.92 : std::pow((v + 0.055) / 1.055, 2.4);
    };
    const qreal y = 0.2126 * lin(titleBar.redF()) + 0.7152 * lin(titleBar.greenF()) + 0.0722 * lin(titleBar.blueF());
    if (y >= 0.18) {
        return Tokens::Light;
    }
    if (titleBar.red() + titleBar.green() + titleBar.blue() <= 3) {
        return Tokens::Black;
    }
    return Tokens::Dark;
}

QColor mix(const QColor &a, const QColor &b, qreal t)
{
    auto channel = [t](int x, int y) {
        return std::clamp(int(std::lround(x + (y - x) * t)), 0, 255);
    };
    return QColor(channel(a.red(), b.red()), channel(a.green(), b.green()), channel(a.blue(), b.blue()));
}

Colours coloursForScheme(const QColor &titleBar, const QColor &foreground)
{
    if (const Tokens::ColourSet *set = exactSet(titleBar, foreground)) {
        return coloursFor(*set);
    }
    Colours c = coloursFor(tokenSetFor(titleBar));
    c.scheme = nullptr;
    if (titleBar.isValid()) {
        c.bar = QColor(titleBar.red(), titleBar.green(), titleBar.blue());
    }
    if (foreground.isValid()) {
        c.title = QColor(foreground.red(), foreground.green(), foreground.blue());
    }
    if (titleBar.isValid() && foreground.isValid()) {
        // About as far from the bar as the BugOS tokens are from theirs: knop_hover is 6 % of the way from achter to
        // tekst in light and 15 % in dark, knop_druk 11 % and 19 %, rand 7 % and 12 %. A dark bar needs more.
        const bool light = &tokenSetFor(titleBar) == &Tokens::Light;
        c.hover = mix(c.bar, c.title, light ? 0.08 : 0.14);
        c.pressed = mix(c.bar, c.title, light ? 0.14 : 0.22);
        c.hairline = mix(c.bar, c.title, light ? 0.08 : 0.12);
    }
    return c;
}

} // namespace BugOS
