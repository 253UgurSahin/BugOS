#include "painter.h"

#include <QFontMetricsF>
#include <QPainter>
#include <QPainterPath>
#include <QPixmap>

#include <algorithm>
#include <cmath>
#include <vector>

namespace BugOS
{

using Tokens::Op;

// ------------------------------------------------------------------------------------------------------ layout ---

BarLayout layoutBar(qreal width, int rightButtons, bool icon)
{
    BarLayout l;
    const qreal h = Tokens::BarHeight;
    qreal left = Tokens::PadLeftTitleOnly;
    if (icon) {
        l.iconRect = QRectF(left, (h - Tokens::AppIcon) / 2, Tokens::AppIcon, Tokens::AppIcon);
        left = l.iconRect.right() + Tokens::GapTitleOnly;
    }
    qreal right = width - Tokens::PadRight;
    for (int i = 0; i < rightButtons; ++i) {
        l.buttons.prepend(QRectF(right - Tokens::ButtonWidth, (h - Tokens::ButtonHeight) / 2, Tokens::ButtonWidth, Tokens::ButtonHeight));
        right -= Tokens::ButtonWidth;   // (touching: no dead strip between two buttons)
    }
    const qreal titleRight = (l.buttons.isEmpty() ? width - Tokens::PadRight : l.buttons.first().left()) - Tokens::GapTitleOnly;
    l.titleRect = QRectF(left, 0, std::max<qreal>(0, titleRight - left), h);
    return l;
}

FrameRules frameRules(qreal radius, bool maximized, Qt::Edges edges, bool bar, bool frame)
{
    FrameRules f;
    auto corner = [&](Qt::Edge a, Qt::Edge b) {
        return (maximized || (edges & a) || (edges & b)) ? 0.0 : radius;
    };
    f.window = {corner(Qt::LeftEdge, Qt::TopEdge), corner(Qt::RightEdge, Qt::TopEdge), corner(Qt::RightEdge, Qt::BottomEdge),
                corner(Qt::LeftEdge, Qt::BottomEdge)};
    f.clip = {bar ? 0 : f.window.topLeft, bar ? 0 : f.window.topRight, frame ? 0 : f.window.bottomRight, frame ? 0 : f.window.bottomLeft};
    f.outline = !maximized;
    f.shadow = !maximized;
    return f;
}

QFont titleFont(const QFont &wmFont, const QPaintDevice *device)
{
    QFont f = wmFont;
    qreal points = wmFont.pointSizeF();
    if (points <= 0 && wmFont.pixelSize() > 0) {
        points = wmFont.pixelSize() * 72.0 / 96.0;
    }
    qreal px = Tokens::TitlePx;
    if (points > 0) {
        px = Tokens::TitlePx * points / Tokens::TitleFontPoints;
    }
    // Point sizes become pixels through the paint device's DPI; this makes the pixels exact (12.5, not 13).
    const int dpi = device ? device->logicalDpiY() : 96;
    f.setPointSizeF(px * 72.0 / (dpi > 0 ? dpi : 96));
    return f;
}

// -------------------------------------------------------------------------------------------------- pixel grid ---

qreal snapX(const QPainter &p, qreal x, qreal offset)
{
    const QTransform t = p.deviceTransform();
    if (qFuzzyIsNull(t.m11())) {
        return x;
    }
    const qreal d = t.m11() * x + t.dx();
    return (std::round(d - offset) + offset - t.dx()) / t.m11();
}

qreal snapY(const QPainter &p, qreal y, qreal offset)
{
    const QTransform t = p.deviceTransform();
    if (qFuzzyIsNull(t.m22())) {
        return y;
    }
    const qreal d = t.m22() * y + t.dy();
    return (std::round(d - offset) + offset - t.dy()) / t.m22();
}

QRectF snapRect(const QPainter &p, const QRectF &r)
{
    return QRectF(QPointF(snapX(p, r.left()), snapY(p, r.top())), QPointF(snapX(p, r.right()), snapY(p, r.bottom())));
}

qreal edgePixels(qreal scale)
{
    // Rounded down, as Breeze does for its outline: at 150 % the canvas' 1 px border is 1.5 device px in a browser,
    // an anti-aliased smear over two pixels; one crisp pixel is closer to its weight than two full ones.
    return std::max<qreal>(1.0, std::floor(Tokens::Outline * scale + 1e-6));
}

qreal glyphLinePixels(qreal scale)
{
    return std::max<qreal>(1.0, std::round(Tokens::GlyphLine * scale));
}

namespace
{

// Maps one axis of a glyph from its 24 grid to device pixels. The coordinates of straight horizontal or vertical
// strokes ('keys') land exactly on the pixel grid for the line width (a pixel edge for an even width, a pixel centre
// for an odd one), symmetric around the centre of the glyph, so a square stays square and centred. Everything in
// between moves along linearly, so curves keep their shape.
class AxisSnap
{
public:
    AxisSnap(qreal origin, qreal unit, qreal lineOffset, std::vector<qreal> keys)
        : m_unit(unit)
        , m_keys(std::move(keys))
    {
        std::sort(m_keys.begin(), m_keys.end());
        m_keys.erase(std::unique(m_keys.begin(), m_keys.end()), m_keys.end());
        const qreal ideal = origin + 12 * unit;
        if (m_keys.empty()) {
            m_centre = ideal;
            m_fraction = 0;
            return;
        }
        // The outermost strokes decide: they lie a whole number N of pixels apart, N the same on both axes (so a
        // square stays square), on the grid of the line width. That fixes where the centre may be: on a pixel edge or
        // a pixel centre, whichever is nearest to the true centre (at most half a device pixel away).
        qreal reach = 0;
        for (qreal k : m_keys) {
            reach = std::max(reach, std::abs(k - 12) * unit);
        }
        const qreal span = std::round(2 * reach);
        const qreal centreFraction = std::fmod(lineOffset + span / 2, 1.0);
        m_centre = std::round(ideal - centreFraction) + centreFraction;
        m_fraction = std::fmod(std::fmod(lineOffset - m_centre, 1.0) + 1.0, 1.0);
    }

    qreal map(qreal v) const
    {
        if (m_keys.empty()) {
            return raw(v);
        }
        if (v <= m_keys.front()) {
            return snapped(m_keys.front()) + (v - m_keys.front()) * m_unit;
        }
        if (v >= m_keys.back()) {
            return snapped(m_keys.back()) + (v - m_keys.back()) * m_unit;
        }
        for (size_t i = 0; i + 1 < m_keys.size(); ++i) {
            const qreal a = m_keys[i];
            const qreal b = m_keys[i + 1];
            if (v <= b) {
                const qreal da = snapped(a);
                const qreal db = snapped(b);
                return da + (v - a) / (b - a) * (db - da);
            }
        }
        return raw(v);
    }

private:
    qreal raw(qreal v) const
    {
        return m_centre + (v - 12) * m_unit;
    }

    qreal snapped(qreal v) const
    {
        const qreal d = (v - 12) * m_unit;
        const qreal sign = d < 0 ? -1.0 : 1.0;
        return m_centre + sign * (std::round(std::abs(d) - m_fraction) + m_fraction);
    }

    qreal m_unit;
    qreal m_centre;
    qreal m_fraction;
    std::vector<qreal> m_keys;
};

} // namespace

void paintGlyph(QPainter &p, const Tokens::Glyph &glyph, const QRectF &box, const QColor &colour)
{
    const QTransform t = p.deviceTransform();
    const qreal scale = std::abs(t.m11()) > 0 ? std::abs(t.m11()) : 1.0;
    const qreal line = glyphLinePixels(scale);
    const qreal offset = std::fmod(line, 2.0) == 1.0 ? 0.5 : 0.0;

    std::vector<qreal> keysX;
    std::vector<qreal> keysY;
    QPointF last;
    for (int i = 0; i < glyph.count; ++i) {
        const Tokens::Step &s = glyph.steps[i];
        switch (s.op) {
        case Op::Move:
            last = QPointF(s.v[0], s.v[1]);
            break;
        case Op::Line:
            if (s.v[1] == last.y()) {
                keysY.push_back(s.v[1]);
            }
            if (s.v[0] == last.x()) {
                keysX.push_back(s.v[0]);
            }
            last = QPointF(s.v[0], s.v[1]);
            break;
        case Op::Cubic:
            last = QPointF(s.v[4], s.v[5]);
            break;
        case Op::RoundRect:
            keysX.insert(keysX.end(), {s.v[0], s.v[0] + s.v[2]});
            keysY.insert(keysY.end(), {s.v[1], s.v[1] + s.v[3]});
            break;
        case Op::Close:
            break;
        }
    }

    const QPointF origin = t.map(box.topLeft());
    const AxisSnap ax(origin.x(), box.width() * scale / 24, offset, keysX);
    const AxisSnap ay(origin.y(), box.height() * std::abs(t.m22()) / 24, offset, keysY);
    auto at = [&](qreal x, qreal y) {
        return QPointF(ax.map(x), ay.map(y));
    };

    QPainterPath device;
    for (int i = 0; i < glyph.count; ++i) {
        const Tokens::Step &s = glyph.steps[i];
        switch (s.op) {
        case Op::Move:
            device.moveTo(at(s.v[0], s.v[1]));
            break;
        case Op::Line:
            device.lineTo(at(s.v[0], s.v[1]));
            break;
        case Op::Cubic:
            device.cubicTo(at(s.v[0], s.v[1]), at(s.v[2], s.v[3]), at(s.v[4], s.v[5]));
            break;
        case Op::Close:
            device.closeSubpath();
            break;
        case Op::RoundRect: {
            const QRectF r(at(s.v[0], s.v[1]), at(s.v[0] + s.v[2], s.v[1] + s.v[3]));
            const qreal radius = s.v[4] * box.width() * scale / 24;
            device.addRoundedRect(r, radius, radius);
            break;
        }
        }
    }

    // Back to logical coordinates: the painter puts every point exactly where it was computed in device pixels.
    bool invertible = false;
    const QTransform back = t.inverted(&invertible);
    if (!invertible) {
        return;
    }
    p.save();
    p.setRenderHint(QPainter::Antialiasing, true);
    QPen pen(colour, line / scale);
    pen.setCapStyle(Qt::RoundCap);
    pen.setJoinStyle(Qt::RoundJoin);
    p.setPen(pen);
    p.setBrush(Qt::NoBrush);
    p.drawPath(back.map(device));
    p.restore();
}

// ------------------------------------------------------------------------------------------------------ the bar ---

void paintButton(QPainter &p, const ButtonLook &b, const Colours &c, bool active)
{
    if (!b.glyph) {
        return;
    }
    const QRectF r = snapRect(p, b.rect);
    QColor background;
    QColor glyph = active ? c.glyph : c.glyphInactive;
    if (!b.enabled) {
        glyph.setAlphaF(0.45);
    } else if (b.close && (b.hovered || b.pressed)) {
        background = b.pressed ? c.closePressed : c.close;
        glyph = c.closeGlyph;
    } else if (b.pressed) {
        background = c.pressed;
        glyph = c.glyphStrong;
    } else if (b.hovered || b.checked) {
        background = c.hover;
        glyph = c.glyphStrong;
    }
    p.save();
    p.setRenderHint(QPainter::Antialiasing, true);
    if (background.isValid()) {
        p.setPen(Qt::NoPen);
        p.setBrush(background);
        p.drawRoundedRect(r, Tokens::ButtonRadius, Tokens::ButtonRadius);
    }
    const QRectF box(r.center() - QPointF(Tokens::GlyphSize / 2, Tokens::GlyphSize / 2), QSizeF(Tokens::GlyphSize, Tokens::GlyphSize));
    paintGlyph(p, *b.glyph, box, glyph);
    p.restore();
}

void paintIcon(QPainter &p, const QIcon &icon, const QRectF &rect, qreal size)
{
    if (icon.isNull() || rect.isEmpty()) {
        return;
    }
    const qreal dpr = p.device() ? p.device()->devicePixelRatioF() : 1.0;
    const QPixmap pixmap = icon.pixmap(QSize(qRound(size), qRound(size)), dpr);
    if (pixmap.isNull()) {
        return;
    }
    const QSizeF shown = pixmap.deviceIndependentSize();
    const QPointF at(snapX(p, rect.center().x() - shown.width() / 2), snapY(p, rect.center().y() - shown.height() / 2));
    p.save();
    p.setRenderHint(QPainter::SmoothPixmapTransform, true);
    p.drawPixmap(at, pixmap);
    p.restore();
}

static QPainterPath barShape(const BarLook &bar)
{
    const QRectF r(QPointF(0, 0), bar.size);
    const qreal tl = bar.roundTop && bar.roundTopLeft ? bar.radius : 0;
    const qreal tr = bar.roundTop && bar.roundTopRight ? bar.radius : 0;
    const qreal bl = bar.roundBottom ? bar.radius : 0;
    const qreal br = bar.roundBottom ? bar.radius : 0;
    QPainterPath path;
    path.moveTo(r.left(), r.top() + tl);
    if (tl > 0) {
        path.arcTo(QRectF(r.left(), r.top(), 2 * tl, 2 * tl), 180, -90);
    }
    path.lineTo(r.right() - tr, r.top());
    if (tr > 0) {
        path.arcTo(QRectF(r.right() - 2 * tr, r.top(), 2 * tr, 2 * tr), 90, -90);
    }
    path.lineTo(r.right(), r.bottom() - br);
    if (br > 0) {
        path.arcTo(QRectF(r.right() - 2 * br, r.bottom() - 2 * br, 2 * br, 2 * br), 0, -90);
    }
    path.lineTo(r.left() + bl, r.bottom());
    if (bl > 0) {
        path.arcTo(QRectF(r.left(), r.bottom() - 2 * bl, 2 * bl, 2 * bl), 270, -90);
    }
    path.closeSubpath();
    return path;
}

void paintBar(QPainter &p, const BarLook &bar, const Colours &c)
{
    if (bar.size.isEmpty()) {
        return;
    }
    p.save();
    p.setRenderHint(QPainter::Antialiasing, true);
    p.fillPath(barShape(bar), c.bar);

    const QTransform t = p.deviceTransform();
    const qreal scale = std::abs(t.m22()) > 0 ? std::abs(t.m22()) : 1.0;
    if (bar.hairline && !bar.roundBottom) {
        // On the bottom edge of the bar, edgePixels thick (1 device px at 150 %, 2 at 200 %).
        const qreal bottom = snapY(p, bar.size.height());
        const qreal thickness = edgePixels(scale) / scale;
        p.fillRect(QRectF(0, bottom - thickness, bar.size.width(), thickness), c.hairline);
    }

    if (!bar.iconRect.isEmpty()) {
        paintIcon(p, bar.icon, bar.iconRect, bar.iconRect.width());
    }

    if (!bar.caption.isEmpty() && bar.titleRect.width() > 0) {
        // Qt sizes fonts in whole pixels of the logical size: 12.5 px would become 13, also at 200 % (26 device
        // pixels instead of the canvas' 25). So the title is set in device pixels, rounded there: 25 at 200 %,
        // 19 at 150 %, 13 at 100 %.
        const int dpi = p.device() && p.device()->logicalDpiY() > 0 ? p.device()->logicalDpiY() : 96;
        const qreal px = bar.font.pixelSize() > 0 ? bar.font.pixelSize() : bar.font.pointSizeF() * dpi / 72.0;
        QFont font = bar.font;
        font.setPixelSize(std::max(1, int(std::lround(px * scale))));
        const QRectF rect(bar.titleRect.topLeft() * scale, bar.titleRect.size() * scale);
        const QFontMetricsF metrics(font, p.device());
        const QString text = metrics.elidedText(bar.caption.simplified(), Qt::ElideRight, rect.width());
        // The baseline as a browser puts it in the canvas (a flex row, align-items: center, line-height normal): the
        // box of the font's ascent and descent at the intended size (12.5 px, not the 13 Qt draws at 100 %), each
        // rounded to device pixels, centred in the bar, and a baseline that falls on half a pixel goes up. Qt's own
        // AlignVCenter centres the 13 px box and lands 1 px lower at 100 %.
        const qreal intended = px * scale / font.pixelSize();
        const qreal ascent = std::round(metrics.ascent() * intended);
        const qreal descent = std::round(metrics.descent() * intended);
        const qreal baseline = std::ceil(rect.center().y() + (ascent - descent) / 2 - 0.5);
        p.save();
        p.scale(1 / scale, 1 / scale);
        p.setFont(font);
        p.setPen(bar.active ? c.title : c.titleInactive);
        p.drawText(QPointF(rect.left(), baseline), text);
        p.restore();
    }

    for (const ButtonLook &b : bar.buttons) {
        paintButton(p, b, c, bar.active);
    }
    p.restore();
}

// ------------------------------------------------------------------------------------------------------ shadow ---

static std::vector<float> gaussian(qreal sigma, int radius)
{
    std::vector<float> k(2 * radius + 1);
    float sum = 0;
    for (int i = -radius; i <= radius; ++i) {
        k[i + radius] = float(std::exp(-(i * i) / (2 * sigma * sigma)));
        sum += k[i + radius];
    }
    for (float &v : k) {
        v /= sum;
    }
    return k;
}

ShadowTexture renderShadow(const Colours &c, qreal strength, qreal windowRadius, qreal outline)
{
    ShadowTexture out;
    if (c.shadowAlpha <= 0 || strength <= 0 || c.shadowBlur <= 0) {
        return out;
    }
    // CSS: a blur radius B is a Gaussian with sigma B / 2; browsers draw it out to 3 sigma.
    const qreal sigma = c.shadowBlur / 2;
    const int extent = int(std::ceil(3 * sigma));
    const int y = int(std::round(c.shadowY));
    const int o = int(std::ceil(outline));
    const int pad = extent + o;
    const int radius = int(std::ceil(windowRadius));
    // The box (the window in the texture) just big enough that the middle row and column are the plain edge, with no
    // corner in them: KWin stretches those along the window.
    const int box = std::max(2 * (2 * extent + radius) + 2 - 2 * pad, 2 * radius + 2);
    const int size = box + 2 * pad;

    // The window (frame) in the texture, and the shadow shape: the frame with its outline, moved down.
    const QRectF frame(pad, pad - y, box, box);
    const QRectF shape = frame.adjusted(-outline, -outline, outline, outline).translated(0, y);

    QImage mask(size, size, QImage::Format_ARGB32_Premultiplied);
    mask.fill(Qt::transparent);
    {
        QPainter mp(&mask);
        mp.setRenderHint(QPainter::Antialiasing, true);
        mp.setPen(Qt::NoPen);
        mp.setBrush(Qt::black);
        mp.drawRoundedRect(shape, windowRadius, windowRadius);
    }

    // Separable Gaussian blur of the alpha.
    const std::vector<float> k = gaussian(sigma, extent);
    std::vector<float> a(size_t(size) * size);
    for (int yy = 0; yy < size; ++yy) {
        const QRgb *row = reinterpret_cast<const QRgb *>(mask.constScanLine(yy));
        for (int xx = 0; xx < size; ++xx) {
            a[size_t(yy) * size + xx] = qAlpha(row[xx]) / 255.0f;
        }
    }
    std::vector<float> tmp(a.size());
    for (int yy = 0; yy < size; ++yy) {
        for (int xx = 0; xx < size; ++xx) {
            float sum = 0;
            for (int i = -extent; i <= extent; ++i) {
                const int x2 = xx + i;
                if (x2 >= 0 && x2 < size) {
                    sum += k[i + extent] * a[size_t(yy) * size + x2];
                }
            }
            tmp[size_t(yy) * size + xx] = sum;
        }
    }
    for (int yy = 0; yy < size; ++yy) {
        for (int xx = 0; xx < size; ++xx) {
            float sum = 0;
            for (int i = -extent; i <= extent; ++i) {
                const int y2 = yy + i;
                if (y2 >= 0 && y2 < size) {
                    sum += k[i + extent] * tmp[size_t(y2) * size + xx];
                }
            }
            a[size_t(yy) * size + xx] = sum;
        }
    }

    QImage image(size, size, QImage::Format_ARGB32_Premultiplied);
    const qreal alpha = std::clamp<qreal>(c.shadowAlpha * strength, 0, 1);
    for (int yy = 0; yy < size; ++yy) {
        QRgb *row = reinterpret_cast<QRgb *>(image.scanLine(yy));
        for (int xx = 0; xx < size; ++xx) {
            const int value = std::clamp(int(std::lround(a[size_t(yy) * size + xx] * alpha * 255)), 0, 255);
            row[xx] = qPremultiply(qRgba(c.shadow.red(), c.shadow.green(), c.shadow.blue(), value));
        }
    }
    // Nothing under the window (a CSS box-shadow is not drawn there either). One pixel inside the edge, so no seam
    // shows at fractional scales; the window covers it.
    {
        QPainter ip(&image);
        ip.setRenderHint(QPainter::Antialiasing, true);
        ip.setCompositionMode(QPainter::CompositionMode_DestinationOut);
        ip.setPen(Qt::NoPen);
        ip.setBrush(Qt::black);
        const qreal inner = std::max<qreal>(0, windowRadius - outline - 1);
        ip.drawRoundedRect(frame.adjusted(1, 1, -1, -1), inner, inner);
    }

    out.image = image;
    out.padding = QMarginsF(pad, pad - y, pad, pad + y);
    const qreal reach = radius + extent;
    out.innerRect = QRectF(QPointF(std::ceil(shape.left() + reach), std::ceil(shape.top() + reach)),
                           QPointF(std::floor(shape.right() - reach), std::floor(shape.bottom() - reach)));
    return out;
}

} // namespace BugOS
