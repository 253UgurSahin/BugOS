// OutputOrder: the monitors in the order KWin keeps them, the main one first (Settings > Display > Make main screen).
//
// Qt does not know which monitor is the main one on Wayland: QGuiApplication::primaryScreen() is the first one KWin
// announced, whatever you chose. KWin tells it with a small protocol of its own, kde_output_order_v1, which Plasma's shell
// listens to as well: the event 'output' with a name for every monitor, then 'done', again after every change. That is all
// there is to it, so the shell reads it over a connection of its own, without another library or generated code.
#pragma once

#include <QByteArray>
#include <QLocalSocket>
#include <QObject>
#include <QStringList>

class OutputOrder : public QObject
{
    Q_OBJECT
public:
    explicit OutputOrder(QObject *parent = nullptr);
    // Listen to the compositor of this session ($WAYLAND_DISPLAY). Waits a moment for its first answer, so the order is
    // known before the taskbar is made. Without a compositor, or with one that does not know the protocol, names() stays
    // empty.
    void start();
    QStringList names() const { return m_names; }

Q_SIGNALS:
    void changed();

private:
    void connectToCompositor();
    void read();
    void handle(quint32 object, quint16 opcode, const QByteArray &body);
    void send(quint32 object, quint16 opcode, const QByteArray &body);

    QLocalSocket m_socket;
    QString m_path;
    QByteArray m_buffer;   // what came in and is not a whole message yet
    QStringList m_next;    // the names since the last 'done'
    QStringList m_names;
};
