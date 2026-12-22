// KdeGlobaal: the settings of kdeglobals the shell follows itself, live:
// [KDE]
//   SingleClick              Settings > Accessibility > Mouse, "Double-click to open" off: one click opens a file
//                            or folder on the desktop, as in Files;
//   AnimationDurationFactor  Settings > Accessibility > Animation effects (0 = off; Light mode sets 0 too): the
//                            shell's own fades and slides are this many times their normal length, 0 = none.
// [General]
//   font                     Settings > Accessibility > Big letters: its size in points (0: not set). QML cannot follow this
//                            by itself: Qt.application.font stays as it was when the shell started (B206).
// KWin follows the same keys for its own effects. Read with KdeBestand (all layers, your own first).
#pragma once

#include <QObject>

class QFileSystemWatcher;

class KdeGlobaal : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool enkeleKlik READ enkeleKlik NOTIFY veranderd)
    Q_PROPERTY(double animatieFactor READ animatieFactor NOTIFY veranderd)
    Q_PROPERTY(double fontPoints READ fontPoints NOTIFY veranderd)
public:
    explicit KdeGlobaal(QObject *ouder = nullptr);

    bool enkeleKlik() const { return m_enkeleKlik; }
    double animatieFactor() const { return m_animatieFactor; }
    double fontPoints() const { return m_fontPoints; }

    // Read kdeglobals again; emits veranderd when a value changed.
    void lees();

Q_SIGNALS:
    void veranderd();

private:
    QFileSystemWatcher *m_wachter;
    bool m_enkeleKlik = false;
    double m_animatieFactor = 1.0;
    double m_fontPoints = 0.0;
};
