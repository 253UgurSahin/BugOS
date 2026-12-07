# shellcheck shell=bash
# Gelezen door startplasma bij het begin van elke sessie (vóór het doorgeven van de omgeving aan systemd).
# 'Openen' en 'Opslaan als' van BugOS (bugos-kiezen) in elke app: apps vragen het venster aan de portal, en de portal
# vraagt het aan BugOS (FileChooser=bugos;kde, zie style.sh). Flatpak-apps doen dat al vanzelf; zo ook:
#   PLASMA_INTEGRATION_USE_PORTAL=1   Qt- en KDE-apps (anders tekenen ze het KDE-venster zelf, in hun eigen proces)
#   GTK_USE_PORTAL=1                  GTK3-apps (en Firefox buiten Flatpak)
export PLASMA_INTEGRATION_USE_PORTAL=1
export GTK_USE_PORTAL=1
