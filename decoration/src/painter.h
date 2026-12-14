// Painting the BugOS title bar: plain Qt, no KDecoration, so decoration-test can draw it offscreen.
//
// Everything is in logical pixels. Lines, button backgrounds, the hairline and the app icon are snapped to the device
// pixel grid of the painter (QPainter::deviceTransform), so the bar stays crisp at any scale, also fractional ones
// (125 %, 150 %, 175 %).
#pragma once

#include "bugos_tokens.h"
#include "palette.h"

#include <QFont>
#include <QIcon>
#include <QImage>
#include <QList>
#include <QMarginsF>
#include <QRectF>
#include <QString>

class QPainter;
class QPaintDevice;

namespace BugOS
{

// One button as it is painted.
struct ButtonLook {
    const Tokens::Glyph *glyph = nullptr; // nullptr: nothing (a spacer)
    QRectF rect;                          // the visible 32 x 26 button
    bool close = false;                   // red on hover
    bool hovered = false;
    bool pressed = false;
    bool checked = false;                 // a toggle that is on (keep above, on all desktops)
    bool enabled = true;
};

// The bar as it is painted.
struct BarLook {
    QSizeF size;                 // width x bar height
    bool active = true;
    bool roundTop = true;        // the top corners round (not when maximized or against the top of the screen)
    bool roundTopLeft = true;
    bool roundTopRight = true;
    bool roundBottom = false;    // a shaded (rolled up) window: the bar is the whole window
    qreal radius = Tokens::WindowRadius - Tokens::Outline;
    bool hairline = Tokens::Hairline;
    QIcon icon;
    QRectF iconRect;             // empty: no icon
    QString caption;
    QRectF titleRect;
    QFont font;                  // the title font (titleFont)
    QList<ButtonLook> buttons;
};

// Lays out a bar of this width (logical pixels): the icon on the left, the buttons on the right in Windows order.
// Used by the test; the decoration places its KDecoration buttons the same way.
struct BarLayout {
    QRectF iconRect;
    QRectF titleRect;
    QList<QRectF> buttons; // left to right
};
BarLayout layoutBar(qreal width, int rightButtons, bool icon);

// The corners, outline and shadow of a window (KWin draws them; these are the rules).
struct Corners {
    qreal topLeft = 0, topRight = 0, bottomRight = 0, bottomLeft = 0;
    bool operator==(const Corners &other) const = default;
};
struct FrameRules {
    Corners window;   // the round corners of the whole window (the outline follows them)
    Corners clip;     // where KWin rounds the app's own content: not under a bar or inside a frame
    bool outline = true;
    bool shadow = true;
};
// maximized: square, no outline, no shadow. A corner against an edge of the screen (tiled) is square. bar: KWin
// draws the title bar (so the top of the content is square). frame: there are side or bottom borders.
FrameRules frameRules(qreal radius, bool maximized, Qt::Edges screenEdges, bool bar, bool frame);

// The title font: the family and weight of the window title font (kdeglobals [WM] activeFont), at TitlePx when that
// font has its BugOS size, larger or smaller in proportion. Exact fractional pixels for this paint device.
QFont titleFont(const QFont &wmFont, const QPaintDevice *device);

// x or y snapped to the device pixel grid of the painter (offset 0.5: a pixel centre, for odd line widths).
qreal snapX(const QPainter &p, qreal x, qreal offset = 0);
qreal snapY(const QPainter &p, qreal y, qreal offset = 0);
QRectF snapRect(const QPainter &p, const QRectF &r);

// The thickness of the 1 px lines (the hairline under the bar, the window outline) in device pixels: Outline at this
// scale, rounded down, at least 1.
qreal edgePixels(qreal scale);

// The line width of the glyphs in device pixels: GlyphLine at this scale, rounded to whole pixels.
qreal glyphLinePixels(qreal scale);

// The window icon (16 px) centred in rect, on whole device pixels.
void paintIcon(QPainter &p, const QIcon &icon, const QRectF &rect, qreal size = Tokens::AppIcon);
void paintGlyph(QPainter &p, const Tokens::Glyph &glyph, const QRectF &box, const QColor &colour);
void paintButton(QPainter &p, const ButtonLook &button, const Colours &colours, bool active);
void paintBar(QPainter &p, const BarLook &bar, const Colours &colours);

// The window shadow of the design canvas (CSS box-shadow 0 Y BLUR) as a KWin shadow texture: the image, how far it
// reaches beyond the window on each side, and the inner rectangle that KWin stretches along the edges. The part
// under the window is cut out. strength: 1 for the active window, InactiveShadow for the others.
struct ShadowTexture {
    QImage image;
    QMarginsF padding;
    QRectF innerRect;
};
ShadowTexture renderShadow(const Colours &colours, qreal strength, qreal windowRadius, qreal outline);

} // namespace BugOS
