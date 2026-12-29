// BugOS's own KWin window decoration (org.bugos.decoration): the title bar of the design canvas, step 2.
//
//  - Other apps (Dolphin, Kate, Wine programs, ...) get one 38 px bar in the window colour: the app icon (16 px, a
//    click opens the window menu) and the title (12.5 px, weight 500) on the left, minimize, maximize and close on
//    the right (32 x 26, 1.6 px line glyphs, grey on hover, red for close), a 1 px line under the bar. BugOS apps
//    that still get this bar have no line under it: their own header row continues the same surface.
//  - BugOS apps on /usr/share/bugos/own-title-bar draw that bar themselves: they get no bar here, only the rest.
//  - Every window: 10 px round corners (KWin clips the window to them), a 1 px outline and the canvas shadow (none in
//    true black: there the outline is the edge). Maximized: square, no outline, no shadow. Tiled: square where the
//    window touches the edge of the screen.
//  - The colours follow the window's colour scheme (light, dark, true black or a contrast theme) the moment it changes.
//
// KWin loads this into its own process: a crash here takes the whole desktop down. So: no exceptions, no blocking
// work, every pointer checked, and buttons only reached through their groups (KDecoration deletes and recreates them
// when the button layout changes).
#include "decoration.h"

#include "button.h"
#include "ownbar.h"
#include "painter.h"

#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/DecorationButtonGroup>
#include <KDecoration3/DecorationSettings>
#include <KDecoration3/DecorationShadow>
#include <KDecoration3/ScaleHelpers>

#include <KPluginFactory>

#include <QElapsedTimer>
#include <QHash>
#include <QPainter>
#include <QPainterPath>
#include <QTimer>

K_PLUGIN_FACTORY_WITH_JSON(BugOSDecorationFactory, "bugos-decoration.json", registerPlugin<BugOS::Decoration>(); registerPlugin<BugOS::Button>();)

namespace BugOS
{

using KDecoration3::ColorGroup;
using KDecoration3::ColorRole;

namespace
{

int s_decorations = 0;

// One shadow per look, shared by all windows (KWin keeps a texture per shadow object).
QHash<QString, std::shared_ptr<KDecoration3::DecorationShadow>> &shadowCache()
{
    static QHash<QString, std::shared_ptr<KDecoration3::DecorationShadow>> cache;
    return cache;
}

std::shared_ptr<KDecoration3::DecorationShadow> shadowFor(const Colours &c, qreal strength)
{
    if (c.shadowAlpha <= 0) {
        return nullptr;
    }
    const QString key = QStringLiteral("%1 %2 %3 %4 %5").arg(c.shadow.name()).arg(c.shadowAlpha).arg(c.shadowBlur).arg(c.shadowY).arg(strength);
    auto &cache = shadowCache();
    auto it = cache.find(key);
    if (it != cache.end()) {
        return it.value();
    }
    const ShadowTexture texture = renderShadow(c, strength, Tokens::WindowRadius, Tokens::Outline);
    if (texture.image.isNull()) {
        return nullptr;
    }
    auto shadow = std::make_shared<KDecoration3::DecorationShadow>();
    shadow->setPadding(texture.padding);
    shadow->setInnerShadowRect(texture.innerRect);
    shadow->setShadow(texture.image);
    cache.insert(key, shadow);
    return shadow;
}

// The list of apps with their own bar is read again when KWin reconfigures, once for all windows.
void reloadOwnBarList()
{
    static QElapsedTimer last;
    if (last.isValid() && last.elapsed() < 1000) {
        return;
    }
    last.start();
    OwnBarList::shared().reload();
}

} // namespace

Decoration::Decoration(QObject *parent, const QVariantList &args)
    : KDecoration3::Decoration(parent, args)
{
    ++s_decorations;
}

Decoration::~Decoration()
{
    if (--s_decorations == 0) {
        // The last window is gone: let the shadows go too (not at program exit, after Qt is down).
        shadowCache().clear();
    }
}

bool Decoration::init()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return false;
    }
    const auto s = settings();

    updateOwnBar();
    updateColours();

    m_left = new KDecoration3::DecorationButtonGroup(KDecoration3::DecorationButtonGroup::Position::Left, this, &Button::create);
    m_right = new KDecoration3::DecorationButtonGroup(KDecoration3::DecorationButtonGroup::Position::Right, this, &Button::create);

    connect(s.get(), &KDecoration3::DecorationSettings::reconfigured, this, &Decoration::reconfigure);
    connect(s.get(), &KDecoration3::DecorationSettings::borderSizeChanged, this, &Decoration::updateBorders);
    connect(s.get(), &KDecoration3::DecorationSettings::fontChanged, this, &Decoration::updateBorders);
    connect(s.get(), &KDecoration3::DecorationSettings::spacingChanged, this, &Decoration::updateBorders);
    connect(s.get(), &KDecoration3::DecorationSettings::decorationButtonsLeftChanged, this, &Decoration::updateButtonsSoon);
    connect(s.get(), &KDecoration3::DecorationSettings::decorationButtonsRightChanged, this, &Decoration::updateButtonsSoon);

    connect(c, &KDecoration3::DecoratedWindow::activeChanged, this, [this]() {
        updateOwnBar();
        updateShadow();
        update();
    });
    connect(c, &KDecoration3::DecoratedWindow::captionChanged, this, [this]() {
        updateOwnBar();
        update(titleBar());
    });
    connect(c, &KDecoration3::DecoratedWindow::paletteChanged, this, &Decoration::updateColours);
    connect(c, &KDecoration3::DecoratedWindow::maximizedChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::maximizedHorizontallyChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::maximizedVerticallyChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::adjacentScreenEdgesChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::shadedChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::nextScaleChanged, this, &Decoration::updateBorders);
    connect(c, &KDecoration3::DecoratedWindow::widthChanged, this, &Decoration::updateButtons);
    // What a window can do changes while it is open (a dialog that fixes its size): a button comes or goes, and the others
    // move. Soon and not now, because the buttons hear it from the same signals.
    for (const auto can : {&KDecoration3::DecoratedWindow::closeableChanged, &KDecoration3::DecoratedWindow::maximizeableChanged,
                           &KDecoration3::DecoratedWindow::minimizeableChanged, &KDecoration3::DecoratedWindow::shadeableChanged}) {
        connect(c, can, this, &Decoration::updateButtonsSoon);
    }
    // The borders KWin has applied (borderLeft() and the like read those): the corners and the buttons follow them.
    connect(this, &KDecoration3::Decoration::bordersChanged, this, &Decoration::updateFrame);
    connect(this, &KDecoration3::Decoration::bordersChanged, this, &Decoration::updateButtons);

    updateBorders();
    updateShadow();
    return true;
}

void Decoration::reconfigure()
{
    reloadOwnBarList();
    updateOwnBar();
    updateColours();
    updateBorders();
    updateShadow();
    updateButtonsSoon();
}

void Decoration::updateOwnBar()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return;
    }
    const bool own = OwnBarList::shared().ownsBar(c->windowClass(), c->isModal());
    if (own == m_ownBar) {
        return;
    }
    m_ownBar = own;
    // Not during init(): the borders are set there once everything exists.
    if (m_left && m_right) {
        updateBorders();
        update();
    }
}

void Decoration::updateColours()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return;
    }
    const Colours colours = coloursForScheme(c->color(ColorGroup::Active, ColorRole::TitleBar), c->color(ColorGroup::Active, ColorRole::Foreground));
    if (colours == m_colours) {
        return;
    }
    m_colours = colours;
    if (m_left && m_right) {
        updateFrame();
        updateShadow();
        update();
    }
}

bool Decoration::isMaximized() const
{
    return window() && window()->isMaximized();
}

Qt::Edges Decoration::touchingEdges() const
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return {};
    }
    Qt::Edges edges = c->adjacentScreenEdges();
    if (c->isMaximizedHorizontally()) {
        edges |= Qt::LeftEdge | Qt::RightEdge;
    }
    if (c->isMaximizedVertically()) {
        edges |= Qt::TopEdge | Qt::BottomEdge;
    }
    return edges;
}

qreal Decoration::barHeight() const
{
    const qreal scale = window() ? window()->nextScale() : 1.0;
    // 38 px; taller only if a much larger title font (Settings > Large text) would not fit.
    const QFont font = titleFont(settings()->font(), nullptr);
    const qreal needed = QFontMetricsF(font).height() + 2 * ((Tokens::BarHeight - Tokens::ButtonHeight) / 2);
    return KDecoration3::snapToPixelGrid(std::max<qreal>(Tokens::BarHeight, std::ceil(needed)), scale);
}

void Decoration::updateBorders()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return;
    }
    const qreal scale = c->nextScale();
    const Qt::Edges edges = touchingEdges();

    // The frame: none at the sides and bottom (BorderSize None, the BugOS default: resize at the invisible edge,
    // like Windows 11). Someone who picks a border size in KDE's settings gets one, in the window colour.
    qreal side = 0;
    qreal bottom = 0;
    const qreal unit = std::max<qreal>(KDecoration3::pixelSize(scale), KDecoration3::snapToPixelGrid(settings()->smallSpacing(), scale));
    switch (settings()->borderSize()) {
    case KDecoration3::BorderSize::None:
        break;
    case KDecoration3::BorderSize::NoSides:
        bottom = KDecoration3::snapToPixelGrid(std::max<qreal>(4, unit), scale);
        break;
    case KDecoration3::BorderSize::Tiny:
        side = unit;
        bottom = KDecoration3::snapToPixelGrid(std::max<qreal>(4, unit), scale);
        break;
    case KDecoration3::BorderSize::Normal:
        side = bottom = unit * 2;
        break;
    case KDecoration3::BorderSize::Large:
        side = bottom = unit * 3;
        break;
    case KDecoration3::BorderSize::VeryLarge:
        side = bottom = unit * 4;
        break;
    case KDecoration3::BorderSize::Huge:
        side = bottom = unit * 5;
        break;
    case KDecoration3::BorderSize::VeryHuge:
        side = bottom = unit * 6;
        break;
    case KDecoration3::BorderSize::Oversized:
        side = bottom = unit * 10;
        break;
    }
    if (style() == KDecoration3::Style::Shadow) {
        side = bottom = 0;
    }
    const qreal left = (edges & Qt::LeftEdge) ? 0 : side;
    const qreal right = (edges & Qt::RightEdge) ? 0 : side;
    const qreal low = (c->isShaded() || (edges & Qt::BottomEdge)) ? 0 : bottom;
    const qreal top = hidesBar() ? 0 : barHeight();
    setBorders(QMarginsF(left, top, right, low));

    // Resize at the invisible edge just outside the window (and above an app's own bar).
    const qreal grab = KDecoration3::snapToPixelGrid(settings()->largeSpacing(), scale);
    setResizeOnlyBorders(QMarginsF(c->isMaximizedHorizontally() || left > 0 ? 0 : grab,
                                   c->isMaximizedVertically() ? 0 : grab,
                                   c->isMaximizedHorizontally() || right > 0 ? 0 : grab,
                                   c->isMaximizedVertically() || low > 0 ? 0 : grab));

    setTitleBar(hidesBar() ? QRectF() : QRectF(0, 0, c->width() + left + right, top));
    updateFrame();
    updateShadow();
    updateButtons();
    update();
}

void Decoration::updateFrame()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return;
    }
    const qreal scale = c->nextScale();
    const bool maximized = isMaximized();
    // The outer edge of the outline is the canvas' 10 px corner; the window itself is 1 px inside it.
    const qreal r = KDecoration3::snapToPixelGrid(Tokens::WindowRadius - Tokens::Outline, scale);
    const bool frame = borderLeft() > 0 || borderRight() > 0 || borderBottom() > 0;
    const FrameRules rules = frameRules(r, maximized, touchingEdges(), !hidesBar(), frame);
    // KWin clips the window's own content to these: the bottom corners, and the top ones too when there is no bar.
    setBorderRadius(KDecoration3::BorderRadius(rules.clip.topLeft, rules.clip.topRight, rules.clip.bottomRight, rules.clip.bottomLeft));
    if (!rules.outline) {
        setBorderOutline(KDecoration3::BorderOutline());
    } else {
        const qreal thickness = edgePixels(scale) / scale;
        const KDecoration3::BorderRadius corners(rules.window.topLeft, rules.window.topRight, rules.window.bottomRight, rules.window.bottomLeft);
        setBorderOutline(KDecoration3::BorderOutline(thickness, m_colours.outline, corners));
    }
    setOpaque(maximized);
}

void Decoration::updateShadow()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c) {
        return;
    }
    if (!frameRules(0, isMaximized(), touchingEdges(), true, false).shadow) {
        setShadow(nullptr);
        return;
    }
    setShadow(shadowFor(m_colours, c->isActive() ? 1.0 : Tokens::InactiveShadow));
}

void Decoration::updateButtonsSoon()
{
    if (m_buttonsPending) {
        return;
    }
    m_buttonsPending = true;
    QTimer::singleShot(0, this, [this]() {
        m_buttonsPending = false;
        updateButtons();
    });
}

void Decoration::updateButtons()
{
    KDecoration3::DecoratedWindow *c = window();
    if (!c || !m_left || !m_right) {
        return;
    }
    const qreal scale = c->nextScale();
    auto snap = [scale](qreal v) {
        return KDecoration3::snapToPixelGrid(v, scale);
    };

    if (hidesBar()) {
        // No bar: the buttons cannot be seen, so they must not be hit either.
        const auto all = m_left->buttons() + m_right->buttons();
        for (KDecoration3::DecorationButton *b : all) {
            if (auto *button = qobject_cast<Button *>(b)) {
                button->setPadding(QMarginsF());
                button->setGeometry(QRectF());
            }
        }
        m_iconRect = QRectF();
        m_titleRect = QRectF();
        return;
    }

    const qreal h = borderTop();
    const qreal width = size().width();
    const Qt::Edges edges = touchingEdges();
    // Against the top of the screen (maximized), the buttons reach up to it and the outer ones to the sides, so
    // throwing the mouse into the corner hits close (Fitts); they look the same.
    const bool top = edges & Qt::TopEdge;
    const qreal buttonTop = snap((h - Tokens::ButtonHeight) / 2);
    const qreal buttonHeight = snap(Tokens::ButtonHeight);
    const qreal gap = snap(Tokens::GapTitleOnly);

    auto place = [&](KDecoration3::DecorationButtonGroup *group, bool right) {
        const auto buttons = group->buttons();
        QList<Button *> shown;
        for (KDecoration3::DecorationButton *b : buttons) {
            if (auto *button = qobject_cast<Button *>(b); button && button->isVisible()) {
                shown << button;
            }
        }
        for (Button *button : std::as_const(shown)) {
            const bool menu = button->type() == KDecoration3::DecorationButtonType::Menu;
            const bool spacer = button->type() == KDecoration3::DecorationButtonType::Spacer;
            // The icon button is the size of the menu button of the BugOS apps (32 x 30), so the 16 px icon sits
            // at 14 px from the edge, as in the canvas.
            const qreal w = snap(menu ? Tokens::MenuButtonWidth : (spacer ? Tokens::ButtonWidth / 2 : Tokens::ButtonWidth));
            QMarginsF pad(0, top ? buttonTop : 0, 0, top ? h - buttonTop - buttonHeight : 0);
            if (right && button == shown.last() && (edges & Qt::RightEdge)) {
                pad.setRight(snap(Tokens::PadRight));
            }
            if (!right && button == shown.first() && (edges & Qt::LeftEdge)) {
                pad.setLeft(snap(Tokens::PadLeftTitleOnly - (Tokens::MenuButtonWidth - Tokens::AppIcon) / 2));
            }
            button->setPadding(pad);
            button->setGeometry(QRectF(QPointF(0, 0), QSizeF(w + pad.left() + pad.right(), buttonHeight + pad.top() + pad.bottom())));
        }
        group->setSpacing(right ? 0 : snap(4));   // (touching, as in the BugOS apps: no dead strip between two buttons)
        const qreal y = top ? 0 : buttonTop;
        if (right) {
            const qreal edge = (edges & Qt::RightEdge) ? width : width - snap(Tokens::PadRight);
            // (Not the width of the group: that has the room next to a last button that is not shown.)
            qreal row = 0;
            for (const Button *button : std::as_const(shown)) {
                row += button->size().width();
            }
            group->setPos(QPointF(snap(edge - row), y));
        } else {
            const qreal start = (edges & Qt::LeftEdge) ? 0 : snap(Tokens::PadLeftTitleOnly - (Tokens::MenuButtonWidth - Tokens::AppIcon) / 2);
            group->setPos(QPointF(start, y));
        }
        return shown;
    };
    const QList<Button *> left = place(m_left, false);
    const QList<Button *> right = place(m_right, true);

    // The title: after the icon (or the last button on the left), before the first button on the right.
    qreal titleLeft = snap(Tokens::PadLeftTitleOnly);
    m_iconRect = QRectF();
    if (!left.isEmpty()) {
        const Button *last = left.last();
        const QRectF v = last->visual();
        if (last->type() == KDecoration3::DecorationButtonType::Menu) {
            m_iconRect = QRectF(v.center() - QPointF(Tokens::AppIcon / 2, Tokens::AppIcon / 2), QSizeF(Tokens::AppIcon, Tokens::AppIcon));
            titleLeft = snap(m_iconRect.right() + Tokens::GapTitleOnly);
        } else {
            titleLeft = snap(v.right() + Tokens::GapTitleOnly);
        }
    }
    qreal titleRight = width - snap(Tokens::PadRight);
    if (!right.isEmpty()) {
        titleRight = right.first()->visual().left() - gap;
    }
    m_titleRect = QRectF(titleLeft, 0, std::max<qreal>(0, titleRight - titleLeft), h);
    update();
}

void Decoration::paint(QPainter *painter, const QRectF &repaintArea)
{
    KDecoration3::DecoratedWindow *c = window();
    if (!painter || !c) {
        return;
    }
    const qreal scale = c->scale() > 0 ? c->scale() : 1.0;
    const bool maximized = isMaximized();
    const Qt::Edges edges = touchingEdges();
    const qreal r = KDecoration3::snapToPixelGrid(Tokens::WindowRadius - Tokens::Outline, scale);

    // A frame at the sides and bottom (only when someone picked a border size): the window colour, round below.
    if (borderLeft() > 0 || borderRight() > 0 || borderBottom() > 0) {
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing, true);
        painter->setPen(Qt::NoPen);
        painter->setBrush(m_colours.bar);
        const QRectF frame = rect();
        const qreal rb = (maximized || (edges & Qt::BottomEdge)) ? 0 : r;
        QPainterPath path;
        path.setFillRule(Qt::WindingFill);
        path.addRoundedRect(frame, rb, rb);
        path.addRect(QRectF(frame.left(), frame.top(), frame.width(), frame.height() / 2));
        painter->drawPath(path.simplified());
        painter->restore();
    }

    if (hidesBar() || borderTop() <= 0) {
        return;
    }

    BarLook bar;
    bar.size = QSizeF(size().width(), borderTop());
    bar.active = c->isActive();
    bar.radius = r;
    bar.roundTop = !maximized && !(edges & Qt::TopEdge);
    bar.roundTopLeft = !(edges & Qt::LeftEdge);
    bar.roundTopRight = !(edges & Qt::RightEdge);
    bar.roundBottom = c->isShaded() && !maximized && !(edges & Qt::BottomEdge);
    bar.caption = c->caption();
    bar.titleRect = m_titleRect;
    bar.font = titleFont(settings()->font(), painter->device());
    // The line under the bar is for other apps only (the canvas, step 2, 'other app'). A BugOS app that does not
    // draw its own bar yet has its own header row right under this one, in the same colour: no line between them.
    bar.hairline = Tokens::Hairline && !OwnBarList::isBugOSApp(c->windowClass());
    // The icon is painted by its button (the window menu), not here.
    paintBar(*painter, bar, m_colours);

    if (m_left) {
        m_left->paint(painter, repaintArea);
    }
    if (m_right) {
        m_right->paint(painter, repaintArea);
    }
}

} // namespace BugOS

#include "decoration.moc"
