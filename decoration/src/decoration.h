// BugOS's own KWin window decoration (org.bugos.decoration).
#pragma once

#include "palette.h"

#include <KDecoration3/Decoration>
#include <KDecoration3/DecorationButtonGroup>

#include <QPointer>
#include <QVariant>

namespace BugOS
{

class Decoration : public KDecoration3::Decoration
{
    Q_OBJECT

public:
    explicit Decoration(QObject *parent = nullptr, const QVariantList &args = QVariantList());
    ~Decoration() override;

    bool init() override;
    void paint(QPainter *painter, const QRectF &repaintArea) override;

    const Colours &colours() const
    {
        return m_colours;
    }
    // The window draws its own title bar (an app on /usr/share/bugos/own-title-bar): no bar here.
    bool hidesBar() const
    {
        return m_ownBar || style() == KDecoration3::Style::Shadow;
    }
    qreal barHeight() const;
    // The visible rect of the icon (the window menu button).
    QRectF iconRect() const
    {
        return m_iconRect;
    }

private:
    void reconfigure();
    void updateOwnBar();
    void updateColours();
    void updateBorders();
    void updateFrame();
    void updateShadow();
    void updateButtons();
    void updateButtonsSoon();

    bool isMaximized() const;
    Qt::Edges touchingEdges() const;

    QPointer<KDecoration3::DecorationButtonGroup> m_left;
    QPointer<KDecoration3::DecorationButtonGroup> m_right;
    Colours m_colours;
    bool m_ownBar = false;
    bool m_buttonsPending = false;
    QRectF m_iconRect;
    QRectF m_titleRect;
};

} // namespace BugOS
