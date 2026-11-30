// SchermKeuze: Win+P, kiezen hoe je een tweede scherm of beamer gebruikt (zoals 'Projecteren' in Windows).
//
// In KDE doet kscreen dat: Win+P (/usr/share/kglobalaccel/org.kde.kscreen.desktop) start
//   dbus-send --dest=org.kde.kscreen.osdService /org/kde/kscreen/osdService org.kde.kscreen.osdService.showActionSelector
// en KWin roept dezelfde methode aan als je een nieuw scherm aan een laptop hangt (kwin 6.8, workspace.cpp). Dan
// verscheen het KDE-venster 'Mirror screens / Extend to left ...' met 'Configure displays in more detail' (KDE
// Systeeminstellingen). In de BugOS-sessie neemt bugos-shell die naam, en toont de QML (SchermKeuze.qml) vier BugOS-
// tegels; kiezen doet kscreen-doctor, met dezelfde stappen als Instellingen > Scherm (bugos_config_scherm.py).
//
// Alleen als bugos-shell de schil van de sessie is (main.cpp): in de klassieke sessie blijft het KDE's venster.
// Dezelfde interface als kscreen 6.8 (osd/org.kde.kscreen.osdService.xml): showActionSelector() en hideOsd(), allebei
// zonder antwoord. kscreen past de keuze zelf toe; dat doen wij ook (in de QML).
#pragma once

#include <QObject>

class SchermKeuze : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.kscreen.osdService")
public:
    explicit SchermKeuze(QObject *ouder = nullptr);
    // Het object /org/kde/kscreen/osdService en de naam org.kde.kscreen.osdService (opnieuw proberen als KDE's eigen
    // kscreen_osd_service hem nog heeft: die stopt pas na een minuut niets doen).
    bool aanmelden();

public Q_SLOTS:
    Q_SCRIPTABLE void showActionSelector();
    Q_SCRIPTABLE void hideOsd();

Q_SIGNALS:
    void tonen();       // de QML opent de keuze (of, als hij al open is, gaat naar de volgende tegel: zoals Win+P, P)
    void verbergen();
};
