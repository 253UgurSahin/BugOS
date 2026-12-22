#include "outputorder.h"

#include <QDebug>
#include <QDeadlineTimer>
#include <QTimer>

#include <cstring>

namespace
{
// The Wayland wire format: 32-bit words in the byte order of the computer. A message is the object, then size << 16 | opcode,
// then the arguments; a text is its length with the closing zero, and the bytes, filled up to a whole word.
constexpr quint32 DISPLAY = 1, REGISTRY = 2, ORDER = 3;   // the objects: wl_display is always 1, the others are ours
constexpr int HEADER = 8;
constexpr int FIRST_ANSWER_MS = 300;
constexpr int RETRY_MS = 2000;

QByteArray word(quint32 value)
{
    return QByteArray(reinterpret_cast<const char *>(&value), sizeof value);
}

quint32 wordAt(const QByteArray &data, qsizetype place)
{
    quint32 value = 0;
    if (place + qsizetype(sizeof value) <= data.size())
        std::memcpy(&value, data.constData() + place, sizeof value);
    return value;
}

QByteArray textAt(const QByteArray &data, qsizetype place)
{
    const quint32 length = wordAt(data, place);   // with the closing zero
    return length > 0 && place + 4 + length <= quint64(data.size()) ? data.mid(place + 4, length - 1) : QByteArray();
}
}

OutputOrder::OutputOrder(QObject *parent)
    : QObject(parent)
{
    connect(&m_socket, &QLocalSocket::connected, this, [this]() { send(DISPLAY, 1, word(REGISTRY)); });   // get_registry
    connect(&m_socket, &QLocalSocket::readyRead, this, &OutputOrder::read);
    // KWin stopped (it starts again by itself when it crashed) or refused: try again later, and keep what we knew.
    connect(&m_socket, &QLocalSocket::stateChanged, this, [this](QLocalSocket::LocalSocketState state) {
        if (state == QLocalSocket::UnconnectedState)
            QTimer::singleShot(RETRY_MS, this, &OutputOrder::connectToCompositor);
    });
}

void OutputOrder::start()
{
    const QString name = qEnvironmentVariable("WAYLAND_DISPLAY");
    if (name.isEmpty())
        return;
    m_path = name.startsWith(QLatin1Char('/')) ? name : qEnvironmentVariable("XDG_RUNTIME_DIR") + QLatin1Char('/') + name;
    connectToCompositor();
    const QDeadlineTimer end(FIRST_ANSWER_MS);
    while (m_names.isEmpty() && !end.hasExpired() && m_socket.waitForReadyRead(int(end.remainingTime()))) { }
}

void OutputOrder::connectToCompositor()
{
    if (m_socket.state() != QLocalSocket::UnconnectedState)
        return;
    m_buffer.clear();
    m_next.clear();
    m_socket.connectToServer(m_path);
}

void OutputOrder::send(quint32 object, quint16 opcode, const QByteArray &body)
{
    m_socket.write(word(object) + word(quint32(HEADER + body.size()) << 16 | opcode) + body);
}

void OutputOrder::read()
{
    m_buffer += m_socket.readAll();
    while (m_buffer.size() >= HEADER) {
        const quint32 object = wordAt(m_buffer, 0), sizeAndOpcode = wordAt(m_buffer, 4);
        const int size = int(sizeAndOpcode >> 16);
        if (size < HEADER) {
            m_socket.abort();   // not Wayland
            return;
        }
        if (m_buffer.size() < size)
            return;   // the rest is still to come
        const QByteArray body = m_buffer.mid(HEADER, size - HEADER);
        m_buffer.remove(0, size);
        handle(object, quint16(sizeAndOpcode & 0xffff), body);
    }
}

void OutputOrder::handle(quint32 object, quint16 opcode, const QByteArray &body)
{
    if (object == REGISTRY && opcode == 0) {   // global: number, interface, version
        static const QByteArray interface = QByteArrayLiteral("kde_output_order_v1");
        if (textAt(body, 4) == interface) {
            QByteArray text = word(quint32(interface.size() + 1)) + interface + '\0';
            text.append(QByteArray((4 - text.size() % 4) % 4, '\0'));
            send(REGISTRY, 0, word(wordAt(body, 0)) + text + word(1) + word(ORDER));   // bind, version 1
        }
    } else if (object == ORDER && opcode == 0) {   // output: its name, as QScreen::name() has it
        m_next << QString::fromUtf8(textAt(body, 0));
    } else if (object == ORDER && opcode == 1) {   // done
        const bool same = m_next == m_names;
        m_names = m_next;
        m_next.clear();
        if (!same)
            Q_EMIT changed();
    } else if (object == DISPLAY && opcode == 0) {   // error: the compositor closes the connection after it
        qWarning().noquote() << "output order: the compositor says" << QString::fromUtf8(textAt(body, 8));
    }
}
