// Icons for the tests of bugos-shell: an ordinary drawing, and one that is work without an end.
#pragma once

#include <QByteArray>

inline QByteArray svg(const char *colour, int height = 64, const QByteArray &before = {})
{
    return "<svg xmlns=\"http://www.w3.org/2000/svg\" xmlns:xlink=\"http://www.w3.org/1999/xlink\" width=\"64\" height=\"" + QByteArray::number(height) + "\">" + before
        + "<rect id=\"a0\" width=\"64\" height=\"" + QByteArray::number(height) + "\" fill=\"" + colour + "\"/></svg>";
}

// Two kilobytes that ask for a billion shapes (for a new Qt), and lines that cross each other four million times (for an older one).
inline QByteArray hostile()
{
    QByteArray parts = "<defs><rect id=\"a0\" width=\"9\" height=\"9\"/>", lines;
    for (int i = 1; i < 10; ++i)
        parts += "<g id=\"a" + QByteArray::number(i) + "\">" + QByteArray("<use xlink:href=\"#a" + QByteArray::number(i - 1) + "\"/>").repeated(10) + "</g>";
    for (int i = 0; i < 4000; ++i)
        lines += "L" + QByteArray::number(i * 7919 % 97) + " " + QByteArray::number(i % 2 * 99);
    parts += "<g id=\"b\"><path d=\"M0 0" + lines + "\" fill=\"none\" stroke=\"blue\" stroke-width=\"9\"/></g></defs>";
    return svg("lime", 64, parts + QByteArray("<use xlink:href=\"#b\"/>").repeated(1000) + "<use xlink:href=\"#a9\"/>");
}
