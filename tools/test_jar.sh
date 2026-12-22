#!/usr/bin/bash
# shellcheck disable=SC2016,SC2034  # the $ in the fake programs and checks is meant (it is run later)
# Test of bugos-jar: a .jar starts with Java in its own folder, and when it does not start, the window says why (a
# Minecraft mod, a too-old Java, a broken download). With fake programs (java, the BugOS question window).
#
# Usage:  bash tools/test_jar.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)" && [ -d "$TMP" ] || { echo "FAIL  mktemp failed, nothing run"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/thuis" "$TMP/Downloads met spatie"
fouten=0
klopt() { if eval "$1"; then echo "OK    $2"; else echo "FAIL  $2"; fouten=$((fouten + 1)); fi; }
nep() { printf '#!/usr/bin/bash\n%s\n' "$2" >"$TMP/bin/$1"; chmod +x "$TMP/bin/$1"; }

sed "s|/usr/share/bugos|$ROOT/system_files/usr/share/bugos|g" "$ROOT/system_files/usr/bin/bugos-jar" >"$TMP/jar"
export BUGOS_VRAAG="$TMP/bin/bugos-vraag"
nep bugos-vraag 'printf "%s\n" "$@" >>"'"$TMP"'/dialogen"'
export BUGOS_JAVA="$TMP/bin/java"
draai() { HOME="$TMP/thuis" PATH="$TMP/bin:$PATH" LANG=en_US.UTF-8 bash "$TMP/jar" "$1" >/dev/null 2>&1; echo $?; }
JAR="$TMP/Downloads met spatie/TechnicLauncher.jar"
touch "$JAR"

# 1. A launcher: java -jar <the file>, in the folder of the .jar, and no window when it worked.
nep java 'printf "%s|%s\n" "$PWD" "$*" >"'"$TMP"'/gestart"; exit 0'
: >"$TMP/dialogen"
code="$(draai "$JAR")"
klopt '[ "$code" = 0 ] && [ "$(cat "$TMP/gestart")" = "$TMP/Downloads met spatie|-jar $JAR" ] && [ ! -s "$TMP/dialogen" ]' \
    "a .jar starts as 'java -jar <file>' in its own folder, without a window ($(cat "$TMP/gestart" 2>/dev/null))"

# 2. A Minecraft mod (no Main-Class): a calm explanation where it belongs, not an error.
nep java 'echo "no main manifest attribute, in $2" >&2; exit 1'
: >"$TMP/dialogen"
draai "$JAR" >/dev/null
klopt 'grep -qx info "$TMP/dialogen" && grep -q "mods" "$TMP/dialogen"' "a mod (no Main-Class): says it is a part, put it in 'mods'"
# B128: a name with a character that turns it around ('Invoice_<U+202E>fdp.jar' looks like 'Invoice_raj.pdf') has a mark in it.
TURNED="$TMP/Invoice_"$'\xe2\x80\xae'"fdp.jar"
touch "$TURNED"
: >"$TMP/dialogen"
draai "$TURNED" >/dev/null
klopt 'grep -qF "Invoice_�fdp.jar" "$TMP/dialogen" && ! grep -qaF $'"'\\xe2\\x80\\xae'"' "$TMP/dialogen"' \
    "B128: a name that turns itself around has a mark in it ($(grep -m1 Invoice "$TMP/dialogen" | cat -v))"

# 3. Too old Java, broken download, other error: the reason is in the window.
nep java 'echo "java.lang.UnsupportedClassVersionError: has been compiled by a more recent version" >&2; exit 1'
: >"$TMP/dialogen"
draai "$JAR" >/dev/null
klopt 'grep -qx fout "$TMP/dialogen" && grep -q "newer Java" "$TMP/dialogen"' "a program for a newer Java: says so"
nep java 'echo "Error: Invalid or corrupt jarfile $2" >&2; exit 1'
: >"$TMP/dialogen"
draai "$JAR" >/dev/null
klopt 'grep -q "Download it again" "$TMP/dialogen"' "a broken download: download it again"
nep java 'printf "Exception in thread main java.lang.RuntimeException: no display\n\tat a.B.c(B.java:1)\n" >&2; exit 1'
: >"$TMP/dialogen"
draai "$JAR" >/dev/null
klopt 'grep -q "no display" "$TMP/dialogen" && ! grep -q "B.java" "$TMP/dialogen" && grep -q "jar.log" "$TMP/dialogen"' \
    "another error: Java's own words (without the stack lines) and where the log is"

# The log: a new one for every start, with the one before it in jar.log.1. It grew with every start, and a launcher
# writes the whole log of the game there (B054).
export XDG_CACHE_HOME="$TMP/cache"
nep java 'head -c 300000 /dev/zero | tr "\0" x; echo; echo "start $(cat "'"$TMP"'/start")"; echo "warning" >&2'
for n in 1 2 3; do echo "$n" >"$TMP/start"; draai "$JAR" >/dev/null; done
logs="$(cd "$TMP/cache/bugos" && for f in jar.log*; do echo "$f: $(grep -a "^start" "$f" | tr '\n' ' ')$(($(stat -c %s "$f") / 100000))00 kB"; done)"
klopt '[ "$logs" = "jar.log: start 3 300 kB
jar.log.1: start 2 300 kB" ] && grep -qx warning "$TMP/cache/bugos/jar.log"' "the log has the last start, and jar.log.1 the one before it (${logs//$'\n'/, })"

# 4. No Java at all, and a file that is not there.
export BUGOS_JAVA=""
: >"$TMP/dialogen"
code="$(HOME="$TMP/thuis" PATH="$TMP/bin:/usr/bin:/bin" LANG=en_US.UTF-8 bash -c 'command -v java >/dev/null && exit 99; bash "$1" "$2"' _ "$TMP/jar" "$JAR" >/dev/null 2>&1; echo $?)"
klopt '[ "$code" = 99 ] || grep -q "Java is not on this computer" "$TMP/dialogen"' "without Java: says Java is missing"
code="$(draai "$TMP/weg.jar")"
klopt '[ "$code" = 1 ] && grep -q "File not found" "$TMP/dialogen"' "a file that is not there: says so"

# 5. The double-click goes here: Files (EIGEN_OPENER) and the default app for .jar.
klopt 'grep -q "\".jar\": \"bugos-jar\"" "$ROOT/system_files/usr/lib/bugos/python/bugos_files_bewerken.py"' "Files opens a .jar with bugos-jar"
klopt 'grep -qx "application/x-java-archive=bugos-jar.desktop" "$ROOT/system_files/etc/xdg/kde-mimeapps.list" && grep -q "^Exec=bugos-jar %f" "$ROOT/system_files/usr/share/applications/bugos-jar.desktop"' \
    "the default app for application/x-java-archive is bugos-jar"
klopt 'grep -qx "java-25-openjdk" "$ROOT/build_files/packages.txt"' "Java is in the image (packages.txt)"

if [ "$fouten" -gt 0 ]; then
    echo "$fouten check(s) failed."
    exit 1
fi
echo "All good."
