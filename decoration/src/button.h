// One title bar button of the BugOS decoration: minimize, maximize, close, the app icon (window menu) and the rarer
// ones someone can add in KDE's settings.
#pragma once

#include <KDecoration3/DecorationButton>

#include <QMarginsF>
#include <QVariant>
#include <QRectF>

namespace BugOS
{

class Decoration;

class Button : public KDecoration3::DecorationButton
{
    Q_OBJECT

public:
    Button(KDecoration3::DecorationButtonType type, Decoration *decoration, QObject *parent = nullptr);
    // KPluginFactory: (type, decoration) in args.
    Button(QObject *parent, const QVariantList &args);

    static KDecoration3::DecorationButton *create(KDecoration3::DecorationButtonType type, KDecoration3::Decoration *decoration, QObject *parent);

    void paint(QPainter *painter, const QRectF &repaintArea) override;

    // The space around the visible button inside geometry(): a maximized window's buttons reach the edge of the
    // screen (easy to hit with the mouse), but look the same.
    void setPadding(const QMarginsF &padding)
    {
        m_padding = padding;
    }
    // The visible button: 32 x 26 (the icon button 28 x 26, with the 16 px icon in the middle).
    QRectF visual() const
    {
        return geometry().marginsRemoved(m_padding);
    }

private:
    QMarginsF m_padding;
};

} // namespace BugOS
