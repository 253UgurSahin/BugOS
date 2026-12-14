#include "palette.h"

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

static const Tokens::ColourSet *exactSet(const QColor &titleBar)
{
    if (!titleBar.isValid()) {
        return nullptr;
    }
    for (const Tokens::ColourSet *set : Tokens::Themes) {
        if (same(titleBar, set->achter)) {
            return set;
        }
    }
    return nullptr;
}

const Tokens::ColourSet &tokenSetFor(const QColor &titleBar)
{
    if (const Tokens::ColourSet *set = exactSet(titleBar)) {
        return *set;
    }
    if (!titleBar.isValid()) {
        return Tokens::Light;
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

Colours coloursForScheme(const QColor &titleBar, const QColor &foreground)
{
    if (const Tokens::ColourSet *set = exactSet(titleBar)) {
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
    return c;
}

} // namespace BugOS
