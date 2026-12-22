// Game controllers for the controller overlay (ControllerOverlay.qml): the Guide button (Xbox, PS or Home button)
// opens it, and while it is open the D-pad or left stick moves through it, A chooses and B closes.
//
// Input comes straight from evdev: every /dev/input/event* that is a gamepad (it has BTN_SOUTH). Only the signed-in
// user's joystick nodes can be opened at all (systemd's 70-uaccess.rules tags ID_INPUT_JOYSTICK devices; keyboards
// and mice stay root:input), so the shell never reads a keyboard. Steam Input's virtual pads are skipped: they are
// the same controller again and would open the overlay twice.
//
// The game keeps every press while the overlay is closed: the nodes are read, never grabbed. Only while it is open
// (grab(true)) does the shell take the controllers with EVIOCGRAB, so the game does not see you move through the
// overlay; closing gives them back at once.
//
// Under gamescope (Console mode) there is no overlay: Steam's own Guide menu is in charge there (available = false).
// In tests BUGOS_INPUT_DIR points at a folder of FIFOs and BUGOS_GAMEPADS_FAKE=1 treats each as a gamepad with a
// Guide button (no ioctls).
#pragma once

#include <QHash>
#include <QList>
#include <QObject>
#include <QString>

class QFileSystemWatcher;
class QSocketNotifier;
class QTimer;

// What one controller's events mean for the overlay. Pure (no files, no clock): the tests feed it events and times.
class PadMachine
{
public:
    enum Action { None, Guide, Up, Down, Left, Right, Accept, Back };

    // Hold mode (Settings > Devices > Controllers > Guide button: Hold): the Guide button opens the overlay after
    // HoldMs held down. Press mode: when it is let go, if it was not held longer than PressMaxMs. Either way not when
    // another button was pressed while it was down: Guide + a button is a chord for Steam and others.
    bool hold = false;
    static constexpr int HoldMs = 600;
    static constexpr int PressMaxMs = 1000;
    // A direction held down repeats (the volume slider): after RepeatDelayMs, every RepeatMs.
    static constexpr int RepeatDelayMs = 400;
    static constexpr int RepeatMs = 120;

    QList<Action> feed(int type, int code, int value, qint64 ms);
    // Time passed without events: a Guide button held long enough, a direction that repeats.
    QList<Action> tick(qint64 ms);
    // Events are lost, and so perhaps the one that let go of what was held: nothing is held any more. A Guide button that is down
    // at this moment does nothing until the next press, because it may have been part of a shortcut.
    void lost(bool guideDown, qint64 ms);
    // Something is pending that only tick() can finish.
    bool needsTick() const { return m_guideDown >= 0 || m_held != None; }
    // A stick's range from EVIOCGABS (axis 0 = X, 1 = Y).
    void setRange(int axis, int minimum, int maximum);

private:
    QList<Action> source(int &state, int value, Action negative, Action positive, qint64 ms);

    qint64 m_guideDown = -1;
    bool m_chord = false;
    bool m_fired = false;
    Action m_held = None;
    qint64 m_heldSince = -1;
    qint64 m_lastRepeat = -1;
    int m_hat[2] = {0, 0};
    int m_stick[2] = {0, 0};
    int m_dpad[4] = {0, 0, 0, 0};   // up, down, left, right
    int m_min[2] = {-32768, -32768};
    int m_max[2] = {32767, 32767};
};

class Gamepads : public QObject
{
    Q_OBJECT
    // On while Settings > Devices > Controllers > Controller overlay is on (the QML binds it). Off: no device open.
    Q_PROPERTY(bool enabled READ enabled WRITE setEnabled NOTIFY enabledChanged)
    Q_PROPERTY(bool holdMode READ holdMode WRITE setHoldMode NOTIFY holdModeChanged)
    Q_PROPERTY(bool grabbed READ grabbed NOTIFY grabbedChanged)
    Q_PROPERTY(int count READ count NOTIFY countChanged)
    // The controller whose Guide button opened the overlay: its name and battery (-1: none reported).
    Q_PROPERTY(QString lastName READ lastName NOTIFY lastChanged)
    Q_PROPERTY(int lastBattery READ lastBattery NOTIFY lastChanged)
    // False in gamescope (Console mode): Steam's own overlay is in charge.
    Q_PROPERTY(bool available READ available CONSTANT)

public:
    explicit Gamepads(QObject *parent = nullptr);
    ~Gamepads() override;

    bool enabled() const { return m_enabled; }
    void setEnabled(bool on);
    bool holdMode() const { return m_hold; }
    void setHoldMode(bool hold);
    bool grabbed() const { return m_grabbed; }
    int count() const { return int(m_pads.size()); }
    QString lastName() const { return m_lastName; }
    int lastBattery() const { return m_lastBattery; }
    bool available() const;

    // Take (or give back) every controller while the overlay is open.
    Q_INVOKABLE void grab(bool on);
    // Is this window Steam, or a game Steam started (its overlay is injected there)? Then the Guide button is Steam's.
    Q_INVOKABLE bool steamOwns(int pid, const QString &appId) const;
    // Close game, when the window did not close itself: SIGTERM, only to a process of this user (and never the shell).
    Q_INVOKABLE bool endProcess(int pid);
    Q_INVOKABLE void rescan();

    // For the tests: what one /proc/<pid>/environ says.
    static bool steamEnvironment(const QByteArray &environ);
    static bool steamAppId(const QString &appId);

signals:
    void enabledChanged();
    void holdModeChanged();
    void grabbedChanged();
    void countChanged();
    void lastChanged();
    void guide();
    void navigate(const QString &direction);   // up, down, left, right
    void accept();
    void back();

private:
    struct Pad {
        int fd = -1;
        QString node;     // event12
        QString name;
        QSocketNotifier *notifier = nullptr;
        PadMachine machine;
        bool grabbed = false;
    };

    void openPad(const QString &node);
    void closePad(const QString &node);
    void closeAll();
    void readPad(const QString &node);
    QList<PadMachine::Action> catchUp(Pad &pad);
    void act(const QString &node, const QList<PadMachine::Action> &actions);
    void tick();
    void armTick();
    void setGrab(Pad &pad, bool on);
    int batteryOf(const QString &node) const;
    QString inputDir() const;
    bool fake() const;

    bool m_enabled = false;
    bool m_hold = false;
    bool m_grabbed = false;
    QString m_lastName;
    int m_lastBattery = -1;
    qint64 m_lastGuide = -1;
    QHash<QString, Pad> m_pads;
    QFileSystemWatcher *m_watcher = nullptr;
    QTimer *m_tick = nullptr;
    QTimer *m_settle = nullptr;
};
