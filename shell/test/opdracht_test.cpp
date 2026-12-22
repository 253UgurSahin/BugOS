// Test of Opdracht::open: a program that the user opens gets the start token of that click (XDG_ACTIVATION_TOKEN), so KWin
// lets its open window come to the front (B191). The program here is sh, which writes down what it got.
#include "../src/activation.h"
#include "../src/opdracht.h"

#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QTemporaryDir>

#include <cstdio>
#include <functional>

static int failed = 0;
static void check(bool good, const QString &what)
{
    std::printf("%s%s\n", good ? "OK    " : "FAIL  ", qPrintable(what));
    if (!good)
        ++failed;
}

static QString waitFor(const QString &path)
{
    QElapsedTimer t;
    t.start();
    while (t.elapsed() < 5000) {
        QFile f(path);
        if (f.open(QIODevice::ReadOnly)) {
            const QByteArray text = f.readAll();
            if (text.endsWith('\n'))
                return QString::fromUtf8(text).trimmed();
        }
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    return QStringLiteral("(nothing was started)");
}

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qunsetenv("XDG_ACTIVATION_TOKEN");
    QGuiApplication app(argc, argv);
    QTemporaryDir tmp;
    const auto program = [&](const QString &name) {
        // The arguments go to the program as they are: a quote or a ; in a name is never a command.
        return QStringList{QStringLiteral("sh"), QStringLiteral("-c"), QStringLiteral("printf '%s|%s\\n' \"${XDG_ACTIVATION_TOKEN-none}\" \"$1\" > \"$2\""),
                           QStringLiteral("sh"), QStringLiteral("it's; a name"), tmp.filePath(name)};
    };
    Opdracht opdracht;

    opdracht.open(program(QStringLiteral("without")), QStringLiteral("chat"));
    const QString without = waitFor(tmp.filePath(QStringLiteral("without")));
    check(without == QLatin1String("none|it's; a name"), QStringLiteral("no token (not on Wayland): the program starts without one (%1)").arg(without));

    QString asked;
    Activation::Answer answer;
    Activation::setSource([&](const QString &appId, Activation::Answer then) {
        asked = appId;
        answer = then;
    });
    opdracht.open(program(QStringLiteral("with")), QStringLiteral("chat"));
    const bool waited = !QFile::exists(tmp.filePath(QStringLiteral("with")));
    if (answer)
        answer(QStringLiteral("kwin-7"));
    const QString with = waitFor(tmp.filePath(QStringLiteral("with")));
    check(waited && asked == QLatin1String("chat") && with == QLatin1String("kwin-7|it's; a name"),
          QStringLiteral("the program gets the token KWin gave for '%1' (%2)").arg(asked, with));
    check(!qEnvironmentVariableIsSet("XDG_ACTIVATION_TOKEN"), QStringLiteral("the shell itself does not keep the token"));

    std::printf("%d failed.\n", failed);
    return failed ? 1 : 0;
}
