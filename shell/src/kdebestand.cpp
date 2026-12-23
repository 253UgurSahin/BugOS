#include "kdebestand.h"
#include "drives.h"

#include <QFile>
#include <QFileInfo>
#include <QLocale>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QUrl>

namespace
{
// De ontsnap-tekens van KConfig en .desktop-bestanden: \s (spatie), \t, \n, \r, \\ en \xNN (bijvoorbeeld \x5d voor
// een ']' in een groepsnaam). Een onbekende combinatie houdt het teken na de \ (zoals KConfig).
QString ontsnap(const QString &tekst)
{
    if (!tekst.contains(QLatin1Char('\\')))
        return tekst;
    QString uit;
    uit.reserve(tekst.size());
    for (int i = 0; i < tekst.size(); ++i) {
        const QChar c = tekst.at(i);
        if (c != QLatin1Char('\\') || i + 1 >= tekst.size()) {
            uit += c;
            continue;
        }
        const QChar n = tekst.at(++i);
        if (n == QLatin1Char('s'))
            uit += QLatin1Char(' ');
        else if (n == QLatin1Char('t'))
            uit += QLatin1Char('\t');
        else if (n == QLatin1Char('n'))
            uit += QLatin1Char('\n');
        else if (n == QLatin1Char('r'))
            uit += QLatin1Char('\r');
        else if (n == QLatin1Char('x') && i + 2 < tekst.size()) {
            bool goed = false;
            const int code = tekst.mid(i + 1, 2).toInt(&goed, 16);
            if (goed) {
                uit += QChar(code);
                i += 2;
            } else {
                uit += n;
            }
        } else {
            uit += n;   // ook '\\' -> '\'
        }
    }
    return uit;
}
} // namespace

namespace KdeBestand
{

Inhoud lees(const QString &pad)
{
    Inhoud uit;
    QFile f(pad);
    // Only a file: opening a pipe waits for somebody to write to it, and the whole shell with it. (A link on the desktop can point
    // to one.) Meer dan 1 MB is geen instellingenbestand meer (of er schrijft iets eindeloos): niet lezen, dan maar de standaard.
    if (!QFileInfo(pad).isFile() || !f.open(QIODevice::ReadOnly) || f.size() > 1024 * 1024)
        return uit;
    const QByteArray data = f.readAll();
    // Sleutels vóór de eerste groep horen bij de lege groep (KConfig noemt die <default>).
    QString groep;
    bool groepGoed = true;
    static const QRegularExpression slotTeken(QStringLiteral("(\\[\\$[a-z]+\\])+$"));
    for (const QByteArray &ruw : data.split('\n')) {
        const QString regel = QString::fromUtf8(ruw).trimmed();
        if (regel.isEmpty() || regel.startsWith(QLatin1Char('#')))
            continue;
        if (regel.startsWith(QLatin1Char('['))) {
            // [Applications][firefox] -> "Applications/firefox". Een deel dat met $ begint ([$i]: 'op slot') is een
            // teken van KDE en geen naam. Een kapotte kop ([Applications zonder ]): de sleutels eronder tellen niet.
            QStringList delen;
            int i = 0;
            groepGoed = true;
            while (i < regel.size() && regel.at(i) == QLatin1Char('[')) {
                const int eind = regel.indexOf(QLatin1Char(']'), i + 1);
                if (eind < 0) {
                    groepGoed = false;
                    break;
                }
                const QString deel = regel.mid(i + 1, eind - i - 1);
                if (!deel.startsWith(QLatin1Char('$')))
                    delen << ontsnap(deel);
                i = eind + 1;
            }
            groep = delen.join(QLatin1Char('/'));
            continue;
        }
        if (!groepGoed)
            continue;
        const int is = regel.indexOf(QLatin1Char('='));
        if (is <= 0)
            continue;
        QString sleutel = regel.left(is).trimmed();
        sleutel.remove(slotTeken);
        if (sleutel.isEmpty())
            continue;
        // In één bestand wint (net als bij KConfig) de laatste regel met dezelfde sleutel.
        uit[groep].insert(sleutel, ontsnap(regel.mid(is + 1).trimmed()));
    }
    return uit;
}

QStringList plekken(const QString &naam)
{
    // locateAll geeft de bestanden die er zijn, in de volgorde van QStandardPaths: eerst XDG_CONFIG_HOME
    // (~/.config), dan elke map uit XDG_CONFIG_DIRS (standaard /etc/xdg). Dat is ook de volgorde van KConfig.
    return QStandardPaths::locateAll(QStandardPaths::GenericConfigLocation, naam);
}

QList<Inhoud> lagen(const QString &naam)
{
    QList<Inhoud> uit;
    for (const QString &pad : plekken(naam))
        uit << lees(pad);
    return uit;
}

QString waarde(const QList<Inhoud> &lagen, const QString &groep, const QString &sleutel, const QString &standaard)
{
    for (const Inhoud &laag : lagen) {
        const auto g = laag.constFind(groep);
        if (g != laag.constEnd()) {
            const auto w = g->constFind(sleutel);
            if (w != g->constEnd())
                return *w;
        }
    }
    return standaard;
}

bool geldigeId(const QString &id)
{
    static const QRegularExpression vorm(QStringLiteral("^[A-Za-z0-9_][A-Za-z0-9._-]{0,254}$"));
    return vorm.match(id).hasMatch() && !id.contains(QLatin1String(".."));
}

QString kaleId(const QString &tekst)
{
    QString id = tekst.trimmed();
    // Sommige apps sturen een pad of 'naam.desktop'; KDE en Instellingen gebruiken de naam zonder .desktop.
    id = id.section(QLatin1Char('/'), -1);
    if (id.endsWith(QLatin1String(".desktop")))
        id.chop(8);
    return geldigeId(id) ? id : QString();
}

App app(const QString &id)
{
    App uit;
    if (!geldigeId(id))
        return uit;
    // ApplicationsLocation: ~/.local/share/applications en <elke map uit XDG_DATA_DIRS>/applications. In een
    // BugOS-sessie staan daar ook de mappen van Flatpak (/var/lib/flatpak/exports/share): zo vinden we Firefox.
    for (const QString &folder : QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation)) {
        const QString path = folder + QLatin1Char('/') + id + QStringLiteral(".desktop");
        if (Drives::isFile(path))
            return appInTime(path);
    }
    return uit;
}

App appInTime(const QString &path)
{
    return Drives::ask(path, [path] { return appUitBestand(path); }).value_or(App());
}

// 'name' in 'folder', or below it: each '-' can be the end of a folder's name.
static QString fileOrBelow(const QString &folder, const QString &name)
{
    const QString whole = folder + QLatin1Char('/') + name;
    if (Drives::isFile(whole))
        return whole;
    if (name.startsWith(QLatin1Char('.')))
        return QString();   // no hidden folder, and never '..'
    for (qsizetype i = name.indexOf(QLatin1Char('-')); i > 0; i = name.indexOf(QLatin1Char('-'), i + 1)) {
        const QString below = folder + QLatin1Char('/') + name.left(i);
        if (!Drives::isFolder(below))
            continue;
        const QString found = fileOrBelow(below, name.mid(i + 1));
        if (!found.isEmpty())
            return found;
    }
    return QString();
}

QString desktopFile(const QString &id)
{
    if (id.isEmpty() || id.startsWith(QLatin1Char('.')) || id.contains(QLatin1Char('/')) || id.contains(QChar::Null))
        return QString();
    for (const QString &folder : QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation)) {
        const QString found = fileOrBelow(folder, id + QStringLiteral(".desktop"));
        if (!found.isEmpty())
            return found;
    }
    return QString();
}

App launcher(const QString &address)
{
    if (!address.endsWith(QLatin1String(".desktop")))
        return App();
    // By its name it can also be a Windows program, in Wine's folders (B202).
    const QString file = address.startsWith(QLatin1String("applications:")) ? desktopFile(address.mid(13, address.size() - 21)) : QUrl(address).toLocalFile();
    return file.isEmpty() ? App() : appInTime(file);
}

App appUitBestand(const QString &pad)
{
    App uit;
    const auto e = lees(pad).value(QStringLiteral("Desktop Entry"));
    if (e.isEmpty())
        return uit;
    uit.gevonden = true;
    // De naam in jouw taal: eerst nl_NL, dan nl, dan de gewone (meestal Engelse) naam.
    const QString volledig = QLocale().name();
    const QString kort = volledig.section(QLatin1Char('_'), 0, 0);
    for (const QString &s : {QStringLiteral("Name[%1]").arg(volledig), QStringLiteral("Name[%1]").arg(kort),
                             QStringLiteral("Name")}) {
        if (!e.value(s).isEmpty()) {
            uit.naam = e.value(s);
            break;
        }
    }
    uit.icoon = e.value(QStringLiteral("Icon"));
    uit.verborgen = e.value(QStringLiteral("NoDisplay")) == QLatin1String("true")
        || e.value(QStringLiteral("Hidden")) == QLatin1String("true");
    return uit;
}

} // namespace KdeBestand
