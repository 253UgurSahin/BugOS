// KdeBestand: KDE-instellingenbestanden (de vorm van KConfig) en .desktop-bestanden lezen, zonder KDE-bibliotheken.
//
// Waarom zelf lezen en niet met QSettings: QSettings kent geen groep in een groep ([Applications][firefox]), maakt van
// een waarde met komma's een lijst ('2026,11,30,...'), en schrijft bij bewaren het hele bestand in zijn eigen vorm.
// De schil LEEST deze bestanden alleen. Schrijven gaat via kwriteconfig6 (met de sloten van KConfig), net als
// Instellingen (bugos_config.kde_schrijf) dat doet, zodat twee programma's elkaar nooit een half bestand geven.
#pragma once

#include <QHash>
#include <QList>
#include <QString>
#include <QStringList>

namespace KdeBestand
{
// Eén bestand: groep -> (sleutel -> waarde). Een groep in een groep heet "Applications/firefox". Een vertaalde
// sleutel blijft zoals hij is ("Name[nl]"); een slot-teken van KDE ("Sleutel[$i]") gaat eraf.
using Inhoud = QHash<QString, QHash<QString, QString>>;

// Een bestand lezen. Bestaat het niet of is het te groot (meer dan 1 MB: dan klopt er iets niet), or is it not a file (a
// pipe, a device): leeg.
Inhoud lees(const QString &pad);

// Alle plekken van een instellingenbestand, de belangrijkste eerst: ~/.config/<naam>, dan elke map uit
// XDG_CONFIG_DIRS (/etc/xdg, ...). KConfig legt ze zo over elkaar: wat jij zelf koos, gaat voor wat BugOS of KDE
// als standaard meegeeft.
QStringList plekken(const QString &naam);

// De lagen van een instellingenbestand (zie plekken), gelezen.
QList<Inhoud> lagen(const QString &naam);

// Eén waarde zoals KConfig hem ziet: de eerste laag die de sleutel heeft, wint. Geen laag: de standaard.
QString waarde(const QList<Inhoud> &lagen, const QString &groep, const QString &sleutel,
               const QString &standaard = QString());

// Een app, gevonden via zijn .desktop-bestand (in XDG_DATA_DIRS/applications, dus ook die van Flatpak):
// zijn naam in jouw taal, zijn pictogram, en of hij verborgen is (NoDisplay=true of Hidden=true).
struct App {
    bool gevonden = false;
    QString naam;
    QString icoon;
    bool verborgen = false;
};
// id: de naam van het bestand zonder .desktop (org.mozilla.firefox). Een id die niet geldig is: niet gevonden.
App app(const QString &id);
// The same for a .desktop file at a given path (for example a launcher on the desktop). It waits for the drive with that file, for good
// when that does not answer; appInTime does not: then it is not found (drives.h).
App appUitBestand(const QString &pad);
App appInTime(const QString &path);
// The app of a button on the taskbar, as KDE's list of tasks writes that: applications:org.mozilla.firefox.desktop, or the address of a file.
App launcher(const QString &address);

// The .desktop file of an id with every '-' that may stand for a folder (the desktop entry specification writes '/' as '-'):
// "wine-Programs-7-Zip-7-Zip File Manager" is wine/Programs/7-Zip/7-Zip File Manager.desktop. Any sign may be in it, except
// '/'; it never leaves the applications folders. Empty: there is no such file.
QString desktopFile(const QString &id);

// Een id van een app of een KDE-dienst die we in een pad, een groepsnaam of een opdracht gebruiken: alleen letters,
// cijfers, punt, liggend streepje en streepje, niet beginnend met een punt of streepje, hoogstens 255 tekens.
// Zo kan een melding nooit een pad ('../..'), een tweede groep (']') of een optie ('--delete') worden.
bool geldigeId(const QString &id);

// Een desktop-entry zoals apps hem sturen ('firefox', 'firefox.desktop' of zelfs een pad): de kale id, of leeg.
QString kaleId(const QString &tekst);
}
