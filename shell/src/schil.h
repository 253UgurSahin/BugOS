// Schil: wat de rest van het systeem van de schil vraagt, via D-Bus.
//
// KWin en KDE-programma's praten met 'org.kde.plasmashell'. Zonder Plasma neemt bugos-shell die naam over, zodat:
//  - de Meta-toets (Windows-toets) het BugOS-startmenu opent (KWin roept activateLauncherMenu aan);
//  - systemd de dienst als 'gestart' ziet (plasma-plasmashell.service is Type=dbus met die naam);
//  - 'Achtergrond instellen' vanuit een app werkt (het achtergrondportaal van KDE roept na 'Toestaan' setWallpaper
//    aan; zonder die methode gebeurde er in de BugOS-sessie niets).
// Wat de schil niet kent, geeft een gewone D-Bus-fout: niets loopt vast.
//
// Heeft de schil die naam (bureaubladNaam), dan is hij het bureaublad van deze sessie. Pas dan neemt hij ook de andere
// namen van Plasma (het meldingenportaal, de schermkeuze van Win+P: zie main.cpp), en zegt hij tegen het opstartscherm
// (KSplash) dat het bureaublad klaar is.
#pragma once

#include "outputorder.h"

#include <QDBusContext>
#include <QDBusMessage>
#include <QElapsedTimer>
#include <QHash>
#include <QObject>
#include <QVariantList>
#include <QVariantMap>

class Instellingen;
class QWindow;

class Schil : public QObject, protected QDBusContext
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.PlasmaShell")
    // Het hoofdscherm zoals KDE het kent (Instellingen > Scherm: 'hier komen de taakbalk en nieuwe vensters'): daar
    // opent de Windows-toets het startmenu. Niet 'het eerste scherm in de lijst' van Qt: dat kon een ander scherm zijn
    // (of een scherm dat uit staat), en dan ging het startmenu open waar je niet keek (2026-11).
    Q_PROPERTY(QString hoofdSchermNaam READ hoofdSchermNaam NOTIFY hoofdSchermVeranderd)
public:
    explicit Schil(QObject *ouder = nullptr);
    bool aanmelden();   // de naam org.kde.plasmashell en het object /PlasmaShell op de sessiebus
    // Waar setWallpaper de achtergrond bewaart (~/.config/bugos/achtergrond, zie Instellingen).
    void zetInstellingen(Instellingen *instellingen) { m_instellingen = instellingen; }
    // Is de schil het bureaublad van deze sessie (heeft hij org.kde.plasmashell)?
    bool isBureaublad() const { return m_isBureaublad; }

    // De QML zegt het zodra de taakbalk van het hoofdscherm er echt staat (zijn eerste beeld). Dan krijgt KSplash
    // (het BugOS-opstartscherm na het inloggen) de laatste stap 'desktop' en gaat het weg. Zonder dit bleef het tot
    // systemd het na 40 seconden stopte (plasma-ksplash.service: TimeoutSec=40), want die stap kwam van plasmashell.
    Q_INVOKABLE void bureaubladKlaar();

    // Een venster van de schil op zijn plek zetten met layer-shell, vóór het getoond wordt. soort:
    //   paneel      onderaan, over de hele breedte, met gereserveerde ruimte (hoogte = exclusieve zone)
    //   links/rechts een menu boven de taakbalk, links of rechts (marge = afstand tot de rand en de taakbalk)
    //   midden      the start menu above a centred taskbar, in the middle (marge = distance to the taskbar)
    //   bij         a menu above a tray next to the apps on a dock: its left edge at the window's vanLinks property
    //   melding     rechtsonder, boven alles, zonder toetsenbord
    //   osd         onderaan in het midden, boven alles (volume, helderheid), zonder toetsenbord
    //   achtergrond de onderste laag, over het hele scherm
    //   vangnet     een doorzichtige laag over het scherm: een klik ernaast sluit een open menu
    //   menu        een los menu (rechtermuisknop), op een plek die plaats() zet
    //   uitleg      de uitleg bij een knop die je aanwijst (tooltip), op een plek die plaats() zet, zonder toetsenbord
    //   preview     window previews above a taskbar button, at the place plaats() sets: takes the mouse, not the keyboard
    //   overlay     the controller overlay: on the left, above everything (a fullscreen game too), with the keyboard
    // Zonder layer-shell (een test, of X11) doet dit niets: dan zijn het gewone vensters.
    // With a taskbar at the top (Settings > Taskbar > Place), soort ends in "-boven" for the bar itself and for the
    // menus that hang from it (paneel-boven, links-boven, rechts-boven, midden-boven).
    Q_INVOKABLE bool laag(QWindow *venster, const QString &soort, int marge = 0);
    // The room the taskbar reserves at its edge (the layer's exclusive zone): the bar's height, plus its margin when
    // it floats, 0 when it hides by itself (windows may then go under it).
    Q_INVOKABLE bool ruimte(QWindow *venster, int zone);
    // The taskbar takes the keyboard (after a click on an empty part of it, for Tab), or no longer can. KWin does it when
    // the window draws its next picture; the QML makes sure there is one.
    Q_INVOKABLE void takeKeyboard(QWindow *window, bool take);
    // Where a window takes the mouse (its input region): a list of Qt.rect in window coordinates; an empty list is
    // the whole window. A floating bar or a dock only takes clicks on itself, a hidden bar only on its thin edge.
    Q_INVOKABLE void invoer(QWindow *venster, const QVariantList &vlakken);
    // KWin's blur behind these rectangles (rounded with straal), for the glass taskbar. Only when bugos-shell was
    // built with KF6 WindowSystem (BUGOS_BLUR); otherwise false and the bar is just translucent.
    Q_INVOKABLE bool vervaag(QWindow *venster, bool aan, const QVariantList &vlakken, int straal);
    Q_INVOKABLE bool heeftLagen() const;
    // Een menu ('menu') op x, y zetten (vanaf linksboven van het scherm, binnen de ruimte naast de taakbalk). Kan elke
    // keer opnieuw, ook als het venster al bestaat.
    Q_INVOKABLE bool plaats(QWindow *venster, int x, int y);
    // Bureaublad tonen (Win+D): KWin zet alle vensters opzij, of terug.
    Q_INVOKABLE void bureaubladTonen(bool tonen);
    // 'Show desktop' on the taskbar's menu: the opposite of what KWin shows now (asked from KWin, not remembered).
    Q_INVOKABLE void bureaubladWissel();
    QString hoofdSchermNaam() const;
    // The answer to snapLayouts: the part of the screen that was chosen, or "" for nothing.
    Q_INVOKABLE void snapChosen(const QString &part);

    // De Windows-toets (en Alt+F1): bij kglobalaccel (in KWin) aanmelden als de sneltoets van Plasma, 'plasmashell' /
    // 'activate application launcher'. KWin 6.8 stuurt de Meta-toets niet meer zelf naar org.kde.plasmashell; Plasma
    // meldt hem aan als gewone sneltoets, en zonder dat deed de Windows-toets in de schil niets (VM-test 2026-11-27).
    // Komt kglobalaccel (opnieuw) op de bus, dan meldt de schil hem opnieuw aan.
    void sneltoetsenAanmelden();

private Q_SLOTS:
    void sneltoetsIngedrukt(const QString &onderdeel, const QString &actie, qlonglong tijd);
    void kwinBureaublad(bool tonen);   // KWin's showingDesktopChanged

public Q_SLOTS:
    Q_SCRIPTABLE void activateLauncherMenu();
    Q_SCRIPTABLE void toggleDashboard();
    Q_SCRIPTABLE void showDesktop(bool tonen);
    // Zoals Plasma (shellcorona.h): setWallpaper("org.kde.image", {"Image": "file:///..."}, scherm). De schil heeft één
    // achtergrond voor alle schermen (zoals Instellingen > Uiterlijk), dus het scherm doet er niet toe.
    Q_SCRIPTABLE void setWallpaper(const QString &wallpaperPlugin, const QVariantMap &parameters, uint screenNum);
    // The KWin script bugos_snaplayouts asks for the panel with the halves and quarters of the screen (SnapLayouts.qml).
    // The answer comes when something is chosen, or "" when the panel goes away.
    Q_SCRIPTABLE QString snapLayouts(const QString &request);

Q_SIGNALS:
    void startmenu();             // het startmenu openen of sluiten
    void snelleLijst();           // Win+X: open or close the Start button's quick link menu
    void quickMenuKey();          // Win+A
    void notificationsKey();      // Win+N
    void snapLayoutsAsked(const QString &request);
    void taskKey(int number);     // Win+1 to Win+9: the first to the ninth app on the taskbar
    void closeKey();              // Alt+F4 while the desktop or the taskbar has the keyboard
    void bureaublad(bool tonen);  // 'Bureaublad tonen'
    void hoofdSchermVeranderd();
    void bureaubladNaam();        // org.kde.plasmashell is nu van ons: wij zijn het bureaublad van deze sessie

private:
    void naamBinnen();
    void stuurKsplash();

    OutputOrder m_outputOrder;   // which monitor is the main one
    Instellingen *m_instellingen = nullptr;
    bool m_isBureaublad = false;
    bool m_klaarGevraagd = false;   // de QML zei al 'klaar' voordat de naam van ons was
    bool m_ksplashGemeld = false;
    bool m_bureaubladGetoond = false;   // show-desktop mode, as KWin last reported it (or this shell asked for it)
    QString m_laatsteAchtergrond;   // het portaal vraagt het per scherm: dezelfde foto kort na elkaar maar één keer
    QElapsedTimer m_achtergrondKlok;
    QDBusMessage m_snapCall;   // the KWin script that waits for a choice of snap layouts
    QHash<QString, QList<QDBusMessage>> m_wallpaperCalls;   // whoever waits for this photo to be the wallpaper
};
