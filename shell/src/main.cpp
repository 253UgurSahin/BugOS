// bugos-shell: de eigen schil van BugOS (taakbalk, startmenu, snelmenu, klok, achtergrond en meldingen, ook die van
// Flatpak-apps via het meldingenportaal, en Win+P voor een tweede scherm).
// Zie docs/STANDALONE.md. De QML staat in /usr/share/bugos/shell/Shell.qml.
//
//   bugos-shell                   de schil (in de sessie 'BugOS (nieuwe schil, proef)')
//   bugos-shell --qml <pad>       een ander QML-bestand (tests, ontwikkelen)
//   bugos-shell --geen-dbus       zonder de D-Bus-namen (naast een draaiende Plasma, tests)
//   bugos-shell --stop-na <ms>    na zoveel milliseconden stoppen (de rooktest in CI)
//   bugos-shell --read-icons      not for you, and --read-photo: the shell starts itself so, for a picture that can be a lot of work
//                                  (picturereader.h)

#include "appstarts.h"
#include "clipboard.h"
#include "gamepads.h"
#include "instellingen.h"
#include "kdeglobaal.h"
#include "meldingen.h"
#include "opdracht.h"
#include "osd.h"
#include "picturereader.h"
#include "plaatjes.h"
#include "portaal.h"
#include "schermkeuze.h"
#include "schil.h"
#include "systeemvak.h"

#include <QBuffer>
#include <QCommandLineParser>
#include <QDir>
#include <QLockFile>
#include <QStandardPaths>
#include <QFileInfo>
#include <QGuiApplication>
#include <QDBusConnection>
#include <QIcon>
#include <QMimeDatabase>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QSettings>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQmlNetworkAccessManagerFactory>
#include <QPainter>
#include <QQuickImageProvider>
#include <QTimer>

#include <cstdio>

// An icon of the theme. An app can send anything as the name of its icon, and with a / in it that is no name: KDE's icon loader finds the
// file /tmp/x.svg with "../../../../tmp/x", and draws it here in the shell (B638).
static QIcon themeIcon(const QString &name, const QIcon &other = QIcon())
{
    return name.contains(QLatin1Char('/')) ? other : QIcon::fromTheme(name, other);
}

// image://icon/<naam of pad>: een pictogram uit het thema (QIcon::fromTheme), of een bestand.
// image://icon/bestand:<pad>: het pictogram van een bestand op het bureaublad (een starter: zijn eigen Icon=,
// een map: een map, anders het pictogram van de soort bestand).
static QIcon bestandIcoon(const QString &pad, const QSize &maat)
{
    const QFileInfo info(pad);
    if (info.isDir())
        return QIcon::fromTheme(QStringLiteral("folder"));
    // Only a regular file is read (a pipe named *.desktop would make QSettings wait for a writer).
    if (pad.endsWith(QLatin1String(".desktop")) && info.isFile() && info.size() <= Plaatjes::MAX_BYTES) {
        QSettings starter(pad, QSettings::IniFormat);
        const QString naam = starter.value(QStringLiteral("Desktop Entry/Icon")).toString();
        if (naam.startsWith(QLatin1Char('/')))
            return QIcon(QPixmap::fromImage(Plaatjes::fromPath(naam, maat)));
        if (!naam.isEmpty())
            return themeIcon(naam);
    }
    static QMimeDatabase soorten;
    const QMimeType soort = soorten.mimeTypeForFile(info);
    return QIcon::fromTheme(soort.iconName(), QIcon::fromTheme(soort.genericIconName(),
                                                               QIcon::fromTheme(QStringLiteral("text-x-generic"))));
}

// Line icons (BugOS and Breeze) draw their strokes in the light theme's text colour; KDE's icon loader recolours them
// only when the KDE platform theme is loaded, and a QML Image keeps a loaded picture under its URL, so after switching
// to dark the icons stayed black. 'naam?kleur=RRGGBB' paints exactly those pixels in the colour the menu asks for
// (its own text colour), and the colour in the URL makes a theme switch load the icon again. Other colours (a red
// accent, the light tile of an app icon) stay as they are.
static bool isLijnkleur(QRgb p)
{
    static const QRgb lijnkleuren[] = {qRgb(0x16, 0x17, 0x1C), qRgb(0x23, 0x26, 0x29)};   // BugOS, Breeze
    for (const QRgb k : lijnkleuren) {
        if (qAbs(qRed(p) - qRed(k)) <= 10 && qAbs(qGreen(p) - qGreen(k)) <= 10 && qAbs(qBlue(p) - qBlue(k)) <= 10)
            return true;
    }
    return false;
}

static void kleurLijnen(QPixmap &pm, const QColor &doel)
{
    QImage beeld = pm.toImage().convertToFormat(QImage::Format_ARGB32);
    for (int y = 0; y < beeld.height(); ++y) {
        auto *rij = reinterpret_cast<QRgb *>(beeld.scanLine(y));
        for (int x = 0; x < beeld.width(); ++x) {
            if (qAlpha(rij[x]) > 0 && isLijnkleur(rij[x]))
                rij[x] = qRgba(doel.red(), doel.green(), doel.blue(), qAlpha(rij[x]));
        }
    }
    pm = QPixmap::fromImage(beeld);
}

class Pictogram : public QQuickImageProvider
{
public:
    Pictogram()
        : QQuickImageProvider(QQuickImageProvider::Pixmap)
    {
    }

    QPixmap requestPixmap(const QString &idMetOpties, QSize *maat, const QSize &gevraagd) override
    {
        const int b = gevraagd.width() > 0 ? gevraagd.width() : 48;
        const int h = gevraagd.height() > 0 ? gevraagd.height() : b;
        // 'name?fill=RRGGBB': the whole icon in one colour (on a button in the accent colour, in the quick menu). With
        // QPainter and not with a shader effect: that draws nothing when Qt Quick runs without a GPU.
        // 'naam?kleur=RRGGBB': the line colour of a line icon (kleurLijnen, above).
        QString id = idMetOpties;
        QColor fill, lijn;
        const int vraag = id.lastIndexOf(QLatin1Char('?'));
        if (vraag >= 0) {
            const QString optie = id.mid(vraag + 1);
            if (optie.startsWith(QLatin1String("fill=")) && optie.size() == 11) {
                fill = QColor(QLatin1Char('#') + optie.mid(5));
                id.truncate(vraag);
            } else if (optie.startsWith(QLatin1String("kleur=")) && optie.size() == 12) {
                lijn = QColor(QLatin1Char('#') + optie.mid(6));
                id.truncate(vraag);
            }
        }
        // Qt leaves what means something in a URL encoded in the id: a file "50% off" arrives as "50%25 off".
        id = QUrl::fromPercentEncoding(id.toUtf8());
        // melding:<n>: een beeld dat een melding als bytes meestuurde (het meldingenportaal), uit het geheugen.
        if (Plaatjes::isPlaatje(id)) {
            const QImage beeld = Plaatjes::haal(id);
            QPixmap pm = beeld.isNull() ? QPixmap() : QPixmap::fromImage(beeld.scaled(b, h, Qt::KeepAspectRatio,
                                                                                    Qt::SmoothTransformation));
            if (maat)
                *maat = pm.size();
            return pm;
        }
        QIcon ic;
        if (id.startsWith(QLatin1String("bestand:")))
            ic = bestandIcoon(id.mid(8), QSize(b, h));
        else if (id.startsWith(QLatin1Char('/'))) {
            // A path from an app: only a regular file is read (Plaatjes::fromPath). Never QIcon(path) or
            // QIcon::fromTheme(path): both open whatever is there, and a pipe makes the whole shell wait.
            const QImage bestand = Plaatjes::fromPath(id, QSize(b, h));
            ic = bestand.isNull() ? QIcon::fromTheme(QStringLiteral("application-x-executable"))
                                  : QIcon(QPixmap::fromImage(bestand));
        } else
            ic = themeIcon(id, QIcon::fromTheme(QStringLiteral("application-x-executable")));
        // Qt Quick already asks for device pixels (sourceSize times the screen's scale: 20 for 16 at 125 %). QIcon's
        // pixmap(size) would multiply by the scale once more (25 px), and Qt Quick then shrinks that back to 20: soft
        // icons at 125 % and 150 %. Ratio 1.0: exactly the pixels asked for, rendered sharp from the SVG.
        QPixmap pm = ic.pixmap(QSize(b, h), 1.0);
        if (fill.isValid() && !pm.isNull()) {
            QPainter verf(&pm);
            verf.setCompositionMode(QPainter::CompositionMode_SourceIn);
            verf.fillRect(pm.rect(), fill);
        } else if (lijn.isValid() && !pm.isNull()) {
            kleurLijnen(pm, lijn);
        }
        if (maat)
            *maat = pm.size();
        return pm;
    }
};

// image://photo/<path>: a picture file with as many pixels as the screen shows of it (the wallpaper). Image reads a file at
// sourceSize in the units of the window, so at 150 % it has two thirds of the pixels: blurry. For a provider Qt multiplies by the
// real scale of the window; QML itself only knows a whole number on Wayland (Screen.devicePixelRatio is 2 at 125 %) (B342).
// "?..." behind the path means nothing here: with something else there QML reads a file again that has a new picture under its old name.
class Photo : public QQuickImageProvider
{
public:
    Photo()
        : QQuickImageProvider(QQuickImageProvider::Image)
    {
    }

    QImage requestImage(const QString &id, QSize *size, const QSize &wanted) override
    {
        const QImage photo = Plaatjes::photo(QUrl::fromPercentEncoding(id.section(QLatin1Char('?'), 0, 0).toUtf8()), wanted);
        if (size)
            *size = photo.size();
        return photo;
    }
};

// What QML reads from the internet: the cover of what is playing, when the player gives an https address for it (a streaming app; a web
// page chooses its own). Image reads whatever comes back, so this looks at it first: only a photo, and no answer without an end (B638).
class Covers : public QNetworkAccessManager
{
public:
    using QNetworkAccessManager::QNetworkAccessManager;

protected:
    QNetworkReply *createRequest(Operation operation, const QNetworkRequest &request, QIODevice *data) override
    {
        constexpr qint64 MOST = 16 * 1024 * 1024;
        QNetworkRequest limited(request);
        limited.setTransferTimeout(30 * 1000);
        QNetworkReply *reply = QNetworkAccessManager::createRequest(operation, limited, data);
        connect(reply, &QNetworkReply::downloadProgress, reply, [reply](qint64 received) {
            if (received > MOST)
                reply->abort();
        });
        // This hears before QML does that everything is in (QML connects later). When nothing is left, QML shows no picture.
        connect(reply, &QNetworkReply::finished, reply, [reply]() {
            QByteArray all = reply->peek(reply->bytesAvailable());
            QBuffer file(&all);
            if (!file.open(QIODevice::ReadOnly) || Plaatjes::kindOf(file) != Plaatjes::Kind::Photo)
                reply->readAll();
        });
        return reply;
    }
};

class Internet : public QQmlNetworkAccessManagerFactory
{
public:
    QNetworkAccessManager *create(QObject *parent) override { return new Covers(parent); }
};

int main(int argc, char *argv[])
{
    if (PictureReader::isReader(argc, argv))
        return PictureReader::run(argc, argv);

    QGuiApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("bugos-shell"));
    app.setOrganizationName(QStringLiteral("BugOS"));
    app.setDesktopFileName(QStringLiteral("bugos-shell"));
    // De schil stopt niet als het laatste venster even weg is (een menu dat sluit).
    app.setQuitOnLastWindowClosed(false);

    QCommandLineParser opties;
    opties.addHelpOption();
    QCommandLineOption qmlOptie(QStringLiteral("qml"), QStringLiteral("QML-bestand"), QStringLiteral("pad"),
                                QStringLiteral("/usr/share/bugos/shell/Shell.qml"));
    QCommandLineOption geenDbus(QStringLiteral("geen-dbus"), QStringLiteral("Zonder D-Bus-namen"));
    QCommandLineOption stopNa(QStringLiteral("stop-na"), QStringLiteral("Stoppen na ms"), QStringLiteral("ms"));
    opties.addOptions({qmlOptie, geenDbus, stopNa});
    opties.process(app);

    // Er mag maar één schil tegelijk zijn (per gebruiker). Twee of drie tegelijk gaven twee of drie taakbalken op elkaar
    // (2026-11). Een tweede start stopt meteen; de eerste houdt het slot tot hij stopt (ook na een crash komt het vrij).
    QLockFile slot(QDir(QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation))
                       .filePath(QStringLiteral("bugos-shell.lock")));
    slot.setStaleLockTime(0);   // alleen 'vrij' als de schil die het heeft niet meer draait, nooit na een tijdje
    if (!opties.isSet(geenDbus) && !slot.tryLock(0)) {
        std::fprintf(stderr, "bugos-shell: er draait al een schil; deze stopt\n");
        return 0;
    }

    Opdracht opdracht;
    Meldingen meldingen;
    Schil schil;
    Instellingen instellingen;
    KdeGlobaal kdeGlobaal;   // SingleClick and AnimationDurationFactor from kdeglobals, live
    Osd osd;
    Systeemvak systeemvak(QDBusConnection::sessionBus());
    PortaalMeldingen portaal(&meldingen);
    SchermKeuze schermKeuze;
    // Every app that starts, by any route (Start, the taskbar, Files, Flatpak): "Recently used" in Start.
    AppStarts appStarts(QDBusConnection::sessionBus());
    // Game controllers for the controller overlay (the Guide button); the QML turns it on with the setting.
    Gamepads gamepads;
    Clipboard clipboard;   // what you copied stays when the app that you copied from closes (Klipper in a Plasma session)
    schil.zetInstellingen(&instellingen);   // setWallpaper bewaart de achtergrond zoals Instellingen
    if (!opties.isSet(geenDbus)) {
        // De andere namen van Plasma (het meldingenportaal van Flatpak-apps en de schermkeuze van Win+P) pas als de
        // schil het bureaublad van deze sessie is: als org.kde.plasmashell van ons is (meteen, of iets later als een
        // stoppende Plasma hem nog even had). Draait Plasma (de klassieke sessie, of iemand start bugos-shell met de
        // hand), dan krijgen we die naam nooit, en blijven we van de rest van Plasma af.
        QObject::connect(&schil, &Schil::bureaubladNaam, &portaal, [&portaal, &schermKeuze, &clipboard]() {
            clipboard.start();
            if (!portaal.aanmelden())
                std::fprintf(stderr, "bugos-shell: het meldingenportaal aanmelden lukte niet\n");
            if (!schermKeuze.aanmelden())
                std::fprintf(stderr, "bugos-shell: de schermkeuze (Win+P) aanmelden lukte niet\n");
        });
        // Eerst de meldingen: die zijn nodig vanaf het eerste moment van de sessie.
        if (!meldingen.aanmelden())
            std::fprintf(stderr, "bugos-shell: de meldingendienst is al van een ander programma\n");
        if (!schil.aanmelden())
            std::fprintf(stderr, "bugos-shell: org.kde.plasmashell is al van een ander programma\n");
        osd.aanmelden();   // op dezelfde verbinding als org.kde.plasmashell (Schil)
        systeemvak.start();
        if (!appStarts.start())
            std::fprintf(stderr, "bugos-shell: no systemd user manager on the session bus: app starts are not seen\n");
    }

    Internet internet;
    QQmlApplicationEngine engine;
    engine.setNetworkAccessManagerFactory(&internet);
    engine.addImageProvider(QStringLiteral("icon"), new Pictogram);   // dezelfde naam als in StartMenu.qml
    engine.addImageProvider(QStringLiteral("vak"), new VakPictogrammen);
    engine.addImageProvider(QStringLiteral("photo"), new Photo);
    engine.rootContext()->setContextProperty(QStringLiteral("opdracht"), &opdracht);
    engine.rootContext()->setContextProperty(QStringLiteral("meldingen"), &meldingen);
    engine.rootContext()->setContextProperty(QStringLiteral("schil"), &schil);
    engine.rootContext()->setContextProperty(QStringLiteral("instellingen"), &instellingen);
    engine.rootContext()->setContextProperty(QStringLiteral("kdeGlobaal"), &kdeGlobaal);
    engine.rootContext()->setContextProperty(QStringLiteral("systeemvak"), &systeemvak);
    engine.rootContext()->setContextProperty(QStringLiteral("osd"), &osd);
    engine.rootContext()->setContextProperty(QStringLiteral("schermkeuze"), &schermKeuze);
    engine.rootContext()->setContextProperty(QStringLiteral("appStarts"), &appStarts);
    engine.rootContext()->setContextProperty(QStringLiteral("gamepads"), &gamepads);
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed, &app,
                     []() { QCoreApplication::exit(1); }, Qt::QueuedConnection);
    engine.load(QUrl::fromLocalFile(opties.value(qmlOptie)));
    if (engine.rootObjects().isEmpty())
        return 1;

    if (opties.isSet(stopNa)) {
        QTimer::singleShot(opties.value(stopNa).toInt(), &app, []() {
            std::printf("bugos-shell: OK\n");
            std::fflush(stdout);
            QCoreApplication::exit(0);
        });
    }
    return app.exec();
}
