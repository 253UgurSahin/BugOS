// NotificationSound: while the shell holds popups back (do not disturb, a fullscreen game or film, sharing your screen), the
// sounds of notifications are muted too, as Plasma's own notification applet does. An app plays that sound itself, so
// without this you heard a sound and saw nothing (B262).
//
// These are the streams with the role 'event', in every app ("System Sounds" in a mixer such as pavucontrol). WirePlumber has
// one volume and mute for all of them, in the metadata 'route-settings' (pw-metadata), and keeps it on disk. So the shell
// writes down on disk as well that it muted them, just before it does: when it stopped or crashed in the meantime, the next
// one gives the sound back as soon as it is no longer quiet. Did somebody else mute them, then they stay muted.
#pragma once

#include <QObject>
#include <QStringList>

#include <functional>

class QTimer;

class NotificationSound : public QObject
{
    Q_OBJECT
public:
    explicit NotificationSound(QObject *parent = nullptr);
    void setQuiet(bool quiet);

private:
    void next();    // a step towards what m_quiet asks, when there is something to do and nothing runs yet
    void mute(bool on);
    void later();   // WirePlumber does not answer (yet: it may start after the shell): try again
    // Run pw-metadata for the mute and volume of these sounds; done gets what it printed.
    void metadata(const QStringList &value, const std::function<void(const QString &)> &done);

    QTimer *m_retry;
    int m_tries = 0;
    bool m_quiet = false;
    bool m_known = false;     // setQuiet was called
    bool m_settled = false;   // quiet, and they are muted (by the shell or by somebody else)
    bool m_busy = false;
};
