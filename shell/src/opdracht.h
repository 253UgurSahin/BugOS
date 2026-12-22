// Opdracht: programma's uitvoeren vanuit de QML van de schil (zoals P5Support.DataSource in de Plasma-versie, maar
// zonder shell: de argumenten gaan als lijst naar het programma, dus een naam met ' of ; erin wordt nooit een opdracht).
#pragma once

#include <QObject>
#include <QStringList>

class Opdracht : public QObject
{
    Q_OBJECT
public:
    explicit Opdracht(QObject *ouder = nullptr);

    // Uitvoeren en het antwoord teruggeven (signaal klaar). sleutel: zelf te kiezen, komt terug in klaar.
    Q_INVOKABLE void voerUit(const QStringList &argv, const QString &sleutel = QString());
    // Los starten (een app): de schil wacht niet, en de app loopt door als de schil stopt.
    Q_INVOKABLE bool start(const QStringList &argv);
    // Like start, for something that opens a window for the user: with a start token (Activation), so a window that is
    // already open comes to the front. appId: the name of the program's .desktop file, or empty.
    Q_INVOKABLE void open(const QStringList &argv, const QString &appId = QString());
    // The same with a token that is already there (Meldingen::actie). False when the program could not be started.
    static bool startWith(const QStringList &argv, const QString &token);

Q_SIGNALS:
    void klaar(const QString &sleutel, int code, const QString &uitvoer);
};
