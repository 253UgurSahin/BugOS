#include "button.h"

#include "decoration.h"
#include "painter.h"

#include <KDecoration3/DecoratedWindow>

#include <QDBusConnection>
#include <QDBusMessage>
#include <QPainter>
#include <QTimer>
#include <QVariant>

namespace BugOS
{

using KDecoration3::DecorationButtonType;

Button::Button(DecorationButtonType type, Decoration *decoration, QObject *parent)
    : KDecoration3::DecorationButton(type, decoration, parent)
{
    KDecoration3::DecoratedWindow *c = decoration->window();
    // A button for something the window cannot do is not shown at all (a dialog of a fixed size has no maximize),
    // like Windows. KDecoration only greys it out.
    switch (type) {
    case DecorationButtonType::Close:
        setVisible(c->isCloseable());
        connect(c, &KDecoration3::DecoratedWindow::closeableChanged, this, &Button::setVisible);
        break;
    case DecorationButtonType::Maximize:
        setVisible(c->isMaximizeable());
        connect(c, &KDecoration3::DecoratedWindow::maximizeableChanged, this, &Button::setVisible);
        watchHover();
        break;
    case DecorationButtonType::Minimize:
        setVisible(c->isMinimizeable());
        connect(c, &KDecoration3::DecoratedWindow::minimizeableChanged, this, &Button::setVisible);
        break;
    case DecorationButtonType::Shade:
        setVisible(c->isShadeable());
        connect(c, &KDecoration3::DecoratedWindow::shadeableChanged, this, &Button::setVisible);
        break;
    case DecorationButtonType::Menu:
        connect(c, &KDecoration3::DecoratedWindow::iconChanged, this, [this]() {
            update();
        });
        break;
    default:
        break;
    }
}

Button::Button(QObject *parent, const QVariantList &args)
    : Button(args.at(0).value<DecorationButtonType>(), args.at(1).value<Decoration *>(), parent)
{
}

// The KWin script bugos_snaplayouts has the action (it knows the window's place); kglobalaccel, in KWin itself, runs it. So
// never wait for an answer here. Without the script (Settings > Multitasking) or without D-Bus nothing happens.
void Button::watchHover()
{
    m_rest = new QTimer(this);
    m_rest->setSingleShot(true);
    m_rest->setInterval(500);
    connect(m_rest, &QTimer::timeout, this, [this]() {
        if (!isHovered() || isPressed() || !decoration() || !decoration()->window()->isActive()) {
            return;
        }
        QDBusMessage call = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"), QStringLiteral("/component/kwin"),
                                                           QStringLiteral("org.kde.kglobalaccel.Component"), QStringLiteral("invokeShortcut"));
        call << QStringLiteral("BugOS Snap Layouts Pointer");
        QDBusConnection::sessionBus().send(call);
    });
    connect(this, &KDecoration3::DecorationButton::hoveredChanged, this, [this](bool hovered) {
        hovered ? m_rest->start() : m_rest->stop();
    });
    connect(this, &KDecoration3::DecorationButton::pressed, m_rest, &QTimer::stop);
}

KDecoration3::DecorationButton *Button::create(DecorationButtonType type, KDecoration3::Decoration *decoration, QObject *parent)
{
    auto *d = qobject_cast<Decoration *>(decoration);
    if (!d || type == DecorationButtonType::Custom) {
        return nullptr;
    }
    return new Button(type, d, parent);
}

static const Tokens::Glyph *glyphFor(DecorationButtonType type, bool checked)
{
    switch (type) {
    case DecorationButtonType::Minimize:
        return &Tokens::GlyphMinimize;
    case DecorationButtonType::Maximize:
        return checked ? &Tokens::GlyphRestore : &Tokens::GlyphMaximize;
    case DecorationButtonType::Close:
        return &Tokens::GlyphClose;
    case DecorationButtonType::ApplicationMenu:
        return &Tokens::GlyphMenu;
    case DecorationButtonType::OnAllDesktops:
        return &Tokens::GlyphOnAllDesktops;
    case DecorationButtonType::KeepAbove:
        return &Tokens::GlyphKeepAbove;
    case DecorationButtonType::KeepBelow:
        return &Tokens::GlyphKeepBelow;
    case DecorationButtonType::Shade:
        return checked ? &Tokens::GlyphKeepBelow : &Tokens::GlyphShade;
    case DecorationButtonType::ContextHelp:
        return &Tokens::GlyphContextHelp;
    case DecorationButtonType::ExcludeFromCapture:
        return &Tokens::GlyphExcludeFromCapture;
    default:
        return nullptr;
    }
}

void Button::paint(QPainter *painter, const QRectF &repaintArea)
{
    Q_UNUSED(repaintArea)
    auto *d = qobject_cast<Decoration *>(decoration());
    if (!d || !painter || !isVisible() || geometry().isEmpty() || d->hidesBar()) {
        return;
    }
    const QRectF rect = visual();
    if (type() == DecorationButtonType::Menu) {
        paintIcon(*painter, d->window()->icon(), rect);
        return;
    }
    ButtonLook look;
    look.glyph = glyphFor(type(), isChecked());
    look.rect = rect;
    look.close = type() == DecorationButtonType::Close;
    look.hovered = isHovered();
    look.pressed = isPressed();
    // A toggle that is on looks hovered; maximize and shade show it in their glyph instead.
    look.checked = isCheckable() && isChecked() && type() != DecorationButtonType::Maximize && type() != DecorationButtonType::Shade;
    look.enabled = isEnabled();
    paintButton(*painter, look, d->colours(), d->window()->isActive());
}

} // namespace BugOS
