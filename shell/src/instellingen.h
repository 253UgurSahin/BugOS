// Instellingen: kleine bestanden van de schil in ~/.config/bugos (de vastgezette apps, de achtergrond, de browser),
// lezen en bewaren vanuit de QML, met een seintje als een ander programma (Instellingen, bugos-browser) er een verandert.
#pragma once

#include <QObject>
#include <QString>

#include <functional>

class QFileSystemWatcher;

class Instellingen : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString bureaubladMap READ bureaubladMap CONSTANT)
public:
    explicit Instellingen(QObject *ouder = nullptr);

    // naam: alleen letters, cijfers, . _ en - (nooit een pad). Leeg als het bestand er niet is.
    Q_INVOKABLE QString lees(const QString &naam) const;
    // Veilig bewaren: eerst een tijdelijk bestand, dan in één keer op zijn plek (nooit een half bestand).
    Q_INVOKABLE bool bewaar(const QString &naam, const QString &tekst);
    // De map met de bestanden op je bureaublad (XDG: ~/Bureaublad of ~/Desktop).
    QString bureaubladMap() const;
    // De achtergrond als één beeldbestand. In ~/.config/bugos/achtergrond staat wat je in Instellingen koos: een foto,
    // of een achtergrondpakket (een map met contents/images en contents/images_dark, zoals de BugOS-achtergrond).
    // Een pakket geeft de lichte of donkere versie, de grootste die er is. Niets gekozen: het BugOS-pakket.
    // zwart (dark with true black, Settings > Appearance): BugOS's own Dot comes in a true-black version as well
    // (contents/images_black: the same circles and dot on #000000). Used for the default package and for its dark
    // picture ("Dot (dark)" in Settings); a photo or another package you chose yourself stays exactly as it is.
    // own: the BugOS package, whatever you chose (for a file that turns out to be no picture).
    Q_INVOKABLE QString achtergrondBeeld(bool donker, bool zwart = false, bool own = false) const;
    // Is the app of a pinned launcher ("applications:<id>.desktop") installed? A pinned app that is not (the browser
    // you picked while it is still being installed, or never) stays off the taskbar instead of a blank icon. So does one with an icon that
    // would hold up the whole desktop: KDE's task list reads that itself when the launcher names a file (B694).
    Q_INVOKABLE bool appBestaat(const QString &launcher) const;
    // Een achtergrond die van buiten de schil komt (setWallpaper: een app vroeg het via het achtergrondportaal en jij
    // zei 'Toestaan'). Precies zoals Instellingen > Uiterlijk (bugos_config_scherm.zet_achtergrond): eerst een kopie in
    // ~/.local/share/wallpapers/bugos-eigen (een foto in Downloads of op een USB-stick kan weg), dan het pad in
    // ~/.config/bugos/achtergrond, dan de oude eigen kopieën weg.
    // In a thread: the photo can be on a slow drive, or on one that does not answer, and the desktop goes on. 'done' hears "" when it is
    // your wallpaper, or why it is not: no picture, too large, no answer for photoPatience ms (less than the 25 s that D-Bus waits).
    void achtergrondVanBuiten(const QString &pad, const std::function<void(const QString &error)> &done);
    static int photoPatience;
    // De map met je eigen achtergronden (dezelfde als in Instellingen).
    static QString eigenAchtergrondMap();

    static bool geldigeNaam(const QString &naam);
    QString map() const;

Q_SIGNALS:
    void veranderd(const QString &naam);
    void driveAnswers();   // a drive did not, and does now: your wallpaper or a pinned app can be there

private:
    void kijkOpnieuw();
    QFileSystemWatcher *m_wachter;
};
