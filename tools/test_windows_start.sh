#!/usr/bin/bash
# Test van de Windows-overstap: elk startbestand (.bat) opent een script dat echt bestaat.
# Na een hernoeming opende "Start BugOS Switch.bat" nog het oude BugOS-Overstap.ps1, en omdat
# het venster verborgen is, gebeurde er dan helemaal niets (A030).
#
# Gebruik:  bash tools/test_windows_start.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fouten=0
aantal=0

for bat in "$ROOT"/windows-switch/*.bat; do
    # Elke "%~dp0naam.ps1" in het startbestand moet naast het startbestand staan.
    while IFS= read -r naam; do
        aantal=$((aantal + 1))
        if [ -f "$ROOT/windows-switch/$naam" ]; then
            echo "OK    $(basename "$bat") opent $naam"
        else
            echo "FOUT  $(basename "$bat") opent $naam, maar dat bestand bestaat niet"
            fouten=$((fouten + 1))
        fi
    done < <(tr -d '\r' <"$bat" | grep -o '%~dp0[^"]*\.ps1' | sed 's/^%~dp0//')
done

if [ "$aantal" -eq 0 ]; then
    echo "FOUT  geen startbestand gevonden dat een .ps1 opent"
    fouten=$((fouten + 1))
fi
# U284-U288: stap 2 alleen USB-schijven; ruimte telt wat er al staat; de juiste installatiekeuze; een halve download
# wordt opgeruimd; een volle schijf wordt zo genoemd. (Alleen het script lezen: PowerShell draait hier niet.)
PS="$(tr -d '\r' <"$ROOT/windows-switch/BugOS-Switch.ps1")"
controle() { if eval "$1"; then echo "OK    $2"; else echo "FOUT  $2"; fouten=$((fouten + 1)); fi; }
# Sinds 'één stick voor alles' (2026-11-30) gaan je bestanden altijd naar de BugOS-stick; die moet aan USB hangen.
controle 'grep -q "if (-not \$Test -and \$logisch -and -not (Test-UsbLetter \$logisch)) { continue }" <<<"$PS" && ! grep -q "DriveType -in 2, 3" <<<"$PS"' \
    "U284: je bestanden gaan nooit naar een schijf in de computer (D:), alleen naar de BugOS-stick aan USB"
# Sinds 'bestanden slimmer' staat de grootte eerst in $nodig (die noemt de melding ook), daarna de vergelijking.
# Sinds het werk naast het venster loopt (runspace), komen vrij en al via $Mee mee.
controle 'grep -q "\$nodig = Get-MeeneemGrootte" <<<"$PS" && grep -q "\$Mee.Vrij + \$Mee.Al -lt \$nodig" <<<"$PS"' "U286: nog een keer klikken telt wat er al op de schijf staat"
# The BugOS installer shows Anaconda's "Share disk with other operating systems" in its own words (iso_live/src/bugos_webui.py).
controle '! grep -q "choose \"Automatic\"" <<<"$PS" && grep -q "Share the disk with Windows or another system" <<<"$PS" && ! grep -q "Share disk with other operating systems" <<<"$PS"' \
    "U285: 'How to install' names the choice the installer really shows"
controle 'grep -q "if (-not \$gelukt) { Remove-Item -LiteralPath \$doel" <<<"$PS"' "U287: een halve download wordt opgeruimd"
controle 'grep -q "Get-Disk -ErrorAction Stop).BusType" <<<"$PS" && grep -q "MediaType)\" -like .External\*" <<<"$PS"' \
    "U296: een snelle USB-SSD (meldt zich als SCSI) staat toch in de lijst van stap 2"
controle 'grep -q "InnerException.Message" <<<"$PS"' "U298: een mislukte download zegt de echte reden erbij"
controle 'grep -q "De schijf is vol geraakt" <<<"$PS"' "U288: een stick die vol raakt, wordt zo genoemd"
controle 'grep -q "\$(\$schijf.UniqueId)\" -ne \$id" <<<"$PS" && grep -q "SchijfId., \"" <<<"$PS"' \
    "U370: stap 4 wist alleen de USB-stick die je koos (niet een andere die intussen hetzelfde nummer kreeg)"
# U396: alleen GTX 16 / RTX / MX 450+ krijgen de Nvidia-versie; een GTX 1060 of GT 1030 de gewone.
NV="$(python3 - "$ROOT/windows-switch/BugOS-Switch.ps1" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8-sig").read()
f = s[s.index("function Test-NieuweNvidia"):s.index("function Get-IsoSoort")]
pat = re.findall(r"-match '([^']+)'", f)   # (-notmatch 'NVIDIA' telt niet mee)
assert "-split ',\\s*'" in f, "per kaart"
def nieuw(g): return any("NVIDIA" in n.upper() and any(re.search(p, n, re.I) for p in pat) for n in re.split(r",\s*", g))
uit = {g: nieuw(g) for g in ("NVIDIA GeForce GTX 1060 6GB", "NVIDIA GeForce GT 1030", "NVIDIA GeForce MX350",
                              "NVIDIA GeForce RTX 3060", "NVIDIA GeForce GTX 1650", "NVIDIA GeForce MX450",
                              "NVIDIA T500", "NVIDIA T2000", "Intel(R) Arc(TM) A770 Graphics, NVIDIA GeForce GTX 1060")}
print("ok" if list(uit.values()) == [False, False, False, True, True, True, True, True, False] else uit)
PY
)"
controle '[ "$NV" = ok ] && grep -q "if (Test-NieuweNvidia \$gpu) { .nvidia. }" <<<"$PS" && grep -q "Name) -join .\\(, \\). *$" <<<"$(grep -A1 "function Get-IsoSoort" <<<"$PS")"' \
    "U396/U408: alleen GTX 16, RTX en MX 450+ krijgen de Nvidia-versie; oudere kaarten de gewone ($NV)"
# U446: BugOS naast Windows: de klok van Windows op UTC (anders 1-2 uur verschil na elke wissel). Sinds 'Ruimte maken'
# weg is (het installatieprogramma maakt zelf ruimte), gebeurt dat bij de USB-stick: die stap is verplicht.
controle 'grep -A2 "Write-BugOSStick \$IsoPad \$SchijfNummer \$melden" <<<"$PS" | grep -q "Set-KlokUtc" && ! grep -q "Invoke-Krimp\|Write-IsoNaarSchijf" <<<"$PS" && grep -A2 "function Set-KlokUtc" <<<"$PS" | grep -q "RealTimeIsUniversal.*-Value 1 -Type DWord"' \
    "U446/U453: naast Windows loopt de klok niet verkeerd (Windows op UTC, bij het maken van de USB-stick)"
# U535: naast BugOS gaat Windows 'Snel opstarten' uit (anders blijft de Windows-schijf half in slaap: bestanden kwijt).
controle 'grep -A6 "function Set-KlokUtc" <<<"$PS" | grep -q "HiberbootEnabled.*-Value 0"' \
    "U535: de Windows-tool zet 'Snel opstarten' uit (de Windows-schijf blijft niet half in slaap)"
# U536: publiceren kan alleen met de bouw 'latest' (geen ISO die pc's voor altijd op een testbranch zet).
controle 'grep -q "\[ \"\$PUBLICEREN\" = true \] && \[ \"\$TAG\" != latest \]" "$ROOT/.github/workflows/iso.yml"' \
    "U536: een ISO publiceren kan alleen van 'latest'"
# Een echte USB-stick blijft na Clear-Disk MBR: Initialize-Disk alleen als hij echt leeg (RAW) is, anders
# 'The disk has already been initialized' (gevonden op een echte stick; de nep-schijf in de zelftest wordt wel RAW).
controle 'grep -A20 "function Clear-Stick" <<<"$PS" | grep -B1 "Initialize-Disk" | grep -q "if (\$stijl -eq .RAW.)"' \
    "Switch: een USB-stick die na het wissen MBR blijft, wordt niet opnieuw geinitialiseerd"
# Windows 11 opent een .bat in Terminal; daar verbergt -WindowStyle Hidden niets. Via conhost --headless en start.
controle 'tr -d "\r" <"$ROOT/windows-switch/Start BugOS Switch.bat" | grep -q "^ *start \"\" \"%SystemRoot%.System32.conhost.exe\" --headless powershell.exe"' \
    "Switch: het startbestand laat geen zwart venster openstaan (conhost --headless)"
# [math]::Max(1, $groot) kiest in PowerShell de Int32-versie: met BugOS (meer dan 2 GB) ging de stick stuk.
controle '! grep -nE "\[math\]::M(in|ax)\([0-9]+, *\\\$(teller|groot|grootte|totaal|kanWeg|squash|efiBytes)" <<<"$PS" && grep -q "\[math\]::Max(\[int64\]1, \[int64\]\$teller.Totaal)" <<<"$PS"' \
    "Switch: rekenen met de grootte van BugOS (meer dan 2 GB) gaat niet in een Int32"
# De pagina's op naam: elk nummer in $script:Bladen moet de pagina met de goede kop zijn (eerst stonden ze door elkaar).
BLADEN="$(python3 - "$ROOT/windows-switch/BugOS-Switch.ps1" <<'PY'
import re, sys
s = open(sys.argv[1], encoding="utf-8-sig").read()
koppen = re.findall(r"\$Paginas \+= \{\s*\n\s*\$kop\.Text = \(T '([^']+)'", s)
kaart = dict(re.findall(r"(\w+) = \$Paginas\[(\d)\]", s[s.index("$script:Bladen = @{"):s.index("function Get-Volgorde")]))
verwacht = {"welkom": "Welkom", "controle": "Kan mijn computer", "bestanden": "Je bestanden", "einde": "Zo installeer",
            "stick": "BugOS op een USB-stick", "kiezen": "Wat neem je mee"}
fout = [n for n, begin in verwacht.items() if n not in kaart or not koppen[int(kaart[n])].startswith(begin)]
# Precies zes pagina's: 'Waar komt BugOS?' en 'Ruimte maken' zijn weg (wens van de eigenaar, 2026-11-30).
print("ok" if not fout and len(kaart) == 6 and len(koppen) == 6 else f"fout: {fout} {kaart} {koppen}")
PY
)"
controle '[ "$BLADEN" = ok ]' "Switch: elke stap toont zijn eigen pagina ($BLADEN)"
# Eén stick voor alles (wens van de eigenaar, 2026-11-30): eerst 'Kies wat meegaat' (dan weet je hoe groot de stick moet
# zijn), dan de stick, dan het kopiëren, altijd dezelfde stappen. De regels van 'Niet mee' gaan naar robocopy (als /XF en
# /XD, ook bij de extra mappen); de vinkjes en regels gaan mee naar het werk naast het venster.
controle 'grep -q "\$v = @(.welkom., .controle., .kiezen., .stick., .bestanden., .einde.)" <<<"$PS" && ! grep -q "script:Plek" <<<"$PS"' \
    "Switch: kiezen, dan de stick, dan kopiëren; geen stap die er stappen bij doet"
controle 'grep -q "if ((Get-Blad) -eq .stick. -and -not \$script:StickKlaar) { return \$false }" <<<"$PS" && grep -q "verder.Enabled = -not \$bezig -and (Test-MagVerder)" <<<"$PS"' \
    "Switch: zonder BugOS-stick kun je niet verder (de stick maken is verplicht)"
# Een backup die al op de stick staat: eerst naar de computer (vóór het wissen), daarna terug (na het afronden).
BEWAAR="$(python3 - "$ROOT/windows-switch/BugOS-Switch.ps1" <<'PY'
import sys
s = open(sys.argv[1], encoding="utf-8-sig").read()
f = s[s.index("function Write-BugOSStick"):s.index("function Reset-Stick")]
weg, wis, terug, af = f.index("Copy-Backup $opStick $Bewaar"), f.index("Clear-Stick $nummer"), f.index("Copy-Backup $Bewaar $opStick"), f.index("-MbrType 0xEF")
# An existing keep folder is never emptied: it can hold the only full copy (2026-12 review).
leeg = "Remove-Item -LiteralPath $Bewaar -Recurse -Force\n" in f[:wis]
print("ok" if weg < wis < af < terug and not leeg else f"order: keep {weg}, wipe {wis}, finish {af}, back {terug}, emptied {leeg}")
PY
)"
controle '[ "$BEWAAR" = ok ] && grep -q "\$usbArgs += @(.-BewaarMap., " <<<"$PS"' \
    "Switch: een backup op de stick wordt bewaard vóór het wissen en daarna teruggezet ($BEWAAR)"
controle 'grep -q "Test-PastOpStick (\[int64\]\$stick.Size) \$n.Bestanden \$n.BugOS" <<<"$PS" && grep -q "Get-UsbAdvies \$totaal \$bugos" <<<"$PS"' \
    "Switch: de stickmaat telt BugOS zelf mee, en een te kleine stick krijgt een waarschuwing vóór het wissen"
controle 'grep -q "& \$meld (\[bool\]\$standaard -and (Test-Mee .firefox.)) (T .Firefox meenemen" <<<"$PS"' \
    "Switch: 'Firefox meenemen...' staat er alleen als er een Firefox is"
controle '[ "$(grep -c "/XF desktop.ini Thumbs.db @uitArg" <<<"$PS")" -eq 2 ] && grep -q "(@(\$namen) + @(./XD.) + @(\$namen))" <<<"$PS"' \
    "Switch: wat je bij 'Niet mee' uitsluit, slaat robocopy over (vaste en extra mappen, bestanden en mappen)"
controle 'grep -q "Mee\[.NietMee.\] = @(\$script:NietMee)" <<<"$PS" && grep -q "Set-NietMee \$Mee.NietMee" <<<"$PS" && grep -q "Set-Uitsluiten \$Mee.Uitsluiten" <<<"$PS"' \
    "Switch: de vinkjes en 'Niet mee' gaan mee naar het werk naast het venster"
# Weghalen van oude resten: alleen binnen de map BugOS-Switch op de USB-schijf, en pas na een vraag.
controle 'grep -A4 "function Get-OudeResten" <<<"$PS" | grep -q "BugOS-Switch" && grep -A8 "function Remove-OudeResten" <<<"$PS" | grep -q "\$basis = \[System.IO.Path\]::GetFullPath(\$doel)" && grep -A8 "function Remove-OudeResten" <<<"$PS" | grep -q "StartsWith(\$basis" && grep -q "\$resten.Count -gt 0" <<<"$PS"' \
    "Switch: oude resten gaan alleen uit BugOS-Switch op de schijf weg, en pas na een vraag"
# UX check (S10-S13): the step list, an empty USB list, stopping, and the stick list. (Reads the script only.)
controle 'grep -q "\$script:Gedaan.Contains(\$blad)" <<<"$PS" && grep -q "Zet-Gedaan .stick." <<<"$PS" && grep -q "Zet-Gedaan .bestanden." <<<"$PS"' \
    "Switch: the step list marks the stick and the files only when that was done"
controle '[ "$(grep -c "Nieuw-OpnieuwKnop (" <<<"$PS")" -ge 2 ] && ! grep -q "click Back and Next again" <<<"$PS"' \
    "Switch: an empty USB list has a 'Look again' button (no Back and Next needed)"
controle 'grep -q "\-StopKnop \$script:W.downloadStop" <<<"$PS" && grep -q "\-StopKnop \$script:W.kopieStop" <<<"$PS" && grep -q "BeginStop" <<<"$PS" && grep -q "if (\$w.Gestopt) { \$staat\[.Fout.\] = \$null }" <<<"$PS"' \
    "Switch: downloading and copying have a Stop button; stopping is not shown as an error"
controle '! grep -q "Items.Add(\"#\$(\$s.Number)" <<<"$PS" && grep -q "(disk \$(\$sticks\[\$i\].Number))" <<<"$PS"' \
    "Switch: the stick list shows the name and size; the disk number only for two equal sticks"
echo "$fouten fout(en)."
[ "$fouten" -eq 0 ]
