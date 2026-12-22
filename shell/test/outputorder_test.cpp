// Test of OutputOrder: which monitor is the main one, as KWin tells it (kde_output_order_v1). The compositor here is a
// stand-in on a socket of its own that speaks just enough Wayland, on its own thread, as KWin is a program of its own.
#include "../src/outputorder.h"

#include <QCoreApplication>
#include <QElapsedTimer>
#include <QLocalServer>
#include <QTemporaryDir>
#include <QThread>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <functional>

static int failed = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FAIL  ", qPrintable(what));
    if (!good)
        ++failed;
}

static bool until(const std::function<bool()> &ready, int ms = 4000)
{
    QElapsedTimer t;
    t.start();
    while (!ready() && t.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    return ready();
}

static QByteArray word(quint32 v) { return QByteArray(reinterpret_cast<const char *>(&v), 4); }
static QByteArray text(const QByteArray &t)
{
    QByteArray r = word(quint32(t.size() + 1)) + t + '\0';
    return r + QByteArray((4 - r.size() % 4) % 4, '\0');
}
static QByteArray message(quint32 object, quint32 opcode, const QByteArray &body = {})
{
    return word(object) + word(quint32(8 + body.size()) << 16 | opcode) + body;
}

class Compositor : public QObject
{
public:
    QLocalServer server{this};
    std::atomic<QLocalSocket *> client{nullptr};
    QByteArray got;
    std::atomic<bool> knowsOrder{true};
    std::atomic<quint32> orderObject{0};   // what the client called its kde_output_order_v1
    QList<QByteArray> first{"DP-1", "HDMI-A-1"};

    explicit Compositor(const QString &path)
    {
        connect(&server, &QLocalServer::newConnection, this, [this]() {
            client = server.nextPendingConnection();
            got.clear();
            connect(client.load(), &QLocalSocket::readyRead, this, [this]() {
                got += client.load()->readAll();
                read();
            });
        });
        server.listen(path);
    }
    void read()
    {
        while (got.size() >= 8) {
            quint32 object, info;
            std::memcpy(&object, got.constData(), 4);
            std::memcpy(&info, got.constData() + 4, 4);
            const int size = int(info >> 16);
            if (got.size() < size)
                return;
            const QByteArray body = got.mid(8, size - 8);
            got.remove(0, size);
            if (object == 1 && (info & 0xffff) == 1) {   // get_registry
                quint32 registry;
                std::memcpy(&registry, body.constData(), 4);
                QByteArray all = message(registry, 0, word(1) + text("wl_compositor") + word(6))
                    + message(registry, 0, word(2) + text("wl_output") + word(4));
                if (knowsOrder)
                    all += message(registry, 0, word(7) + text("kde_output_order_v1") + word(1));
                // In two pieces, cut in the middle of a message: that is how a socket works.
                client.load()->write(all.left(21));
                client.load()->flush();
                QThread::msleep(30);
                client.load()->write(all.mid(21));
            } else if (object == 2 && body.startsWith(word(7) + text("kde_output_order_v1") + word(1))) {   // bind
                quint32 id;
                std::memcpy(&id, body.constData() + body.size() - 4, 4);
                orderObject = id;
                order(first);
            }
        }
    }
    void order(const QList<QByteArray> &names)
    {
        QByteArray all;
        for (const QByteArray &n : names)
            all += message(orderObject, 0, text(n));
        client.load()->write(all + message(orderObject, 1));
    }
    // From the test's own thread.
    void say(const QList<QByteArray> &names)
    {
        QMetaObject::invokeMethod(this, [this, names]() { order(names); }, Qt::BlockingQueuedConnection);
    }
    void crash()
    {
        QMetaObject::invokeMethod(this, [this]() { orderObject = 0; client.load()->abort(); }, Qt::BlockingQueuedConnection);
    }
};

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    QTemporaryDir tmp;
    qputenv("XDG_RUNTIME_DIR", tmp.path().toUtf8());
    qunsetenv("WAYLAND_DISPLAY");
    {
        OutputOrder none;
        none.start();
        check(none.names().isEmpty(), QStringLiteral("no Wayland: nothing to say about the order"));
    }
    qputenv("WAYLAND_DISPLAY", "wayland-test");
    QThread thread;
    Compositor kwin(tmp.filePath(QStringLiteral("wayland-test"))), other(tmp.filePath(QStringLiteral("wayland-other")));
    other.knowsOrder = false;
    kwin.moveToThread(&thread);
    other.moveToThread(&thread);
    thread.start();

    OutputOrder order;
    int changes = 0;
    QObject::connect(&order, &OutputOrder::changed, [&]() { ++changes; });
    order.start();
    check(order.names() == QStringList({QStringLiteral("DP-1"), QStringLiteral("HDMI-A-1")}),
          QStringLiteral("the main monitor is known at once, before there is a taskbar (%1)").arg(order.names().join(QStringLiteral(", "))));
    changes = 0;
    kwin.say({"HDMI-A-1", "DP-1"});
    until([&]() { return changes == 1; });
    check(order.names().value(0) == QLatin1String("HDMI-A-1") && changes == 1, QStringLiteral("another main monitor: heard at once"));
    kwin.say({"HDMI-A-1", "DP-1"});
    until([&]() { return changes > 1; }, 300);
    check(changes == 1, QStringLiteral("the same order again is not a change"));

    // KWin crashed and is back: the order is asked for again.
    kwin.crash();
    until([]() { return false; }, 300);
    const QStringList meanwhile = order.names();
    check(until([&]() { return order.names().value(0) == QLatin1String("DP-1"); }, 6000) && meanwhile.value(0) == QLatin1String("HDMI-A-1"),
          QStringLiteral("the compositor came back: asked again, and until then the order stays as it was"));

    qputenv("WAYLAND_DISPLAY", tmp.filePath(QStringLiteral("wayland-other")).toUtf8());   // a whole path is allowed too
    OutputOrder without;
    without.start();
    until([]() { return false; }, 200);
    check(other.client.load() && other.orderObject == 0 && without.names().isEmpty(),
          QStringLiteral("a compositor that does not know the order: nothing is asked, nothing to say"));

    thread.quit();
    thread.wait();
    std::printf("%d failed.\n", failed);
    return failed ? 1 : 0;
}
