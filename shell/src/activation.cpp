#include "activation.h"

#include <QGuiApplication>

#ifdef BUGOS_ACTIVATION
#include <KWaylandExtras>

#include <QFutureWatcher>
#include <QTimer>
#include <QWindow>

#include <memory>
#endif

namespace
{
std::function<void(const QString &, Activation::Answer)> s_source;
constexpr int WAIT_MS = 1000;
}

void Activation::setSource(std::function<void(const QString &appId, Answer then)> source)
{
    s_source = std::move(source);
}

void Activation::withToken(const QString &appId, Answer then)
{
    if (s_source) {
        s_source(appId, std::move(then));
        return;
    }
#ifdef BUGOS_ACTIVATION
    if (QGuiApplication::platformName().startsWith(QLatin1String("wayland"))) {
        auto *watcher = new QFutureWatcher<QString>(qApp);
        // Once: with KWin's answer, or without a token when KWin is too busy to answer (the program has to open anyway).
        auto finish = [watcher, then = std::move(then), done = std::make_shared<bool>(false)](const QString &token) {
            if (*done)
                return;
            *done = true;
            watcher->deleteLater();
            then(token);
        };
        QObject::connect(watcher, &QFutureWatcher<QString>::finished, watcher, [watcher, finish]() {
            finish(watcher->future().resultCount() > 0 ? watcher->result() : QString());
        });
        QTimer::singleShot(WAIT_MS, watcher, [finish]() { finish(QString()); });
        watcher->setFuture(KWaylandExtras::xdgActivationToken(QGuiApplication::focusWindow(), appId));
        return;
    }
#else
    Q_UNUSED(appId)
#endif
    then(QString());
}
