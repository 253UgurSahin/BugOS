// Activation: a start token (xdg-activation) for a program that the user opens from the shell.
//
// On Wayland a window that is already open only comes to the front with a token from KWin for the click that asked for it.
// Without one KWin leaves the window where it is and marks it as 'demands attention': starting an open program again from
// Start, a click on its notification and a click on its tray icon all seemed to do nothing. KWin gives the token to the
// program that got the last click or key press, so the shell asks for it and hands it on: XDG_ACTIVATION_TOKEN for a
// program it starts (Opdracht::open), ActivationToken for a notification, ProvideXdgActivationToken for a tray icon.
#pragma once

#include <QString>

#include <functional>

namespace Activation
{
using Answer = std::function<void(const QString &token)>;

// Ask for a token for what the user did just now, then call 'then' with it. An empty token means there is none (no Wayland,
// built without KWindowSystem, or KWin did not answer within a second): the program opens without it. When there is nothing
// to ask, 'then' runs before this returns. appId: the program, as the name of its .desktop file without '.desktop'; empty
// when it is not known.
void withToken(const QString &appId, Answer then);

// For the tests: who gives the tokens instead of KWin. Empty: KWin again.
void setSource(std::function<void(const QString &appId, Answer then)> source);
}
