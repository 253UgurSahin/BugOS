// The Wayland wire format, for what the shell asks KWin itself, next to Qt: the order of the monitors (OutputOrder) and the
// clipboard (Clipboard). A message is 32-bit words in the byte order of the computer: the object, then size << 16 | opcode,
// then the arguments. A text is its length with the closing zero, and the bytes, filled up to a whole word.
#pragma once

#include <QByteArray>
#include <QString>

#include <cstring>

namespace WaylandWire
{
constexpr quint32 DISPLAY = 1;   // wl_display is always object 1; the numbers after it are ours to give
constexpr int HEADER = 8;

inline QByteArray word(quint32 value)
{
    return QByteArray(reinterpret_cast<const char *>(&value), sizeof value);
}

inline QByteArray text(const QByteArray &value)
{
    QByteArray all = word(quint32(value.size() + 1)) + value + '\0';
    all.append(QByteArray((4 - all.size() % 4) % 4, '\0'));
    return all;
}

inline QByteArray message(quint32 object, quint16 opcode, const QByteArray &body)
{
    return word(object) + word(quint32(HEADER + body.size()) << 16 | opcode) + body;
}

inline quint32 wordAt(const QByteArray &data, qsizetype place)
{
    quint32 value = 0;
    if (place + qsizetype(sizeof value) <= data.size())
        std::memcpy(&value, data.constData() + place, sizeof value);
    return value;
}

inline QByteArray textAt(const QByteArray &data, qsizetype place)
{
    const quint32 length = wordAt(data, place);   // with the closing zero
    return length > 0 && place + 4 + length <= quint64(data.size()) ? data.mid(place + 4, length - 1) : QByteArray();
}

// The socket of this session's compositor, or nothing when there is none.
inline QString socketPath()
{
    const QString name = qEnvironmentVariable("WAYLAND_DISPLAY");
    return name.isEmpty() || name.startsWith(QLatin1Char('/')) ? name
                                                               : qEnvironmentVariable("XDG_RUNTIME_DIR") + QLatin1Char('/') + name;
}
}
