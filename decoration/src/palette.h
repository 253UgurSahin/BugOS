// The colours of the BugOS title bar for the active colour scheme (light, dark, true black or a contrast theme).
#pragma once

#include "bugos_tokens.h"

#include <QColor>

namespace BugOS
{

// Every colour the decoration paints with, already resolved from the design tokens (tools/decoration/make.py says
// which token does what).
struct Colours {
    const char *scheme = nullptr; // the BugOS colour scheme these colours belong to; nullptr for another scheme
    QColor bar;                   // the bar: the window colour
    QColor title;
    QColor titleInactive;
    QColor glyph;                 // window button glyph at rest
    QColor glyphStrong;           // glyph on hover and while pressed
    QColor glyphInactive;         // glyph in a window that is not active
    QColor hover;                 // button background on hover (and for a checked button)
    QColor pressed;
    QColor close;                 // close button background on hover
    QColor closePressed;
    QColor closeGlyph;
    QColor hairline;              // the 1 px line under the bar
    QColor outline;               // the 1 px line around the window
    QColor shadow;                // shadow colour (alpha 255); shadowAlpha says how strong
    qreal shadowAlpha = 0;
    qreal shadowY = 0;
    qreal shadowBlur = 0;

    bool operator==(const Colours &other) const = default;
};

// The colours of one BugOS token set.
Colours coloursFor(const Tokens::ColourSet &set);

// Which of light, dark and true black belongs to a colour scheme with this title bar colour: the one whose window colour it
// is, or else light or dark by brightness (pure black counts as true black).
const Tokens::ColourSet &tokenSetFor(const QColor &titleBar);

// The colours for a window whose colour scheme gives this title bar colour and title colour. For the BugOS schemes, the
// contrast themes too, these are exactly the tokens. For another scheme (say Breeze Dark) the bar and the title keep that scheme's
// colours and the rest comes from the nearest BugOS set, so the bar still matches the window. Hover, pressed and the
// hairline are that scheme's bar mixed with its title colour (the BugOS ones could vanish on its bar).
Colours coloursForScheme(const QColor &titleBar, const QColor &foreground);

// a moved towards b by t (0..1), opaque.
QColor mix(const QColor &a, const QColor &b, qreal t);

// 0xRRGGBB as an opaque colour.
inline QColor rgb(unsigned value)
{
    return QColor((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF);
}

} // namespace BugOS
