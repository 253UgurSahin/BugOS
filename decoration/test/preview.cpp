// decoration-preview: loads the built plugin (org.bugos.decoration.so) the way KWin does, through KDecoration's
// bridge, and draws windows with it: the title bar from the plugin's own paint(), the shadow texture, the outline and
// the corner clipping laid out the way KWin lays them out. Also drives the plugin like KWin does (hover, press,
// maximize, tile, activate, a colour scheme change), so it doubles as a smoke test that can run under ASan.
//
// Usage: QT_QPA_PLATFORM=offscreen decoration-preview <plugin.so> <color-schemes dir> <out dir>
// Writes PNGs to <out dir> and prints one 'OK'/'FAIL' line per check; exits 1 when a check fails.
#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/Decoration>
#include <KDecoration3/DecorationButton>
#include <KDecoration3/DecorationSettings>
#include <KDecoration3/DecorationShadow>
#include <KDecoration3/Private/DecoratedWindowPrivate>
#include <KDecoration3/Private/DecorationBridge>
#include <KDecoration3/Private/DecorationSettingsPrivate>

#include <KPluginFactory>

#include <QDir>
#include <QFile>
#include <QFontDatabase>
#include <QGuiApplication>
#include <QHoverEvent>
#include <QImage>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPluginLoader>
#include <QTextStream>

#include "bugos_tokens.h"
#include "palette.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace
{

int failures = 0;

void check(bool ok, const QString &what)
{
    std::printf("%s %s\n", ok ? "OK  " : "FAIL", qPrintable(what));
    std::fflush(stdout);
    if (!ok) {
        ++failures;
    }
}

// A KDE colour scheme file: the colours KWin hands a decoration (the Header set, as KWin's DecorationPalette).
struct Scheme {
    QString name;
    QColor bar, barInactive, fg, fgInactive, view, viewText;
    QColor otherTitle;   // [WM] inactiveForeground, the theme's colour for the title of another window; KWin does not give this one
};

QColor readColour(const QHash<QString, QString> &values, const QString &key)
{
    const QStringList parts = values.value(key).split(QLatin1Char(','));
    if (parts.size() < 3) {
        return QColor();
    }
    return QColor(parts[0].trimmed().toInt(), parts[1].trimmed().toInt(), parts[2].trimmed().toInt());
}

Scheme readScheme(const QString &dir, const QString &name)
{
    QFile f(dir + QLatin1Char('/') + name + QStringLiteral(".colors"));
    Scheme s;
    s.name = name;
    if (!f.open(QIODevice::ReadOnly)) {
        check(false, QStringLiteral("colour scheme %1 can be read").arg(name));
        return s;
    }
    QHash<QString, QString> values;
    QString group;
    QTextStream in(&f);
    while (!in.atEnd()) {
        const QString line = in.readLine().trimmed();
        if (line.startsWith(QLatin1Char('['))) {
            group = line;
        } else if (const qsizetype eq = line.indexOf(QLatin1Char('=')); eq > 0) {
            values.insert(group + line.left(eq), line.mid(eq + 1));
        }
    }
    s.bar = readColour(values, QStringLiteral("[Colors:Header]BackgroundNormal"));
    s.fg = readColour(values, QStringLiteral("[Colors:Header]ForegroundNormal"));
    s.barInactive = readColour(values, QStringLiteral("[Colors:Header][Inactive]BackgroundNormal"));
    s.fgInactive = readColour(values, QStringLiteral("[Colors:Header][Inactive]ForegroundNormal"));
    if (!s.barInactive.isValid()) {
        s.barInactive = s.bar;
    }
    if (!s.fgInactive.isValid()) {
        s.fgInactive = s.fg;
    }
    s.view = readColour(values, QStringLiteral("[Colors:View]BackgroundNormal"));
    s.viewText = readColour(values, QStringLiteral("[Colors:View]ForegroundNormal"));
    s.otherTitle = readColour(values, QStringLiteral("[WM]inactiveForeground"));
    return s;
}

struct WindowState {
    QString caption = QStringLiteral("Downloads · Dolphin");
    QString windowClass = QStringLiteral("dolphin org.kde.dolphin");
    QIcon icon;
    bool active = true;
    bool maximizedH = false;
    bool maximizedV = false;
    bool modal = false;
    bool closeable = true;
    bool maximizeable = true;
    bool minimizeable = true;
    Qt::Edges edges;
    qreal width = 558;
    qreal height = 120;
    qreal scale = 1;
    Scheme scheme;
    QColor content; // the app's content under the bar; invalid: the scheme's view colour
};

class PreviewWindow : public QObject, public KDecoration3::DecoratedWindowPrivateV4
{
public:
    PreviewWindow(KDecoration3::DecoratedWindow *client, KDecoration3::Decoration *decoration, const WindowState &state)
        : KDecoration3::DecoratedWindowPrivateV4(client, decoration)
        , s(state)
    {
    }

    WindowState s;
    int closes = 0;
    int minimizes = 0;
    int maximizes = 0;
    int menus = 0;

    // KWin's DecoratedWindowImpl emits these on the DecoratedWindow.
    void setActive(bool a)
    {
        s.active = a;
        Q_EMIT window()->activeChanged(a);
    }
    void setMaximized(bool m)
    {
        s.maximizedH = s.maximizedV = m;
        Q_EMIT window()->maximizedHorizontallyChanged(m);
        Q_EMIT window()->maximizedVerticallyChanged(m);
        Q_EMIT window()->maximizedChanged(m);
    }
    void setEdges(Qt::Edges e)
    {
        s.edges = e;
        Q_EMIT window()->adjacentScreenEdgesChanged(e);
    }
    void setScheme(const Scheme &scheme)
    {
        s.scheme = scheme;
        Q_EMIT window()->paletteChanged(palette());
    }
    void setCloseable(bool can)
    {
        s.closeable = can;
        Q_EMIT window()->closeableChanged(can);
    }
    void setMaximizeable(bool can)
    {
        s.maximizeable = can;
        Q_EMIT window()->maximizeableChanged(can);
    }
    void setMinimizeable(bool can)
    {
        s.minimizeable = can;
        Q_EMIT window()->minimizeableChanged(can);
    }
    void setCaption(const QString &c)
    {
        s.caption = c;
        Q_EMIT window()->captionChanged(c);
    }

    bool isActive() const override { return s.active; }
    QString caption() const override { return s.caption; }
    bool isOnAllDesktops() const override { return false; }
    bool isShaded() const override { return false; }
    QIcon icon() const override { return s.icon; }
    bool isMaximized() const override { return s.maximizedH && s.maximizedV; }
    bool isMaximizedHorizontally() const override { return s.maximizedH; }
    bool isMaximizedVertically() const override { return s.maximizedV; }
    bool isKeepAbove() const override { return false; }
    bool isKeepBelow() const override { return false; }
    bool isExcludedFromCapture() const override { return false; }
    bool isCloseable() const override { return s.closeable; }
    bool isMaximizeable() const override { return s.maximizeable; }
    bool isMinimizeable() const override { return s.minimizeable; }
    bool providesContextHelp() const override { return false; }
    bool isModal() const override { return s.modal; }
    bool isShadeable() const override { return false; }
    bool isMoveable() const override { return true; }
    bool isResizeable() const override { return true; }
    qreal width() const override { return s.width; }
    qreal height() const override { return s.height; }
    QSizeF size() const override { return QSizeF(s.width, s.height); }
    QPalette palette() const override
    {
        QPalette p;
        p.setColor(QPalette::Window, s.scheme.bar);
        p.setColor(QPalette::WindowText, s.scheme.fg);
        return p;
    }
    QColor color(KDecoration3::ColorGroup group, KDecoration3::ColorRole role) const override
    {
        const bool active = group == KDecoration3::ColorGroup::Active;
        switch (role) {
        case KDecoration3::ColorRole::Frame:
        case KDecoration3::ColorRole::TitleBar:
            return active ? s.scheme.bar : s.scheme.barInactive;
        case KDecoration3::ColorRole::Foreground:
            return active ? s.scheme.fg : s.scheme.fgInactive;
        }
        return QColor();
    }
    Qt::Edges adjacentScreenEdges() const override { return s.edges; }
    qreal scale() const override { return s.scale; }
    qreal nextScale() const override { return s.scale; }
    QString windowClass() const override { return s.windowClass; }
    bool hasApplicationMenu() const override { return false; }
    bool isApplicationMenuActive() const override { return false; }
    QString applicationMenuServiceName() const override { return QString(); }
    QString applicationMenuObjectPath() const override { return QString(); }

    void requestShowToolTip(const QString &) override {}
    void requestHideToolTip() override {}
    void requestClose() override { ++closes; }
    void requestToggleMaximization(Qt::MouseButtons) override { ++maximizes; }
    void requestMinimize() override { ++minimizes; }
    void requestContextHelp() override {}
    void requestToggleOnAllDesktops() override {}
    void requestToggleShade() override {}
    void requestToggleKeepAbove() override {}
    void requestToggleKeepBelow() override {}
    void requestToggleExcludeFromCapture() override {}
    void requestShowWindowMenu(const QRect &) override { ++menus; }
    void showApplicationMenu(int) override {}
    void requestShowApplicationMenu(const QRect &, int) override {}
    void popup(const KDecoration3::Positioner &, QMenu *) override {}
};

class PreviewSettings : public KDecoration3::DecorationSettingsPrivateV2
{
public:
    explicit PreviewSettings(KDecoration3::DecorationSettings *parent)
        : KDecoration3::DecorationSettingsPrivateV2(parent)
    {
        setGridUnit(10);
        setSmallSpacing(2);
        setLargeSpacing(8);
    }
    bool isOnAllDesktopsAvailable() const override { return true; }
    bool isAlphaChannelSupported() const override { return true; }
    bool isCloseOnDoubleClickOnMenu() const override { return false; }
    bool isAlwaysShowExcludeFromCapture() const override { return false; }
    // kwinrc as BugOS sets it: the app icon left (M), minimize, maximize, close right (IAX). The preview changes these
    // (KWin's reconfigure) to see the buttons recreated.
    static inline QList<KDecoration3::DecorationButtonType> left = {KDecoration3::DecorationButtonType::Menu};
    static inline QList<KDecoration3::DecorationButtonType> right = {KDecoration3::DecorationButtonType::Minimize, KDecoration3::DecorationButtonType::Maximize,
                                                                     KDecoration3::DecorationButtonType::Close};
    static inline KDecoration3::BorderSize border = KDecoration3::BorderSize::None;
    static inline qreal fontPoints = BugOS::Tokens::TitleFontPoints;
    QList<KDecoration3::DecorationButtonType> decorationButtonsLeft() const override { return left; }
    QList<KDecoration3::DecorationButtonType> decorationButtonsRight() const override { return right; }
    KDecoration3::BorderSize borderSize() const override { return border; }
    // kdeglobals [WM] activeFont as BugOS sets it (build_files/style.sh): Inter 9.375 pt (12.5 px), weight 500.
    QFont font() const override
    {
        QFont f(QStringLiteral("Inter"));
        f.setPointSizeF(fontPoints);
        f.setWeight(QFont::Medium);
        return f;
    }
};

class PreviewBridge : public KDecoration3::DecorationBridge
{
public:
    WindowState next;
    PreviewWindow *last = nullptr;

    std::unique_ptr<KDecoration3::DecoratedWindowPrivate> createClient(KDecoration3::DecoratedWindow *client, KDecoration3::Decoration *decoration) override
    {
        auto w = std::make_unique<PreviewWindow>(client, decoration, next);
        last = w.get();
        return w;
    }
    std::unique_ptr<KDecoration3::DecorationSettingsPrivate> settings(KDecoration3::DecorationSettings *parent) override
    {
        return std::make_unique<PreviewSettings>(parent);
    }
};

struct Deco {
    KDecoration3::Decoration *decoration = nullptr;
    PreviewWindow *window = nullptr;
};

KPluginFactory *s_factory = nullptr;
PreviewBridge *s_bridge = nullptr;
std::shared_ptr<KDecoration3::DecorationSettings> s_settings;

// What KWin does with a decoration's next state: apply it (here at once; KWin waits for the client's configure).
void settle(KDecoration3::Decoration *d)
{
    for (int i = 0; i < 4; ++i) {
        QCoreApplication::processEvents();
        d->apply(d->nextState()->clone());
    }
}

Deco create(const WindowState &state, KDecoration3::Style style = KDecoration3::Style::Titled)
{
    s_bridge->next = state;
    const QVariantMap args{{QStringLiteral("bridge"), QVariant::fromValue(static_cast<KDecoration3::DecorationBridge *>(s_bridge))},
                           {QStringLiteral("style"), QVariant::fromValue(style)}};
    Deco d;
    d.decoration = s_factory->create<KDecoration3::Decoration>(nullptr, QVariantList{args});
    if (!d.decoration) {
        return d;
    }
    d.window = s_bridge->last;
    d.decoration->setSettings(s_settings);
    d.decoration->create();
    if (!d.decoration->init()) {
        delete d.decoration;
        d.decoration = nullptr;
        return d;
    }
    settle(d.decoration);
    return d;
}

QPainterPath rounded(const QRectF &r, qreal tl, qreal tr, qreal br, qreal bl)
{
    QPainterPath p;
    p.moveTo(r.left(), r.top() + tl);
    if (tl > 0) {
        p.arcTo(QRectF(r.left(), r.top(), 2 * tl, 2 * tl), 180, -90);
    }
    p.lineTo(r.right() - tr, r.top());
    if (tr > 0) {
        p.arcTo(QRectF(r.right() - 2 * tr, r.top(), 2 * tr, 2 * tr), 90, -90);
    }
    p.lineTo(r.right(), r.bottom() - br);
    if (br > 0) {
        p.arcTo(QRectF(r.right() - 2 * br, r.bottom() - 2 * br, 2 * br, 2 * br), 0, -90);
    }
    p.lineTo(r.left() + bl, r.bottom());
    if (bl > 0) {
        p.arcTo(QRectF(r.left(), r.bottom() - 2 * bl, 2 * bl, 2 * bl), 270, -90);
    }
    p.closeSubpath();
    return p;
}

// KWin's shadow item (kwin src/scene/shadowitem.cpp, buildQuads): the eight parts of the texture around the frame,
// corners at their size, edges stretched; when the window is too small for the corners they are cut in the middle.
void distributeHorizontally(QRectF &l, QRectF &r)
{
    if (l.right() > r.left()) {
        const qreal boundedRight = std::min(l.right(), r.right());
        const qreal boundedLeft = std::max(l.left(), r.left());
        const qreal half = (boundedRight - boundedLeft) / 2.0;
        l.setRight(boundedRight - half);
        r.setLeft(boundedLeft + half);
    }
}

void distributeVertically(QRectF &t, QRectF &b)
{
    if (t.bottom() > b.top()) {
        const qreal boundedBottom = std::min(t.bottom(), b.bottom());
        const qreal boundedTop = std::max(t.top(), b.top());
        const qreal half = (boundedBottom - boundedTop) / 2.0;
        t.setBottom(boundedBottom - half);
        b.setTop(boundedTop + half);
    }
}

void drawShadow(QPainter &p, const KDecoration3::DecorationShadow &shadow, const QRectF &frame)
{
    const QImage img = shadow.shadow();
    const QRectF outer = frame.marginsAdded(shadow.padding());
    const QSizeF tl = shadow.topLeftGeometry().size(), tr = shadow.topRightGeometry().size();
    const QSizeF br = shadow.bottomRightGeometry().size(), bl = shadow.bottomLeftGeometry().size();
    const QSizeF top = shadow.topGeometry().size(), right = shadow.rightGeometry().size();
    const QSizeF bottom = shadow.bottomGeometry().size(), left = shadow.leftGeometry().size();
    const qreal width = img.width();
    const qreal height = img.height();
    const qreal marginLeft = std::max({tl.width(), left.width(), bl.width()});
    const qreal marginTop = std::max({tl.height(), top.height(), tr.height()});

    QRectF tlr(outer.topLeft(), tl);
    QRectF trr(QPointF(outer.right() - tr.width(), outer.top()), tr);
    QRectF brr(QPointF(outer.right() - br.width(), outer.bottom() - br.height()), br);
    QRectF blr(QPointF(outer.left(), outer.bottom() - bl.height()), bl);
    distributeHorizontally(tlr, trr);
    distributeHorizontally(blr, brr);
    distributeVertically(tlr, blr);
    distributeVertically(trr, brr);
    auto quad = [&](const QRectF &target, const QRectF &source) {
        if (target.isValid() && source.isValid()) {
            p.drawImage(target, img, source);
        }
    };
    quad(tlr, QRectF(0, 0, tlr.width(), tlr.height()));
    quad(trr, QRectF(width - trr.width(), 0, trr.width(), trr.height()));
    quad(brr, QRectF(width - brr.width(), height - brr.height(), brr.width(), brr.height()));
    quad(blr, QRectF(0, height - blr.height(), blr.width(), blr.height()));

    QRectF t(QPointF(tlr.right(), outer.top()), QPointF(trr.left(), outer.top() + top.height()));
    QRectF r(QPointF(outer.right() - right.width(), trr.bottom()), QPointF(outer.right(), brr.top()));
    QRectF b(QPointF(blr.right(), outer.bottom() - bottom.height()), QPointF(brr.left(), outer.bottom()));
    QRectF l(QPointF(outer.left(), tlr.bottom()), QPointF(outer.left() + left.width(), blr.top()));
    distributeHorizontally(l, r);
    distributeVertically(t, b);
    quad(t, QRectF(marginLeft, 0, top.width(), t.height()));
    quad(r, QRectF(width - r.width(), marginTop, r.width(), right.height()));
    quad(b, QRectF(marginLeft, height - b.height(), bottom.width(), b.height()));
    quad(l, QRectF(0, marginTop, l.width(), left.height()));
}

// One window composed the way KWin composes it, on a backdrop; margin around it in logical pixels.
QImage render(const Deco &d, const QColor &backdrop, qreal margin = 72)
{
    KDecoration3::Decoration *deco = d.decoration;
    const qreal s = d.window->s.scale;
    const QMarginsF borders = deco->borders();
    const QSizeF frameSize(d.window->s.width + borders.left() + borders.right(), d.window->s.height + borders.top() + borders.bottom());
    const QSize logical = (frameSize + QSizeF(2 * margin, 2 * margin)).toSize();
    QImage img((QSizeF(logical) * s).toSize(), QImage::Format_ARGB32_Premultiplied);
    img.setDevicePixelRatio(s);
    img.fill(backdrop);
    QPainter p(&img);
    p.setRenderHint(QPainter::Antialiasing, true);
    p.setRenderHint(QPainter::SmoothPixmapTransform, true);
    const QRectF frame(QPointF(margin, margin), frameSize);
    if (const auto shadow = deco->shadow()) {
        drawShadow(p, *shadow, frame);
    }
    // The app's content, clipped by KWin to the decoration's border radius.
    const QRectF client = frame.marginsRemoved(borders);
    const KDecoration3::BorderRadius cr = deco->borderRadius();
    const QColor content = d.window->s.content.isValid() ? d.window->s.content : d.window->s.scheme.view;
    p.fillPath(rounded(client, cr.topLeft(), cr.topRight(), cr.bottomRight(), cr.bottomLeft()), content);
    // The decoration, painted as KWin does (its own painter, translated to the frame).
    p.save();
    p.translate(frame.topLeft());
    p.setClipRect(QRectF(QPointF(0, 0), frameSize));
    deco->paint(&p, QRectF(QPointF(0, 0), frameSize));
    p.restore();
    // KWin's outline: a ring of the given thickness just outside the frame.
    const KDecoration3::BorderOutline o = deco->borderOutline();
    if (!o.isNull()) {
        const qreal t = o.thickness();
        const KDecoration3::BorderRadius r = o.radius();
        auto grow = [t](qreal v) {
            return v > 0 ? v + t : 0;
        };
        QPainterPath ring = rounded(frame.adjusted(-t, -t, t, t), grow(r.topLeft()), grow(r.topRight()), grow(r.bottomRight()), grow(r.bottomLeft()));
        ring = ring.subtracted(rounded(frame, r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()));
        p.fillPath(ring, o.color());
    }
    p.end();
    return img;
}

KDecoration3::DecorationButton *buttonOf(const Deco &d, KDecoration3::DecorationButtonType type)
{
    const auto buttons = d.decoration->findChildren<KDecoration3::DecorationButton *>();
    for (KDecoration3::DecorationButton *b : buttons) {
        if (b->type() == type && b->isVisible()) {
            return b;
        }
    }
    return nullptr;
}

void hoverAt(const Deco &d, const QPointF &pos)
{
    QHoverEvent enter(QEvent::HoverEnter, pos, pos, QPointF(-1, -1));
    QCoreApplication::sendEvent(d.decoration, &enter);
    QHoverEvent move(QEvent::HoverMove, pos, pos, pos);
    QCoreApplication::sendEvent(d.decoration, &move);
    QCoreApplication::processEvents();
}

void leave(const Deco &d)
{
    QHoverEvent e(QEvent::HoverLeave, QPointF(-1, -1), QPointF(-1, -1), QPointF(-1, -1));
    QCoreApplication::sendEvent(d.decoration, &e);
    QCoreApplication::processEvents();
}

void mouse(const Deco &d, QEvent::Type type, const QPointF &pos)
{
    QMouseEvent e(type, pos, pos, Qt::LeftButton, type == QEvent::MouseButtonRelease ? Qt::NoButton : Qt::LeftButton, Qt::NoModifier);
    QCoreApplication::sendEvent(d.decoration, &e);
    QCoreApplication::processEvents();
}

// The canvas' stand-in for an app icon: a 16 px square, radius 4, in the yellow of TINTEN["geel"].
QIcon canvasIcon()
{
    QIcon icon;
    for (int s : {16, 24, 32, 48}) {
        QPixmap pm(s, s);
        pm.fill(Qt::transparent);
        QPainter p(&pm);
        p.setRenderHint(QPainter::Antialiasing);
        p.setPen(Qt::NoPen);
        p.setBrush(QColor(0xE8, 0xA3, 0x17));
        p.drawRoundedRect(QRectF(0, 0, s, s), s / 4.0, s / 4.0);
        p.end();
        icon.addPixmap(pm);
    }
    return icon;
}

QColor pixel(const QImage &img, const QPointF &logical)
{
    const qreal s = img.devicePixelRatio();
    return img.pixelColor(int(logical.x() * s), int(logical.y() * s));
}

bool near(const QColor &a, const QColor &b, int tolerance = 2)
{
    return std::abs(a.red() - b.red()) <= tolerance && std::abs(a.green() - b.green()) <= tolerance && std::abs(a.blue() - b.blue()) <= tolerance;
}

} // namespace

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    if (argc < 4) {
        std::fprintf(stderr, "usage: decoration-preview <plugin.so> <color-schemes dir> <out dir>\n");
        return 2;
    }
    for (const QString &font : QDir(QStringLiteral(BUGOS_FONTS)).entryList({QStringLiteral("*.ttf")})) {
        QFontDatabase::addApplicationFont(QStringLiteral(BUGOS_FONTS "/") + font);
    }
    // The list of apps with their own bar, as the plugin reads it (BUGOS_OWN_TITLE_BAR_LIST overrides the path).
    const QString ownList = QDir(QString::fromLocal8Bit(argv[3])).filePath(QStringLiteral("own-title-bar"));
    QDir().mkpath(QString::fromLocal8Bit(argv[3]));
    {
        QFile list(ownList);
        if (list.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            list.write("# test list\nbugos-help.desktop\n");
        }
    }
    qputenv("BUGOS_OWN_TITLE_BAR_LIST", QFile::encodeName(ownList));
    QPluginLoader loader(QString::fromLocal8Bit(argv[1]));
    s_factory = qobject_cast<KPluginFactory *>(loader.instance());
    check(s_factory != nullptr, QStringLiteral("the plugin loads as a KPluginFactory (%1)").arg(loader.errorString()));
    if (!s_factory) {
        return 1;
    }
    const QJsonObject meta = loader.metaData().value(QStringLiteral("MetaData")).toObject();
    check(meta.value(QStringLiteral("KPlugin")).toObject().value(QStringLiteral("Name")).toString() == QStringLiteral("BugOS"),
          QStringLiteral("metadata: the decoration is called BugOS"));
    check(meta.value(QStringLiteral("org.kde.kdecoration3")).toObject().value(QStringLiteral("recommendedBorderSize")).toString() == QStringLiteral("None"),
          QStringLiteral("metadata: recommended border size None (resize at the invisible edge)"));

    PreviewBridge bridge;
    s_bridge = &bridge;
    s_settings = std::make_shared<KDecoration3::DecorationSettings>(&bridge);
    const QString schemes = QString::fromLocal8Bit(argv[2]);
    const QDir out(QString::fromLocal8Bit(argv[3]));
    QDir().mkpath(out.path());

    struct Theme {
        const char *name;
        Scheme scheme;
        QColor backdrop;
        const BugOS::Tokens::ColourSet *tokens;
    };
    // The expected colours are the design tokens (bugos_ui.py KLEUREN / ZWART, via the generated header); the
    // backdrops are only something to put the window on.
    const QList<Theme> themes = {
        {"light", readScheme(schemes, QStringLiteral("BugOSLight")), QColor(0xE9, 0xE7, 0xE6), &BugOS::Tokens::Light},
        {"dark", readScheme(schemes, QStringLiteral("BugOSDark")), QColor(0x2A, 0x2C, 0x33), &BugOS::Tokens::Dark},
        {"black", readScheme(schemes, QStringLiteral("BugOSBlack")), QColor(0x2A, 0x2C, 0x33), &BugOS::Tokens::Black},
    };
    for (const Theme &theme : themes) {
        check(theme.scheme.bar == BugOS::rgb(theme.tokens->achter) && theme.scheme.fg == BugOS::rgb(theme.tokens->tekst),
              QStringLiteral("colour scheme %1: [Colors:Header] is the bar and title colour of the tokens").arg(theme.scheme.name));
    }

    const QIcon icon = canvasIcon();
    for (const Theme &theme : themes) {
        for (qreal scale : {1.0, 1.25, 1.5, 2.0}) {
            WindowState st;
            st.scheme = theme.scheme;
            st.icon = icon;
            st.scale = scale;
            Deco d = create(st);
            check(d.decoration != nullptr, QStringLiteral("%1 %2x: the decoration is created").arg(theme.name).arg(scale));
            if (!d.decoration) {
                continue;
            }
            const QString tag = QStringLiteral("%1-%2x").arg(QLatin1String(theme.name)).arg(scale);
            const qreal top = d.decoration->borderTop();
            check(std::abs(top - 38) < 1, QStringLiteral("%1: the bar is 38 px (%2)").arg(tag).arg(top));
            check(d.decoration->borderLeft() == 0 && d.decoration->borderRight() == 0 && d.decoration->borderBottom() == 0,
                  QStringLiteral("%1: no frame at the sides and bottom").arg(tag));
            const auto cr = d.decoration->borderRadius();
            check(cr.topLeft() == 0 && cr.topRight() == 0 && cr.bottomLeft() > 8 && cr.bottomRight() > 8,
                  QStringLiteral("%1: KWin rounds the bottom corners of the content").arg(tag));
            const auto outline = d.decoration->borderOutline();
            check(!outline.isNull() && near(outline.color(), BugOS::rgb(theme.tokens->outline), 0) && outline.radius().topLeft() > 8 && outline.radius().bottomRight() > 8,
                  QStringLiteral("%1: 1 px outline in %2 around all four round corners").arg(tag, BugOS::rgb(theme.tokens->outline).name()));
            // The outline and the hairline are whole device pixels, rounded down: 1 at 100-175 %, 2 at 200 %.
            const qreal edge = std::max<qreal>(1, std::floor(scale));
            check(std::abs(outline.thickness() * scale - edge) < 0.01, QStringLiteral("%1: the outline is %2 device px").arg(tag).arg(edge));
            check(theme.scheme.name == QStringLiteral("BugOSBlack") ? !d.decoration->shadow() : bool(d.decoration->shadow()),
                  QStringLiteral("%1: shadow %2").arg(tag, theme.scheme.name == QStringLiteral("BugOSBlack") ? QStringLiteral("none (true black)") : QStringLiteral("present")));

            const qreal m = 72;
            QImage img = render(d, theme.backdrop, m);
            img.save(out.filePath(QStringLiteral("other-%1.png").arg(tag)));
            auto *min = buttonOf(d, KDecoration3::DecorationButtonType::Minimize);
            auto *max = buttonOf(d, KDecoration3::DecorationButtonType::Maximize);
            auto *close = buttonOf(d, KDecoration3::DecorationButtonType::Close);
            auto *menu = buttonOf(d, KDecoration3::DecorationButtonType::Menu);
            check(min && max && close && menu, QStringLiteral("%1: icon, minimize, maximize and close are there").arg(tag));
            if (!(min && max && close && menu)) {
                continue;
            }
            if (scale == 1.0) {
                // The canvas, 'other app': buttons 32 x 26 at x 436, 478 and 520 in a 558 px bar, icon at 14, 11.
                check(min->geometry() == QRectF(436, 6, 32, 26) && max->geometry() == QRectF(478, 6, 32, 26) && close->geometry() == QRectF(520, 6, 32, 26),
                      QStringLiteral("%1: buttons where the canvas has them (%2, %3, %4)")
                          .arg(tag)
                          .arg(min->geometry().x())
                          .arg(max->geometry().x())
                          .arg(close->geometry().x()));
                check(menu->geometry() == QRectF(8, 6, 28, 26), QStringLiteral("%1: the icon button is 28 x 26 at 8, so the icon is at 14").arg(tag));
            }
            check(near(pixel(img, QPointF(m + 200, m + 4)), BugOS::rgb(theme.tokens->achter)), QStringLiteral("%1: the bar is %2").arg(tag, BugOS::rgb(theme.tokens->achter).name()));
            check(near(pixel(img, QPointF(m + 200, m + top - 0.3)), BugOS::rgb(theme.tokens->rand)), QStringLiteral("%1: the hairline under the bar is %2").arg(tag, BugOS::rgb(theme.tokens->rand).name()));
            {
                // Count the device rows of the hairline at the bottom of the bar.
                const int x = int((m + 200) * scale);
                int rows = 0;
                for (int y = int(std::lround((m + top) * scale)) - 1; y > 0 && near(img.pixelColor(x, y), BugOS::rgb(theme.tokens->rand)); --y) {
                    ++rows;
                }
                check(rows == int(edge), QStringLiteral("%1: the hairline is %2 device px (%3)").arg(tag).arg(edge).arg(rows));
            }
            check(near(pixel(img, QPointF(m + 22, m + 19)), QColor(0xE8, 0xA3, 0x17), 6), QStringLiteral("%1: the app icon is drawn at 14..30").arg(tag));
            // The middle of the minimize line: the glyph colour, crisp (whole device pixels).
            const QPointF minCentre = min->geometry().center();
            check(near(pixel(img, QPointF(m, m) + minCentre), BugOS::rgb(theme.tokens->tekst2), 3),
                  QStringLiteral("%1: minimize glyph in %2 (%3)").arg(tag, BugOS::rgb(theme.tokens->tekst2).name(), pixel(img, QPointF(m, m) + minCentre).name()));

            // Hover and press, the way KWin passes the pointer on.
            hoverAt(d, minCentre + QPointF(0, -9));
            QImage hover = render(d, theme.backdrop, m);
            hover.save(out.filePath(QStringLiteral("hover-min-%1.png").arg(tag)));
            check(near(pixel(hover, QPointF(m, m) + minCentre + QPointF(-12, -9)), BugOS::rgb(theme.tokens->knop_hover)), QStringLiteral("%1: minimize on hover is %2").arg(tag, BugOS::rgb(theme.tokens->knop_hover).name()));
            check(near(pixel(hover, QPointF(m, m) + minCentre), BugOS::rgb(theme.tokens->tekst), 3), QStringLiteral("%1: its glyph turns %2").arg(tag, BugOS::rgb(theme.tokens->tekst).name()));
            hoverAt(d, max->geometry().center() + QPointF(0, -9));
            render(d, theme.backdrop, m).save(out.filePath(QStringLiteral("hover-max-%1.png").arg(tag)));
            hoverAt(d, close->geometry().center() + QPointF(0, -9));
            QImage hoverClose = render(d, theme.backdrop, m);
            hoverClose.save(out.filePath(QStringLiteral("hover-close-%1.png").arg(tag)));
            check(near(pixel(hoverClose, QPointF(m, m) + close->geometry().center() + QPointF(-12, -9)), BugOS::rgb(theme.tokens->knop_hoofd)),
                  QStringLiteral("%1: close on hover is %2").arg(tag, BugOS::rgb(theme.tokens->knop_hoofd).name()));
            mouse(d, QEvent::MouseButtonPress, close->geometry().center());
            render(d, theme.backdrop, m).save(out.filePath(QStringLiteral("pressed-close-%1.png").arg(tag)));
            mouse(d, QEvent::MouseButtonRelease, close->geometry().center());
            QCoreApplication::processEvents();
            check(d.window->closes == 1, QStringLiteral("%1: a click on close asks KWin to close the window").arg(tag));
            // KDecoration hands a press to the hovered button, like KWin moves the pointer there first.
            for (auto *b : {min, max, menu}) {
                hoverAt(d, b->geometry().center());
                mouse(d, QEvent::MouseButtonPress, b->geometry().center());
                mouse(d, QEvent::MouseButtonRelease, b->geometry().center());
            }
            QCoreApplication::processEvents();
            check(d.window->minimizes == 1 && d.window->maximizes == 1 && d.window->menus == 1,
                  QStringLiteral("%1: minimize, maximize and the icon (window menu) do their job").arg(tag));
            leave(d);

            // Not the active window: dimmed title and glyphs, a lighter shadow.
            const auto activeShadow = d.decoration->shadow();
            d.window->setActive(false);
            settle(d.decoration);
            QImage inactive = render(d, theme.backdrop, m);
            inactive.save(out.filePath(QStringLiteral("inactive-%1.png").arg(tag)));
            check(theme.scheme.name == QStringLiteral("BugOSBlack") || d.decoration->shadow() != activeShadow,
                  QStringLiteral("%1: an inactive window has a lighter shadow").arg(tag));
            d.window->setActive(true);

            // Maximized: square, no outline, no shadow; the buttons reach the top and right edge of the screen.
            d.window->setMaximized(true);
            d.window->setEdges(Qt::LeftEdge | Qt::TopEdge | Qt::RightEdge | Qt::BottomEdge);
            settle(d.decoration);
            render(d, theme.backdrop, m).save(out.filePath(QStringLiteral("maximized-%1.png").arg(tag)));
            const auto mr = d.decoration->borderRadius();
            check(mr.bottomLeft() == 0 && mr.bottomRight() == 0 && d.decoration->borderOutline().isNull() && !d.decoration->shadow(),
                  QStringLiteral("%1: maximized: square, no outline, no shadow").arg(tag));
            auto *closeMax = buttonOf(d, KDecoration3::DecorationButtonType::Close);
            check(closeMax && closeMax->contains(QPointF(d.decoration->size().width() - 1, 0)),
                  QStringLiteral("%1: maximized: the very top-right corner pixel hits close").arg(tag));
            d.window->setMaximized(false);
            // Tiled to the left half: square where it touches the screen, round on the free side... none here.
            d.window->setEdges(Qt::LeftEdge | Qt::TopEdge | Qt::BottomEdge);
            settle(d.decoration);
            render(d, theme.backdrop, m).save(out.filePath(QStringLiteral("tiled-left-%1.png").arg(tag)));
            const auto to = d.decoration->borderOutline();
            check(!to.isNull() && to.radius().topLeft() == 0 && to.radius().bottomLeft() == 0 && to.radius().topRight() == 0,
                  QStringLiteral("%1: tiled left: square corners, outline kept").arg(tag));
            d.window->setEdges(Qt::LeftEdge);
            settle(d.decoration);
            const auto ql = d.decoration->borderOutline().radius();
            check(ql.topLeft() == 0 && ql.bottomLeft() == 0 && ql.topRight() > 8 && ql.bottomRight() > 8,
                  QStringLiteral("%1: against the left edge only: the right corners stay round").arg(tag));
            d.window->setEdges({});
            // A long title is cut off with an ellipsis before the buttons.
            d.window->setCaption(QStringLiteral("A very long document name that does not fit in the title bar at all, really not.txt — Kate"));
            settle(d.decoration);
            render(d, theme.backdrop, m).save(out.filePath(QStringLiteral("long-title-%1.png").arg(tag)));
            delete d.decoration;

            // An app that draws its own bar (on /usr/share/bugos/own-title-bar): no bar, the rest stays.
            WindowState own = st;
            own.windowClass = QStringLiteral("bugos-help bugos-help");
            own.caption = QStringLiteral("Help");
            Deco o = create(own);
            if (o.decoration) {
                check(o.decoration->borderTop() == 0, QStringLiteral("%1: own-title-bar app: no bar").arg(tag));
                const auto orad = o.decoration->borderRadius();
                check(orad.topLeft() > 8 && orad.topRight() > 8 && orad.bottomLeft() > 8 && !o.decoration->borderOutline().isNull()
                          && (theme.scheme.name == QStringLiteral("BugOSBlack") || o.decoration->shadow()),
                      QStringLiteral("%1: own-title-bar app: four round corners, outline and shadow").arg(tag));
                check(o.decoration->resizeOnlyBorders().top() > 0, QStringLiteral("%1: own-title-bar app: resize above the window too").arg(tag));
                render(o, theme.backdrop, m).save(out.filePath(QStringLiteral("own-bar-%1.png").arg(tag)));
                delete o.decoration;
            }
            // A second window of such an app that is not modal (say a Properties window opened with show()) gets no
            // bar either: KDecoration tells the decoration nothing about window types or parents, so the plugin
            // cannot tell it from the main window. That is the contract of the list (/usr/share/bugos/own-title-bar):
            // a listed app draws its own bar in every window that is not modal; tools/test_kwin_bugos.py checks it.
            {
                WindowState second = own;
                second.caption = QStringLiteral("Properties of firefox");
                second.width = 360;
                Deco s2 = create(second);
                if (s2.decoration) {
                    check(s2.decoration->borderTop() == 0, QStringLiteral("%1: a non-modal second window of a listed app gets no bar from KWin either").arg(tag));
                    delete s2.decoration;
                }
            }
            // A modal dialog of such an app keeps the bar.
            own.modal = true;
            Deco modal = create(own);
            if (modal.decoration) {
                check(std::abs(modal.decoration->borderTop() - 38) < 1, QStringLiteral("%1: its modal dialogs keep KWin's bar").arg(tag));
                delete modal.decoration;
            }
            // A BugOS app that does not draw its own bar yet (Task Manager today): KWin's bar, with no line under it,
            // because the app's own header row (in the window colour) follows right below. One surface per window.
            {
                WindowState app = st;
                app.windowClass = QStringLiteral("bugos-task-manager bugos-task-manager");
                app.caption = QStringLiteral("Task Manager");
                app.content = theme.scheme.bar;
                Deco tm = create(app);
                if (tm.decoration) {
                    const qreal tmTop = tm.decoration->borderTop();
                    const QImage tmImg = render(tm, theme.backdrop, m);
                    tmImg.save(out.filePath(QStringLiteral("bugos-app-%1.png").arg(tag)));
                    bool seamless = std::abs(tmTop - 38) < 1;
                    for (qreal y = tmTop - 2; y < tmTop + 2; y += 1 / scale) {
                        seamless = seamless && near(pixel(tmImg, QPointF(m + 200, m + y + 0.01)), BugOS::rgb(theme.tokens->achter));
                    }
                    check(seamless, QStringLiteral("%1: a BugOS app (bugos-task-manager) gets the bar with no line under it").arg(tag));
                    delete tm.decoration;
                }
            }
        }
    }

    // A small dialog, lower than the shadow's corners: KWin cuts the corners (see drawShadow); no seams or bands.
    for (const Theme &theme : themes) {
        WindowState st;
        st.scheme = theme.scheme;
        st.icon = icon;
        st.height = 40;
        st.width = 320;
        st.caption = QStringLiteral("Rename");
        Deco d = create(st);
        if (d.decoration) {
            render(d, theme.backdrop).save(out.filePath(QStringLiteral("small-dialog-%1.png").arg(QLatin1String(theme.name))));
            delete d.decoration;
        }
    }

    // The colour scheme changes while the window is open (light -> dark -> true black -> light): the bar follows at
    // once, no restart.
    {
        WindowState st;
        st.scheme = themes[0].scheme;
        st.icon = icon;
        Deco d = create(st);
        QStringList seen;
        for (const Theme &theme : {themes[1], themes[2], themes[0]}) {
            d.window->setScheme(theme.scheme);
            settle(d.decoration);
            const QImage img = render(d, theme.backdrop, 72);
            img.save(out.filePath(QStringLiteral("switch-to-%1.png").arg(QLatin1String(theme.name))));
            check(near(pixel(img, QPointF(72 + 200, 72 + 4)), BugOS::rgb(theme.tokens->achter)) && near(d.decoration->borderOutline().color(), BugOS::rgb(theme.tokens->outline), 0),
                  QStringLiteral("live switch to %1: bar and outline follow").arg(QLatin1String(theme.name)));
        }
        // The contrast themes: everything in their own colours, also in a window that is not active (B344).
        for (const char *name : {"BugOSContrastNightSky", "BugOSContrastAquatic", "BugOSContrastDesert", "BugOSContrastDusk"}) {
            const Scheme contrast = readScheme(schemes, QLatin1String(name));
            d.window->setScheme(contrast);
            settle(d.decoration);
            const QPointF minimize = QPointF(72, 72) + buttonOf(d, KDecoration3::DecorationButtonType::Minimize)->geometry().center();
            const QImage active = render(d, QColor(0x55, 0x55, 0x55), 72);
            d.window->setActive(false);
            settle(d.decoration);
            const QImage inactive = render(d, QColor(0x55, 0x55, 0x55), 72);
            d.window->setActive(true);
            active.save(out.filePath(QStringLiteral("switch-to-%1.png").arg(QLatin1String(name))));
            inactive.save(out.filePath(QStringLiteral("switch-to-%1-inactive.png").arg(QLatin1String(name))));
            check(near(pixel(active, QPointF(72 + 200, 72 + 4)), contrast.bar) && near(pixel(active, minimize), contrast.fg)
                      && near(pixel(inactive, minimize), contrast.otherTitle),
                  QStringLiteral("live switch to %1: the window buttons are %2, and %3 in a window that is not active")
                      .arg(QLatin1String(name), pixel(active, minimize).name(), pixel(inactive, minimize).name()));
        }
        // Another colour scheme (Breeze Dark-like): the bar takes that scheme's colour.
        Scheme other;
        other.name = QStringLiteral("Other");
        other.bar = other.barInactive = QColor(0x2A, 0x2E, 0x32);
        other.fg = other.fgInactive = QColor(0xFC, 0xFC, 0xFC);
        other.view = QColor(0x1B, 0x1E, 0x20);
        d.window->setScheme(other);
        settle(d.decoration);
        const QImage img = render(d, QColor(0x55, 0x55, 0x55), 72);
        img.save(out.filePath(QStringLiteral("switch-to-other-scheme.png")));
        check(near(pixel(img, QPointF(72 + 200, 72 + 4)), other.bar), QStringLiteral("another colour scheme: the bar takes its colour"));
        // Hover and pressed must show on that bar (the BugOS dark knop_hover #2C2D32 would vanish on #2A2E32).
        auto apart = [](const QColor &a, const QColor &b) {
            return std::max({std::abs(a.red() - b.red()), std::abs(a.green() - b.green()), std::abs(a.blue() - b.blue())});
        };
        if (auto *min = buttonOf(d, KDecoration3::DecorationButtonType::Minimize)) {
            const QPointF probe = min->geometry().center() + QPointF(-12, -9);
            hoverAt(d, min->geometry().center());
            const QImage hovered = render(d, QColor(0x55, 0x55, 0x55), 72);
            hovered.save(out.filePath(QStringLiteral("switch-to-other-scheme-hover.png")));
            mouse(d, QEvent::MouseButtonPress, min->geometry().center());
            const QImage pressed = render(d, QColor(0x55, 0x55, 0x55), 72);
            mouse(d, QEvent::MouseButtonRelease, QPointF(-5, -5));
            leave(d);
            const QColor h = pixel(hovered, QPointF(72, 72) + probe);
            const QColor pr = pixel(pressed, QPointF(72, 72) + probe);
            check(apart(h, other.bar) >= 12 && apart(pr, h) >= 8,
                  QStringLiteral("another colour scheme: hover %1 and pressed %2 stand out on its bar %3").arg(h.name(), pr.name(), other.bar.name()));
            check(apart(pixel(img, QPointF(72 + 200, 72 + d.decoration->borderTop() - 0.3)), other.bar) >= 10,
                  QStringLiteral("another colour scheme: the hairline shows on its bar"));
        }
        delete d.decoration;
    }

    // A window can change what it can do while it is open: a dialog that fixes its size, a game that becomes resizable. The
    // buttons then take the same places as in a window that was like that from the start (B352).
    {
        using T = KDecoration3::DecorationButtonType;
        WindowState st;
        st.scheme = themes[0].scheme;
        const auto places = [](const Deco &d) {
            QStringList all;
            for (const auto &[name, type] : {std::pair("minimize", T::Minimize), std::pair("maximize", T::Maximize), std::pair("close", T::Close)}) {
                const auto *b = buttonOf(d, type);
                if (b && b->isVisible()) {
                    const QRectF g = b->geometry();
                    all << QStringLiteral("%1 %2,%3 %4x%5").arg(QLatin1String(name)).arg(g.x()).arg(g.y()).arg(g.width()).arg(g.height());
                }
            }
            return all.join(QLatin1String("; "));
        };
        for (int can = 0; can < 8; ++can) {   // every combination of close, maximize and minimize
            WindowState other = st;
            other.closeable = can & 1;
            other.maximizeable = can & 2;
            other.minimizeable = can & 4;
            Deco like = create(other);
            Deco d = create(st);
            const QString all = places(d);
            d.window->setCloseable(other.closeable);
            d.window->setMaximizeable(other.maximizeable);
            d.window->setMinimizeable(other.minimizeable);
            settle(d.decoration);
            const QString now = places(d);
            check(now == places(like), QStringLiteral("a window that changes what it can do: its buttons move (%1; expected %2)").arg(now, places(like)));
            check(can == 0 || now.endsWith(QLatin1String(" 520,6 32x26")), QStringLiteral("the last one stands at the edge (%1)").arg(now));
            like.window->setCloseable(true);
            like.window->setMaximizeable(true);
            like.window->setMinimizeable(true);
            settle(like.decoration);
            check(places(like) == all, QStringLiteral("and back: every button is there again (%1; expected %2)").arg(places(like), all));
            delete like.decoration;
            delete d.decoration;
        }
    }

    // KWin reconfigures (System Settings): other buttons, a border, a large title font. KDecoration deletes and
    // recreates the buttons; the decoration must follow without dangling pointers.
    {
        using T = KDecoration3::DecorationButtonType;
        WindowState st;
        st.scheme = themes[1].scheme;
        st.icon = icon;
        st.scale = 1.5;
        Deco d = create(st);
        Deco own;
        {
            WindowState o = st;
            o.windowClass = QStringLiteral("bugos-help bugos-help");
            own = create(o);
        }
        auto reconfigure = [&](const QString &name) {
            Q_EMIT s_settings->decorationButtonsLeftChanged(PreviewSettings::left);
            Q_EMIT s_settings->decorationButtonsRightChanged(PreviewSettings::right);
            Q_EMIT s_settings->borderSizeChanged(PreviewSettings::border);
            Q_EMIT s_settings->fontChanged(s_settings->font());
            Q_EMIT s_settings->reconfigured();
            settle(d.decoration);
            settle(own.decoration);
            render(d, themes[1].backdrop).save(out.filePath(QStringLiteral("reconfigure-%1.png").arg(name)));
        };
        PreviewSettings::left = {T::Menu, T::OnAllDesktops, T::Shade, T::KeepAbove, T::KeepBelow, T::ContextHelp, T::ExcludeFromCapture, T::Custom};
        PreviewSettings::right = {T::Spacer, T::ApplicationMenu, T::Minimize, T::Maximize, T::Close};
        reconfigure(QStringLiteral("all-buttons"));
        check(buttonOf(d, T::KeepAbove) && buttonOf(d, T::Close), QStringLiteral("reconfigure: every kind of button is there"));
        PreviewSettings::left = {};
        PreviewSettings::right = {};
        reconfigure(QStringLiteral("no-buttons"));
        check(!buttonOf(d, T::Close), QStringLiteral("reconfigure: no buttons"));
        PreviewSettings::left = {T::Menu};
        PreviewSettings::right = {T::Minimize, T::Maximize, T::Close};
        PreviewSettings::border = KDecoration3::BorderSize::Normal;
        reconfigure(QStringLiteral("border-normal"));
        check(d.decoration->borderLeft() > 0 && d.decoration->borderBottom() > 0 && d.decoration->borderRadius().bottomLeft() == 0,
              QStringLiteral("reconfigure: border size Normal gives a frame (rounded by the frame, not the content)"));
        PreviewSettings::border = KDecoration3::BorderSize::None;
        PreviewSettings::fontPoints = 24;
        reconfigure(QStringLiteral("large-font"));
        check(d.decoration->borderTop() > 38, QStringLiteral("reconfigure: a title font too big for 38 px makes the bar taller (%1)").arg(d.decoration->borderTop()));
        PreviewSettings::fontPoints = BugOS::Tokens::TitleFontPoints;
        reconfigure(QStringLiteral("back"));
        check(std::abs(d.decoration->borderTop() - 38) < 1 && own.decoration->borderTop() == 0, QStringLiteral("reconfigure: back to the BugOS look"));
        // Hover and click after the buttons were recreated.
        if (auto *close = buttonOf(d, T::Close)) {
            hoverAt(d, close->geometry().center());
            mouse(d, QEvent::MouseButtonPress, close->geometry().center());
            mouse(d, QEvent::MouseButtonRelease, close->geometry().center());
            QCoreApplication::processEvents();
            check(d.window->closes == 1, QStringLiteral("reconfigure: the recreated close button works"));
        }
        delete own.decoration;
        delete d.decoration;
    }

    // Many windows coming and going (KWin creates and deletes decorations all the time).
    for (int i = 0; i < 200; ++i) {
        WindowState st;
        st.scheme = themes[i % 3].scheme;
        st.active = i % 2;
        Deco d = create(st);
        if (d.decoration) {
            d.window->setActive(!st.active);
            settle(d.decoration);
            delete d.decoration;
        }
    }
    check(true, QStringLiteral("200 decorations created and deleted"));

    std::printf("%s\n", failures ? "decoration-preview: FAILED" : "decoration-preview: all checks passed");
    return failures ? 1 : 0;
}
