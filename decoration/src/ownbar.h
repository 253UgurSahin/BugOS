// The apps that draw their own title bar (/usr/share/bugos/own-title-bar): KWin gives their windows no bar, only the
// shadow, the outline, the rounded corners and the resize borders.
#pragma once

#include <QSet>
#include <QString>

namespace BugOS
{

class OwnBarList
{
public:
    // The list file: $BUGOS_OWN_TITLE_BAR_LIST (tests) or /usr/share/bugos/own-title-bar.
    static QString path();

    // The app ids in the text of the list: one per line, '#' starts a comment, a '.desktop' ending is dropped.
    static QSet<QString> parse(const QByteArray &text);

    // The app id in KWin's window class "<resource name> <resource class>": the last word (on Wayland the
    // resource class is the app id, the .desktop name that maak_app sets).
    static QString appId(const QString &windowClass);

    // Reads the list again (at the first use and when KWin reconfigures the decorations).
    void reload();
    // The list as read from text (tests).
    void setIds(const QSet<QString> &ids);

    // Whether a window draws its own bar. Modal dialogs never do: they keep KWin's bar.
    bool ownsBar(const QString &windowClass, bool modal) const;

    // The list KWin's decorations share.
    static OwnBarList &shared();

private:
    QSet<QString> m_ids;
    bool m_loaded = false;
};

} // namespace BugOS
