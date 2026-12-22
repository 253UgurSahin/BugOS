// A value from another program, taken apart only when it has the form that was agreed.
//
// In a variant ('v': a property, a hint, a menu) any program can send anything. QtDBus does not look when it takes a value
// apart: with another form than it has, it reads through a null pointer and that ends the shell.
#pragma once

#include <QDBusArgument>
#include <QVariant>

// form: the D-Bus signature of T, for instance "a(iiay)". False when the value is something else; 'out' is then left alone.
template<typename T>
bool takeApart(const QVariant &value, const char *form, T &out)
{
    if (value.metaType() != QMetaType::fromType<QDBusArgument>())
        return false;
    const QDBusArgument arg = value.value<QDBusArgument>();
    if (arg.currentSignature() != QLatin1String(form))
        return false;
    arg >> out;
    return true;
}
