#Requires -Version 5.1
<#
.SYNOPSIS
    BugOS Switch - van Windows naar BugOS, met één USB-stick voor alles.

.DESCRIPTION
    Jip-en-Janneke (de volgorde staat bij Get-Volgorde):
      1. Controleren      - kan deze computer BugOS draaien?
      2. Kies wat meegaat - vinkjes per map, per browserprofiel en per soort instelling,
                            regels voor wat thuisblijft zoals *node*. Hier zie je ook
                            meteen hoe groot je USB-stick moet zijn: BugOS zelf PLUS
                            je bestanden, want alles komt op één stick. Is de stick
                            die erin zit te klein, dan zegt deze stap dat al.
      3. USB-stick maken  - BugOS op de stick zetten (die blijft bruikbaar in Windows:
                            een exFAT-schijf BUGOS, zie 4b hieronder). Verplicht: zonder
                            BugOS-stick kun je niet verder. Staat er al een backup van je
                            bestanden op de stick, dan bewaart de Switch die zolang op
                            deze computer en zet hem daarna terug.
      4. Meenemen         - je documenten, foto's, muziek, video's, bureaublad, downloads,
                            bladwijzers en achtergrond naar de BugOS-stick, plus je
                            instellingen, de NAMEN van je wifi-netwerken, je netwerkprinters
                            en een lijstje van je programma's (formaat 2, zie FORMAT.md).
                            Nooit wachtwoorden.
      5. Zo installeer je - waar BugOS komt (in plaats van Windows, ernaast of op een andere
                            schijf) kies je pas in het installatieprogramma op de stick.
                            Dat kan zelf Windows kleiner maken ('Eerst ruimte maken').
    Wens van de eigenaar (2026-11-30): de oude stap 'Waar komt BugOS?' en 'Ruimte maken' zijn weg. Die keuze veranderde
    het aantal stappen onderweg (eerst 'stap 2 van 6', later 'stap 4 van 5'), en de stick moest toch altijd gemaakt
    worden. Eerst kiezen wat meegaat en dán de stick maken: zo weet de Switch hoe groot de stick moet zijn.
    In de code heten de pagina's naar hun naam (welkom, controle, kiezen, stick, bestanden, einde), zie $script:Bladen.

    Starten: dubbelklik op "Start BugOS Switch.bat".

    Licentie: PolyForm Noncommercial 1.0.0 (zie LICENSE en NOTICE.md). Onderdeel van BugOS.
#>

param(
    # Alleen intern gebruikt: dezelfde stap opnieuw starten als beheerder.
    [ValidateSet('', 'Usb', 'Herstel', 'Foto', 'Zelftest')] [string] $Taak = '',
    [string] $IsoPad = '',
    [int] $SchijfNummer = -1,
    # Welke schijf het precies moet zijn (gekozen bij 'USB-stick maken'): na eruit halen/insteken kan een andere hetzelfde
    # nummer krijgen (U370).
    [string] $SchijfId = '',
    # Waar een beheerder-taak zijn voortgang neerzet (het hoofdvenster leest het; zo blijft dat venster bewegen).
    [string] $VoortgangBestand = '',
    # Alleen bij -Taak Usb: staat er al een backup (de map BugOS-Switch) op de stick, dan zet de taak die eerst in deze
    # map op de computer, maakt de stick, en zet hem daarna terug. Leeg = er is niets te bewaren (of het past niet).
    [string] $BewaarMap = '',
    # Alleen voor de zelftest op GitHub: ook een nep-schijf uit een bestand (VHD) mag, nooit een echte vaste schijf.
    [switch] $TestSchijf,
    # Taal kiezen (nl of en). Leeg = de taal van Windows.
    [ValidateSet('', 'nl', 'en')] [string] $Taal = '',
    # Alleen voor de bouwstraat: plaatjes van elke pagina maken.
    [string] $FotoMap = '',
    [double] $FotoSchaal = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Welke versie dit is: staat in de titelbalk en onderin de zijbalk, zodat je ziet of je de nieuwste hebt.
$script:Versie = '2026.12.12-1'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
# In de zelftest (GitHub): een fout in het venster (bijv. in het klokje) moet een echte fout zijn, geen foutvenster
# waar niemand op klikt (dan bleef de zelftest een kwartier hangen).
try { if ((Test-Path variable:Taak) -and $Taak -eq 'Zelftest') { [System.Windows.Forms.Application]::SetUnhandledExceptionMode('ThrowException') } } catch { Write-Verbose 'Kan niet meer (er is al een venster).' }

# ------------------------------------------------------------------ taal --
$script:NL = (Get-Culture).TwoLetterISOLanguageName -eq 'nl'
if ((Test-Path variable:Taal) -and $Taal) { $script:NL = $Taal -eq 'nl' }
function T([string] $nl, [string] $en) { if ($script:NL) { $nl } else { $en } }

function Test-Beheerder {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Start-AlsBeheerder([string[]] $Argumenten) {
    $pad = $PSCommandPath
    $alles = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$pad`"") + $Argumenten
    if ((Test-Path variable:Taal) -and $Taal) { $alles += @('-Taal', $Taal) }
    try {
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $alles -Verb RunAs -PassThru -Wait
        return $p.ExitCode
    } catch {
        # Bijvoorbeeld: de gebruiker drukte op 'Nee' bij de beheerder-vraag.
        return -1
    }
}

function Toon([string] $tekst, [string] $soort = 'Information') {
    # In de zelftest (GitHub) klikt niemand: dan alleen opschrijven, nooit een venster dat blijft wachten.
    if ((Test-Path variable:Taak) -and $Taak -eq 'Zelftest') { Write-Host "MELDING ($soort): $tekst"; return }
    [void][System.Windows.Forms.MessageBox]::Show($tekst, 'BugOS Switch', 'OK', $soort)
}

function Vraag([string] $tekst) {
    if ((Test-Path variable:Taak) -and $Taak -eq 'Zelftest') { Write-Host "VRAAG (nee): $tekst"; return $false }
    [System.Windows.Forms.MessageBox]::Show($tekst, 'BugOS Switch', 'YesNo', 'Warning') -eq 'Yes'
}

# ============================================================ 1. CONTROLE ==

function Get-Controle {
    $uitslag = New-Object System.Collections.Generic.List[object]
    function Voeg([string] $naam, [bool] $ok, [string] $tekst, [bool] $waarschuwing = $false) {
        $uitslag.Add([pscustomobject]@{ Naam = $naam; Ok = $ok; Tekst = $tekst; Waarschuwing = $waarschuwing })
    }

    $is64 = [Environment]::Is64BitOperatingSystem
    Voeg (T '64-bit' '64-bit') $is64 ($(if ($is64) { T 'Je computer is 64-bit. Goed.' 'Your computer is 64-bit. Good.' } else { T 'BugOS heeft een 64-bit computer nodig.' 'BugOS needs a 64-bit computer.' }))

    $gb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
    if ($gb -ge 6) { Voeg (T 'Geheugen' 'Memory') $true (T "$gb GB. Ruim genoeg." "$gb GB. Plenty.") }
    elseif ($gb -ge 4) { Voeg (T 'Geheugen' 'Memory') $true (T "$gb GB. Dat werkt; BugOS zet de lichte stand aan." "$gb GB. That works; BugOS will turn on light mode.") $true }
    else { Voeg (T 'Geheugen' 'Memory') $false (T "$gb GB. BugOS heeft minstens 4 GB nodig." "$gb GB. BugOS needs at least 4 GB.") }

    $uefi = $env:firmware_type
    if (-not $uefi) { try { $null = Confirm-SecureBootUEFI; $uefi = 'UEFI' } catch [System.PlatformNotSupportedException] { $uefi = 'Legacy' } catch { $uefi = 'UEFI' } }
    Voeg 'UEFI' ($uefi -eq 'UEFI') ($(if ($uefi -eq 'UEFI') { T 'Je computer start op de moderne manier (UEFI). Goed.' 'Your computer boots the modern way (UEFI). Good.' } else { T 'Je computer start op de oude manier (Legacy/BIOS). Zet UEFI aan in het opstartmenu van je computer.' 'Your computer uses the old boot mode (Legacy/BIOS). Turn on UEFI in your computer''s firmware menu.' }))

    $vrij = [math]::Round((Get-PSDrive C).Free / 1GB)
    if ($vrij -ge 80) { Voeg (T 'Ruimte op C:' 'Space on C:') $true (T "$vrij GB vrij. Genoeg om BugOS naast Windows te zetten." "$vrij GB free. Enough to put BugOS next to Windows.") }
    else { Voeg (T 'Ruimte op C:' 'Space on C:') $true (T "$vrij GB vrij. Te weinig om naast Windows te zetten (80 GB nodig), maar BugOS kan Windows wel vervangen." "$vrij GB free. Too little to install next to Windows (80 GB needed), but BugOS can replace Windows.") $true }

    try {
        $bl = (New-Object -ComObject Shell.Application).NameSpace('C:').Self.ExtendedProperty('System.Volume.BitLockerProtection')
        if ($bl -in 1, 3, 5) {
            Voeg 'BitLocker' $true (T 'C: is versleuteld met BitLocker. Schrijf je herstelsleutel op (account.microsoft.com/devices/recoverykey) voordat je verder gaat.' 'C: is encrypted with BitLocker. Write down your recovery key (account.microsoft.com/devices/recoverykey) before you continue.') $true
        }
    } catch { }

    $gpu = (Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ', '
    if (Test-NieuweNvidia $gpu) {
        Voeg (T 'Videokaart' 'Graphics') $true (T "Nvidia gevonden ($gpu). BugOS Switch downloadt straks de versie voor Nvidia." "Nvidia found ($gpu). BugOS Switch downloads the version for Nvidia for you.") $true
    } elseif ($gpu -match 'NVIDIA') {
        # Ouder dan GTX 16 / RTX: het Nvidia-stuurprogramma van BugOS kent die niet; de gewone versie werkt wel (U396).
        Voeg (T 'Videokaart' 'Graphics') $true (T "Een oudere Nvidia-kaart ($gpu). BugOS Switch downloadt straks de gewone versie: de Nvidia-versie werkt alleen met GTX 16 en RTX." "An older Nvidia card ($gpu). BugOS Switch downloads the normal version for you: the Nvidia version only works with GTX 16 and RTX.")
    } else {
        Voeg (T 'Videokaart' 'Graphics') $true (T "$gpu. BugOS Switch downloadt straks de gewone versie." "$gpu. BugOS Switch downloads the normal version for you.")
    }
    return $uitslag
}

# =========================================================== 2. MEENEMEN ==

function Get-BekendeMap([string] $naam) {
    switch ($naam) {
        'Downloads' {
            try { return (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path } catch { return (Join-Path $env:USERPROFILE 'Downloads') }
        }
        default { return [Environment]::GetFolderPath($naam) }
    }
}

$script:Mappen = @(
    @{ Sleutel = 'MyDocuments'; Naam = 'Documents' },
    @{ Sleutel = 'MyPictures'; Naam = 'Pictures' },
    @{ Sleutel = 'MyMusic'; Naam = 'Music' },
    @{ Sleutel = 'MyVideos'; Naam = 'Videos' },
    @{ Sleutel = 'Desktop'; Naam = 'Desktop' },
    @{ Sleutel = 'Downloads'; Naam = 'Downloads' }
)

function Get-MapNaam([string] $naam) {
    # De naam van een vaste map zoals Windows hem in je eigen taal laat zien (op de schijf heet hij Engels, zie FORMAT.md).
    switch ($naam) {
        'Documents' { T 'Documenten' 'Documents' }
        'Pictures' { T 'Afbeeldingen' 'Pictures' }
        'Music' { T 'Muziek' 'Music' }
        'Videos' { T "Video's" 'Videos' }
        'Desktop' { T 'Bureaublad' 'Desktop' }
        'Lettertypen' { T 'Lettertypen' 'Fonts' }
        default { $naam }
    }
}

# ------------------------------------------- meenemen: kiezen wat meegaat --
# Op de pagina 'Kies wat meegaat' zet je vinkjes uit (een map, een browserprofiel, je wifi-namen...) en schrijf je
# regels voor wat thuisblijft ('Niet mee'). Alles hieronder leest die keuze; het werk naast het venster krijgt hem mee
# via Start-Werk (NietMee en Uitsluiten in $Mee).

# Wat je NIET mee wilt (een vinkje uit): 'map:Music', 'extra:D:\Foto''s', 'bw:Chrome:Default', 'firefox', 'thunderbird',
# 'outlook', 'lettertypen', 'achtergrond', 'instellingen', 'wifi', 'printers', 'programmas'. Leeg = alles mee (zoals
# vroeger). Zo staat iets nieuws (een extra map, een tweede Chrome-profiel) vanzelf aan.
$script:NietMee = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
# Wat er nooit mee moet, als regels (wens van de eigenaar, 2026-11): een naam (node_modules), een naam met * en ? als
# joker (*node* = alles met 'node' in de naam), of een hele plek (C:\Users\jij\Documents\Oud). Ze gelden voor de mappen
# die meegaan (de vaste zes en je extra mappen), op elke diepte, voor mappen en bestanden: net als robocopy /XD en /XF.
$script:Uitsluiten = New-Object System.Collections.Generic.List[string]
$script:UitRegels = @()
# Wat robocopy in elke map overslaat (/XF in Invoke-Meenemen): hulpbestanden van Windows (U096).
$script:WindowsHulp = @('desktop.ini', 'Thumbs.db')

function Test-Mee([string] $sleutel) { -not $script:NietMee.Contains($sleutel) }

function Set-NietMee([object[]] $sleutels) {
    $invoer = @($sleutels)   # eerst een kopie: de invoer kan dezelfde lijst zijn
    $script:NietMee.Clear()
    foreach ($s in $invoer) { if ($s) { [void]$script:NietMee.Add([string]$s) } }
}

function ConvertTo-UitRegel([string] $tekst) {
    # Eén regel voor 'Niet mee' nakijken en klaarmaken. Geeft Tekst, Soort ('naam' of 'plek'), en Patroon (een naam) of
    # Pad (een plek). Klopt hij niet, dan een fout met de reden in gewone woorden (die zie je als melding).
    $t = "$tekst".Trim().Trim('"').Trim()
    if (-not $t) { throw (T 'Typ eerst een naam of kies een plek.' 'Type a name or choose a place first.') }
    if ($t -match '[<>"|\x00-\x1f]') { throw (T 'Daar staan tekens in die niet in een naam kunnen (< > " |).' 'That contains characters that cannot be in a name (< > " |).') }
    $t = $t -replace '/', '\'
    if ($t.Contains('\') -or $t.Contains(':')) {
        # Een hele plek: precies die map of dat bestand. Met de schijfletter (C:\...) of een netwerkplek (\\pc\map).
        if ($t -match '[*?]') { throw (T 'Een joker (* of ?) kan alleen in een naam, niet in een hele plek. Typ bijvoorbeeld *node*, of kies de plek met de knop.' 'A wildcard (* or ?) only works in a name, not in a whole place. Type for example *node*, or choose the place with the button.') }
        if ($t -notmatch '^[A-Za-z]:\\' -and $t -notmatch '^\\\\[^\\]+\\') { throw (T 'Typ de hele plek, met de schijfletter (zoals C:\Users\jij\Documents\Oud), of alleen een naam zonder \.' 'Type the whole place, with the drive letter (like C:\Users\you\Documents\Old), or just a name without \.') }
        try { $vol = [System.IO.Path]::GetFullPath($t).TrimEnd('\') } catch { throw (T 'Dat is geen plek op deze computer.' 'That is not a place on this computer.') }
        if ($vol -match '^[A-Za-z]:$') { throw (T 'Een hele schijf kan niet; kies een map erop.' 'A whole drive is not possible; choose a folder on it.') }
        return [pscustomobject]@{ Tekst = $vol; Soort = 'plek'; Pad = $vol; Patroon = $null }
    }
    if (($t -replace '[*?.\s]', '') -eq '') { throw (T 'Dan gaat er niets meer mee. Maak de regel preciezer, zoals *node* of *.iso.' 'Then nothing would go along. Make the rule more precise, like *node* or *.iso.') }
    # Een naam met * (alles) en ? (één teken), zoals robocopy: hoofdletters tellen niet, [ en ] zijn gewone tekens.
    $regex = '^' + (([regex]::Escape($t)) -replace '\\\*', '.*' -replace '\\\?', '.') + '$'
    $patroon = New-Object System.Text.RegularExpressions.Regex($regex, ([System.Text.RegularExpressions.RegexOptions]'IgnoreCase, CultureInvariant'))
    return [pscustomobject]@{ Tekst = $t; Soort = 'naam'; Pad = $null; Patroon = $patroon }
}

function Set-Uitsluiten([object[]] $regels) {
    # De regels van 'Niet mee' klaarzetten (een regel die niet klopt, valt weg; dubbele maar één keer).
    $invoer = @($regels)   # eerst een kopie: de invoer kan dezelfde lijst zijn
    $script:Uitsluiten.Clear()
    $lijst = New-Object System.Collections.Generic.List[object]
    foreach ($r in $invoer) {
        if (-not $r) { continue }
        try { $regel = ConvertTo-UitRegel ([string]$r) } catch { continue }
        if ($script:Uitsluiten -contains $regel.Tekst) { continue }
        [void]$script:Uitsluiten.Add($regel.Tekst)
        $lijst.Add($regel)
    }
    $script:UitRegels = $lijst.ToArray()
}

function Get-UitRegel([string] $vol, [string] $naam) {
    # Welke regel van 'Niet mee' past op dit bestand of deze map? '' = geen: het gaat mee.
    foreach ($r in $script:UitRegels) {
        if ($r.Soort -eq 'naam') { if ($r.Patroon.IsMatch($naam)) { return $r.Tekst } }
        elseif ([string]::Equals($vol.TrimEnd('\'), $r.Pad, [StringComparison]::OrdinalIgnoreCase)) { return $r.Tekst }
    }
    return ''
}

function Get-UitRegelVoorMap([string] $pad) {
    # Valt een hele map die mee zou gaan (Documenten, een extra map) zelf onder een regel? Dan gaat hij helemaal niet
    # mee. Ook als hij IN een plek ligt die je uitsloot (D:\Oud\Foto's bij de regel D:\Oud).
    if (-not $pad) { return '' }
    try { $vol = [System.IO.Path]::GetFullPath($pad).TrimEnd('\') } catch { return '' }
    $regel = Get-UitRegel $vol (Split-Path $vol -Leaf)
    if ($regel) { return $regel }
    foreach ($r in $script:UitRegels) {
        if ($r.Soort -eq 'plek' -and ($vol + '\').StartsWith($r.Pad + '\', [StringComparison]::OrdinalIgnoreCase)) { return $r.Tekst }
    }
    return ''
}

function Get-RobocopyUit {
    # De regels van 'Niet mee' voor robocopy, om direct achter '/XF desktop.ini Thumbs.db' te zetten: eerst nog meer
    # namen voor /XF (bestanden), dan /XD met dezelfde regels (mappen). Een naam (met * en ?) past robocopy op elke diepte
    # toe, een hele plek alleen op precies die plek: net als Get-Bestanden. Geen regels: niets (een kale /XD mag niet).
    $namen = @($script:UitRegels | ForEach-Object { $_.Tekst })
    if ($namen.Count -eq 0) { return ,@() }
    return ,(@($namen) + @('/XD') + @($namen))
}

function Test-Lus($map) {
    # Een koppeling naar een andere map (junction of symbolische koppeling, zoals 'Mijn muziek' in een oude Windows):
    # robocopy /XJ volgt die niet, wij dus ook niet (anders tel je dingen dubbel, of eindeloos). Een map van OneDrive is
    # ook een 'reparse point', maar geen koppeling: die gaat wel mee. PowerShell weet het soort (LinkType); weet het dat
    # niet, dan kijken we naar de kenmerken die OneDrive zet.
    if (($map.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) { return $false }
    try { return ("$($map.LinkType)" -in @('Junction', 'SymbolicLink')) } catch {
        return (([int64]$map.Attributes -band (0x1000 -bor 0x40000 -bor 0x80000 -bor 0x100000 -bor 0x400000)) -eq 0)
    }
}

function Get-Bestanden([string] $pad, [string[]] $ZonderMappen = @(), $Uit = $null, [switch] $ZonderRegels) {
    # Alle bestanden in een map en zijn submappen, zoals robocopy ze kopieert (Invoke-Meenemen): zonder koppelingen naar
    # andere mappen (/XJ), zonder desktop.ini en Thumbs.db, zonder mappen met een naam uit -ZonderMappen (op elke diepte,
    # zoals /XD), en zonder wat je bij 'Niet mee' uitsloot (behalve met -ZonderRegels). Een map die je uitsloot, wordt
    # niet eens doorzocht: een node_modules met 100.000 bestanden kost dan geen tijd. Met -Uit (een lijst) komt daar bij
    # wat NIET meegaat, voor het info-scherm: de regel, de plek en hoe groot (dan tellen we die mappen wel).
    $lijst = New-Object 'System.Collections.Generic.List[System.IO.FileInfo]'
    if (-not $pad) { return ,$lijst }
    try { $wortel = New-Object System.IO.DirectoryInfo($pad) } catch { return ,$lijst }
    if (-not $wortel.Exists) { return ,$lijst }
    $stapel = New-Object 'System.Collections.Generic.Stack[System.IO.DirectoryInfo]'
    $stapel.Push($wortel)
    while ($stapel.Count -gt 0) {
        $map = $stapel.Pop()
        $inhoud = @()
        # Geen toegang (een map van een ander account, of van Windows zelf): robocopy slaat die ook over.
        try { $inhoud = $map.GetFileSystemInfos() } catch { continue }
        foreach ($i in $inhoud) {
            $isMap = $i -is [System.IO.DirectoryInfo]
            if ($isMap) {
                if (Test-Lus $i) { continue }
                if ($ZonderMappen -contains $i.Name) { continue }
            } elseif ($script:WindowsHulp -contains $i.Name) { continue }
            if (-not $ZonderRegels) {
                $regel = Get-UitRegel $i.FullName $i.Name
                if ($regel) {
                    if ($null -ne $Uit) {
                        if ($isMap) {
                            $binnen = Get-Bestanden $i.FullName -ZonderRegels
                            $bytes = 0L; foreach ($f in $binnen) { $bytes += $f.Length }
                            $Uit.Add([pscustomobject]@{ Regel = $regel; Pad = $i.FullName; Map = $true; Bytes = $bytes; Bestanden = $binnen.Count })
                        } else {
                            $Uit.Add([pscustomobject]@{ Regel = $regel; Pad = $i.FullName; Map = $false; Bytes = [int64]$i.Length; Bestanden = 1 })
                        }
                    }
                    continue
                }
            }
            if ($isMap) { $stapel.Push($i) } else { $lijst.Add($i) }
        }
    }
    return ,$lijst
}

function Get-MapGrootte([string] $pad, [string[]] $ZonderMappen = @(), [switch] $ZonderRegels) {
    # Hoeveel bytes er van een map meegaan (alle submappen, zie Get-Bestanden). Mappen met een naam uit -ZonderMappen
    # tellen niet mee (bijvoorbeeld 'ImapMail' van Thunderbird: die gaat niet mee), en wat je bij 'Niet mee' uitsloot
    # ook niet (behalve met -ZonderRegels, voor profielen van Firefox en Thunderbird). Bestanden die alleen in OneDrive
    # staan, tellen niet mee als je die niet mee wilt ($script:CloudMee uit): die worden dan ook niet gekopieerd.
    $som = 0L
    foreach ($f in (Get-Bestanden $pad -ZonderMappen $ZonderMappen -ZonderRegels:$ZonderRegels)) {
        if (-not $script:CloudMee -and (Test-AlleenInCloud $f)) { continue }
        $som += $f.Length
    }
    return $som
}

function Get-MeeMappen {
    # De mappen die meegaan: de vaste zes en je extra mappen, alleen met een vinkje, en niet als de map zelf onder 'Niet
    # mee' valt. Naam: hoe hij op de schijf heet (de vaste zes; leeg voor een extra map, die krijgt Get-ExtraNaam).
    $uit = New-Object System.Collections.Generic.List[object]
    foreach ($m in $script:Mappen) {
        if (-not (Test-Mee "map:$($m.Naam)")) { continue }
        $pad = Get-BekendeMap $m.Sleutel
        if (-not $pad -or (Get-UitRegelVoorMap $pad)) { continue }
        $uit.Add([pscustomobject]@{ Naam = $m.Naam; Pad = $pad; Extra = $false })
    }
    foreach ($e in $script:ExtraMappen) {
        if (-not (Test-Mee "extra:$e") -or (Get-UitRegelVoorMap $e)) { continue }
        $uit.Add([pscustomobject]@{ Naam = ''; Pad = $e; Extra = $true })
    }
    return $uit.ToArray()
}

# Mappen in het Firefox-profiel die BugOS niet nodig heeft: de cache, sessies (inlog!), crashrapporten en telemetrie.
$script:FirefoxRommel = @('cache2', 'startupCache', 'shader-cache', 'sessionstore-backups', 'crashes', 'minidumps', 'saved-telemetry-pings', 'datareporting')

function Get-FirefoxGrootte([string] $pad) {
    # Hoe groot het Firefox-profiel op de schijf wordt, zoals Copy-FirefoxProfiel het kopieert: zonder de rommel
    # hierboven en zonder mappen groter dan $script:FirefoxGrens (die blijven thuis).
    $som = 0L
    foreach ($f in @(Get-ChildItem -LiteralPath $pad -File -Force -ErrorAction SilentlyContinue)) { $som += $f.Length }
    foreach ($map in @(Get-ChildItem -LiteralPath $pad -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($script:FirefoxRommel -contains $map.Name) { continue }
        $deel = Get-MapGrootte $map.FullName -ZonderRegels
        if ($deel -le $script:FirefoxGrens) { $som += $deel }
    }
    return $som
}

function Get-Overzicht([switch] $AlleenGekozen) {
    # Alles wat mee KAN, met hoe groot het is (zonder wat je bij 'Niet mee' uitsloot), voor de pagina 'Kies wat meegaat'.
    # Per ding: Sleutel (zie $script:NietMee), Groep (mappen, bladwijzers, meer, instellingen), Naam, Uitleg, Bytes, Aantal (voor
    # wat geen grootte heeft: 4 wifi-netwerken; -1 = geen aantal) en Regel (de regel van 'Niet mee' als de hele map
    # thuisblijft). -AlleenGekozen: alleen wat een vinkje heeft, en zonder de aantallen (sneller; voor Get-MeeneemGrootte).
    # Leest alleen; verandert niets.
    $uit = New-Object System.Collections.Generic.List[object]
    function Voeg([string] $sleutel, [string] $groep, [string] $naam, [string] $uitleg, [int64] $bytes, [int] $aantal = -1, [string] $regel = '') {
        $uit.Add([pscustomobject]@{ Sleutel = $sleutel; Groep = $groep; Naam = $naam; Uitleg = $uitleg; Bytes = $bytes; Aantal = $aantal; Regel = $regel })
    }
    function Mag([string] $sleutel) { (-not $AlleenGekozen) -or (Test-Mee $sleutel) }

    foreach ($m in $script:Mappen) {
        $sleutel = "map:$($m.Naam)"
        if (-not (Mag $sleutel)) { continue }
        $pad = Get-BekendeMap $m.Sleutel
        if (-not $pad) { continue }
        $regel = Get-UitRegelVoorMap $pad
        Voeg $sleutel 'mappen' (Get-MapNaam $m.Naam) $pad $(if ($regel) { 0L } else { Get-MapGrootte $pad }) -1 $regel
    }
    foreach ($e in $script:ExtraMappen) {
        $sleutel = "extra:$e"
        if (-not (Mag $sleutel)) { continue }
        $regel = Get-UitRegelVoorMap $e
        Voeg $sleutel 'mappen' (Split-Path $e -Leaf) $e $(if ($regel) { 0L } else { Get-MapGrootte $e }) -1 $regel
    }

    # Bladwijzers per browserprofiel (Chrome, Edge, Brave en Firefox), het Firefox-profiel zelf, en je e-mail.
    $chromium = @(); $firefox = @()
    try { $chromium = @(Get-ChromiumProfielen) } catch { Write-Verbose 'Chromium-profielen niet te lezen.' }
    try { $firefox = @(Get-FirefoxProfielen) } catch { Write-Verbose 'Firefox-profielen niet te lezen.' }
    foreach ($p in $chromium) {
        $sleutel = "bw:$($p.Browser):$($p.Profiel)"
        if (-not (Mag $sleutel)) { continue }
        $bytes = 0L; try { $bytes = (Get-Item -LiteralPath $p.Bestand -Force).Length } catch { $bytes = 0L }
        Voeg $sleutel 'bladwijzers' "$($p.Browser) · $($p.Naam)" (T "De bladwijzers van $($p.Browser), profiel $($p.Naam). In BugOS komen ze vanzelf in Firefox." "The bookmarks of $($p.Browser), profile $($p.Naam). In BugOS they go into Firefox by themselves.") $bytes
    }
    foreach ($p in @($firefox | Where-Object { $_.Backup })) {
        $sleutel = "bw:Firefox:$($p.Profiel)"
        if (-not (Mag $sleutel)) { continue }
        $bytes = 0L; try { $bytes = (Get-Item -LiteralPath $p.Backup -Force).Length } catch { $bytes = 0L }
        Voeg $sleutel 'bladwijzers' "Firefox · $($p.Naam)" (T "De bladwijzers van Firefox, profiel $($p.Naam)." "The bookmarks of Firefox, profile $($p.Naam).") $bytes
    }
    $standaard = @($firefox | Where-Object { $_.Standaard }) | Select-Object -First 1
    if ($standaard -and (Mag 'firefox')) {
        Voeg 'firefox' 'meer' (T 'Firefox: geschiedenis en uitbreidingen' 'Firefox: history and extensions') (T 'Je Firefox-profiel, zonder wachtwoorden, cookies en open tabbladen.' 'Your Firefox profile, without passwords, cookies and open tabs.') (Get-FirefoxGrootte $standaard.Pad)
    }
    $tb = Get-ThunderbirdProfiel
    if ($tb -and (Mag 'thunderbird')) {
        Voeg 'thunderbird' 'meer' 'Thunderbird' (T 'Accounts, mappen, adresboek en filters, zonder wachtwoorden.' 'Accounts, folders, address book and filters, without passwords.') (Get-MapGrootte $tb.Pad -ZonderMappen $script:ThunderbirdNietMee -ZonderRegels)
    }
    $pst = @(Get-OutlookBestanden)
    if ($pst.Count -gt 0 -and (Mag 'outlook')) {
        $bytes = 0L; foreach ($p in $pst) { $bytes += $p.Length }
        Voeg 'outlook' 'meer' (T 'Outlook-mailbestanden' 'Outlook mail files') (($pst | ForEach-Object { $_.Name }) -join ', ') $bytes $pst.Count
    }
    $letters = @(Get-Lettertypen)
    if ($letters.Count -gt 0 -and (Mag 'lettertypen')) {
        $bytes = 0L; foreach ($f in $letters) { $bytes += $f.Length }
        Voeg 'lettertypen' 'meer' (T 'Je eigen lettertypen' 'Your own fonts') (T 'Alleen die jij installeerde, niet die van Windows.' 'Only the ones you installed, not those of Windows.') $bytes $letters.Count
    }
    if (Test-Path -LiteralPath $script:AchtergrondBestand) {
        if (Mag 'achtergrond') { Voeg 'achtergrond' 'meer' (T 'Je achtergrond' 'Your wallpaper') (T 'Het plaatje op je bureaublad.' 'The picture on your desktop.') ((Get-Item -LiteralPath $script:AchtergrondBestand -Force).Length) }
    }

    # Instellingen, wifi-namen, printers en het lijstje programma's: klein, maar je kunt ze wel uitzetten.
    if (Mag 'instellingen') { Voeg 'instellingen' 'instellingen' (T 'Instellingen' 'Settings') (T 'Taal, toetsenbord, tijdzone, muis, licht of donker en de grootte van je scherm.' 'Language, keyboard, time zone, mouse, light or dark and the size of your screen.') 0L }
    if (Mag 'wifi') {
        $n = -1; if (-not $AlleenGekozen) { try { $n = @(Get-WifiNetwerken).Count } catch { $n = -1 } }
        Voeg 'wifi' 'instellingen' (T 'Namen van je wifi' 'Your Wi-Fi names') (T 'Alleen de namen, nooit de wachtwoorden: die vraagt BugOS één keer.' 'Only the names, never the passwords: BugOS asks for them once.') 0L $n
    }
    if (Mag 'printers') {
        $n = -1; if (-not $AlleenGekozen) { try { $n = @(Get-NetwerkPrinters).Count } catch { $n = -1 } }
        Voeg 'printers' 'instellingen' (T 'Netwerkprinters' 'Network printers') (T 'Printers met een kabel komen vanzelf.' 'Printers with a cable come by themselves.') 0L $n
    }
    if (Mag 'programmas') {
        $n = -1; if (-not $AlleenGekozen) { try { $n = @(Get-Programmas).Count } catch { $n = -1 } }
        Voeg 'programmas' 'instellingen' (T "Lijst van je programma's" 'List of your programs') (T 'BugOS stelt er passende apps bij voor; het installeert niets zelf.' 'BugOS suggests matching apps; it installs nothing by itself.') 0L $n
    }
    return $uit.ToArray()
}

function Get-MeeneemGrootte {
    # Alles wat naar de schijf gaat, opgeteld: alleen wat een vinkje heeft op 'Kies wat meegaat', zonder wat je bij
    # 'Niet mee' uitsloot. De mappen, bladwijzers en Firefox, je lettertypen, je Thunderbird (zonder ImapMail, die haalt
    # Thunderbird opnieuw op), Outlook-mailbestanden buiten Documenten en de achtergrond. Zo kunnen we VOORAF zeggen of
    # het past (E: 'vooraf zeggen hoeveel er meegaat').
    $totaal = 0L
    foreach ($d in @(Get-Overzicht -AlleenGekozen)) { $totaal += [int64]$d.Bytes }
    return $totaal
}

function Get-UsbAdvies([int64] $bytes, [double] $vast = 0) {
    # Hoe groot een USB-schijf minstens moet zijn, in de maten van de winkel (GB zoals op de doos: 1000 MB). Een schijf
    # van '32 GB' heeft na het formatteren zo'n 29 GB echt vrij, en elk klein bestand neemt op de schijf iets meer plek
    # dan het groot is. Daarom rekenen we 7 procent van de doos af en tellen we 10 procent en 256 MB marge op.
    # $vast: wat er ook nog op moet, zonder marge (BugOS zelf, als alles op de BugOS-stick komt).
    $nodig = [double]$bytes * 1.10 + 256MB + $vast
    foreach ($maat in @(8, 16, 32, 64, 128, 256, 512, 1000, 2000, 4000, 8000)) {
        if ($maat * 1e9 * 0.93 -ge $nodig) { return $maat }
    }
    return [int]([math]::Ceiling($nodig / (1e12 * 0.93)) * 1000)
}

function Get-Uitgesloten {
    # Wat er door 'Niet mee' thuisblijft, per regel: hoeveel mappen en bestanden, hoe groot, en de eerste 200 plekken.
    # Voor het info-scherm. Alleen in de mappen met een vinkje (een map zonder vinkje gaat toch al niet mee). Leest alleen.
    $perRegel = [ordered]@{}
    foreach ($r in $script:UitRegels) {
        $perRegel[$r.Tekst] = [pscustomobject]@{ Regel = $r.Tekst; Soort = $r.Soort; Mappen = 0; Bestanden = 0; Bytes = 0L
                                                 Plekken = (New-Object System.Collections.Generic.List[object]) }
    }
    $gevonden = New-Object System.Collections.Generic.List[object]
    $bronnen = @($script:Mappen | Where-Object { Test-Mee "map:$($_.Naam)" } | ForEach-Object { Get-BekendeMap $_.Sleutel }) +
               @($script:ExtraMappen | Where-Object { Test-Mee "extra:$_" })
    foreach ($pad in $bronnen) {
        if (-not $pad -or -not (Test-Path -LiteralPath $pad)) { continue }
        $regel = Get-UitRegelVoorMap $pad
        if ($regel) {
            # De hele map blijft thuis.
            $binnen = Get-Bestanden $pad -ZonderRegels
            $bytes = 0L; foreach ($f in $binnen) { $bytes += $f.Length }
            $gevonden.Add([pscustomobject]@{ Regel = $regel; Pad = $pad; Map = $true; Bytes = $bytes; Bestanden = $binnen.Count })
            continue
        }
        [void](Get-Bestanden $pad -Uit $gevonden)
    }
    foreach ($g in $gevonden) {
        if (-not $perRegel.Contains($g.Regel)) { continue }
        $p = $perRegel[$g.Regel]
        if ($g.Map) { $p.Mappen++ } else { $p.Bestanden++ }
        $p.Bytes += $g.Bytes
        if ($p.Plekken.Count -lt 200) { $p.Plekken.Add($g) }
    }
    # Voor het info-scherm: elke plek ook kort, vanaf de map die meegaat (Projecten\website\node_modules).
    foreach ($g in $gevonden) {
        $kort = $g.Pad
        foreach ($bron in $bronnen) {
            if (-not $bron) { continue }
            $b = [System.IO.Path]::GetFullPath($bron).TrimEnd('\')
            if ($g.Pad.StartsWith($b + '\', [StringComparison]::OrdinalIgnoreCase)) { $kort = (Split-Path $b -Leaf) + $g.Pad.Substring($b.Length); break }
        }
        $g | Add-Member -NotePropertyName Kort -NotePropertyValue $kort -Force
    }
    return @($perRegel.Values)
}

function Get-OudeResten([string] $doel) {
    # Wat er van een eerdere keer in BugOS-Switch op de schijf staat en nu NIET meer mee moet: een vaste map zonder vinkje
    # (of die onder 'Niet mee' valt), de achtergrond zonder vinkje, en in de mappen die wel meegaan alles wat onder een
    # regel van 'Niet mee' valt (een oude node_modules). Anders zet BugOS dat straks toch terug. Alleen binnen $doel (de
    # map BugOS-Switch op de USB-schijf). Geeft de plekken op de schijf.
    $uit = New-Object System.Collections.Generic.List[string]
    if (-not $doel -or $doel -notmatch '\\BugOS-Switch\\?$' -or -not (Test-Path -LiteralPath $doel)) { return $uit.ToArray() }
    $mee = @(Get-MeeMappen)
    foreach ($m in $script:Mappen) {
        $daar = Join-Path $doel $m.Naam
        if (-not (Test-Path -LiteralPath $daar)) { continue }
        $bronPad = Get-BekendeMap $m.Sleutel
        # Alleen weg als JIJ hem uitzette (of hem uitsloot), niet als Windows de map nu even niet kan vinden.
        if (-not (Test-Mee "map:$($m.Naam)") -or ($bronPad -and (Get-UitRegelVoorMap $bronPad))) { $uit.Add($daar); continue }
        if ($bronPad) { foreach ($r in @(Get-RestenIn $daar $bronPad)) { $uit.Add($r) } }
    }
    $gebruikt = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($e in $script:ExtraMappen) {
        $naam = Get-ExtraNaam $e $gebruikt
        if (-not @($mee | Where-Object { $_.Extra -and $_.Pad -eq $e })) { continue }
        $daar = Join-Path (Join-Path $doel 'Extra') $naam
        if (Test-Path -LiteralPath $daar) { foreach ($r in @(Get-RestenIn $daar $e)) { $uit.Add($r) } }
    }
    $foto = Join-Path $doel 'achtergrond.jpg'
    if (-not (Test-Mee 'achtergrond') -and (Test-Path -LiteralPath $foto)) { $uit.Add($foto) }
    return $uit.ToArray()
}

function Get-RestenIn([string] $kopie, [string] $bron) {
    # In een kopie op de schijf: wat onder een regel van 'Niet mee' valt. Een hele plek: dezelfde plek in de kopie; een
    # naam: overal in de kopie (een map die past, doorzoeken we niet verder: die gaat in zijn geheel weg).
    $uit = New-Object System.Collections.Generic.List[string]
    if ($bron) {
        $b = [System.IO.Path]::GetFullPath($bron).TrimEnd('\') + '\'
        foreach ($r in @($script:UitRegels | Where-Object { $_.Soort -eq 'plek' })) {
            # (De hele map zelf valt erbuiten: die regelt Get-OudeResten.)
            if ($r.Pad.Length -lt $b.Length -or -not ($r.Pad + '\').StartsWith($b, [StringComparison]::OrdinalIgnoreCase)) { continue }
            $daar = Join-Path $kopie $r.Pad.Substring($b.Length)
            if (Test-Path -LiteralPath $daar) { $uit.Add($daar) }
        }
    }
    if (@($script:UitRegels | Where-Object { $_.Soort -eq 'naam' }).Count -eq 0) { return $uit.ToArray() }
    $stapel = New-Object 'System.Collections.Generic.Stack[System.IO.DirectoryInfo]'
    $stapel.Push((New-Object System.IO.DirectoryInfo($kopie)))
    while ($stapel.Count -gt 0) {
        $inhoud = @()
        try { $inhoud = $stapel.Pop().GetFileSystemInfos() } catch { continue }
        foreach ($i in $inhoud) {
            $past = $false
            foreach ($r in $script:UitRegels) { if ($r.Soort -eq 'naam' -and $r.Patroon.IsMatch($i.Name)) { $past = $true; break } }
            if ($past) { if (-not $uit.Contains($i.FullName)) { $uit.Add($i.FullName) } }
            elseif ($i -is [System.IO.DirectoryInfo] -and -not (Test-Lus $i)) { $stapel.Push($i) }
        }
    }
    return $uit.ToArray()
}

function Remove-OudeResten([string] $doel) {
    # Weg met wat Get-OudeResten vond: alleen in de map BugOS-Switch op de USB-schijf, nooit op deze computer.
    # Beide kanten via GetFullPath: Windows schrijft daar een korte naam (RUNNER~1) voluit, anders klopt StartsWith niet.
    $weg = 0
    $basis = [System.IO.Path]::GetFullPath($doel).TrimEnd('\') + '\'
    foreach ($p in @(Get-OudeResten $doel)) {
        if (-not ([System.IO.Path]::GetFullPath($p)).StartsWith($basis, [StringComparison]::OrdinalIgnoreCase)) { continue }
        try { Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction Stop; $weg++ } catch { Write-Verbose "Niet weg: $p" }
    }
    return $weg
}

# ------------------------------------------- meenemen: bestanden slimmer (E) --

function Test-AlleenInCloud($bestand) {
    # Staat dit bestand alleen in OneDrive (in de cloud, niet echt op deze computer)? Windows geeft zo'n bestand
    # (een 'placeholder' van Files On-Demand) het kenmerk RECALL_ON_DATA_ACCESS (0x400000) of RECALL_ON_OPEN
    # (0x40000), en voor oude programma's ook OFFLINE (0x1000). Zie de Microsoft-documentatie over
    # 'File attribute constants' (learn.microsoft.com/windows/win32/fileio/file-attribute-constants).
    # Let op: op de testcomputer van BugOS stond geen OneDrive; dit is getest met nep-kenmerken, niet met echte.
    $a = [int64]$bestand.Attributes
    return (($a -band 0x400000) -ne 0) -or (($a -band 0x40000) -ne 0) -or (($a -band 0x1000) -ne 0)
}

function Get-CloudBestanden {
    # Hoeveel bestanden in de mappen die meegaan alleen in OneDrive staan, hoe groot samen, en een paar namen als
    # voorbeeld. Die moeten eerst gedownload worden (dat doet Windows vanzelf als we ze kopiëren, maar dat kan lang
    # duren en vraagt internet), of ze blijven in OneDrive: dan kun je ze in BugOS via onedrive.live.com openen.
    # Alleen in de mappen die meegaan, en zonder wat je bij 'Niet mee' uitsloot (dat hoeft dus ook niet gedownload).
    $aantal = 0; $bytes = 0L
    $voorbeelden = New-Object System.Collections.Generic.List[string]
    foreach ($m in @(Get-MeeMappen)) {
        foreach ($f in (Get-Bestanden $m.Pad)) {
            if (-not (Test-AlleenInCloud $f)) { continue }
            $aantal++; $bytes += $f.Length
            if ($voorbeelden.Count -lt 8) { $voorbeelden.Add($f.Name) }
        }
    }
    return [pscustomobject]@{ Aantal = $aantal; Bytes = $bytes; Voorbeelden = $voorbeelden.ToArray() }
}

function Get-Lettertypen {
    # De lettertypen die JIJ installeerde (per gebruiker), alleen echte lettertypebestanden.
    if (-not (Test-Path -LiteralPath $script:LettertypeMap)) { return @() }
    return @(Get-ChildItem -LiteralPath $script:LettertypeMap -File -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in @('.ttf', '.otf', '.ttc', '.otc') })
}

# Uit het Thunderbird-profiel gaat niet mee: ImapMail (een kopie van de mail op de server, die haalt Thunderbird
# opnieuw op; kan vele GB zijn) en wat Thunderbird zelf opnieuw maakt. Wachtwoorden en cookies staan in de /XF-lijst
# van Copy-ThunderbirdProfiel (net als bij Firefox: de regel van de eigenaar).
$script:ThunderbirdNietMee = @('ImapMail', 'cache2', 'startupCache', 'shader-cache', 'crashes', 'minidumps', 'saved-telemetry-pings', 'datareporting', 'sessionstore-backups')

function Get-ThunderbirdProfiel {
    # Het standaardprofiel van Thunderbird, of $null als Thunderbird er niet is.
    try { return @(Get-FirefoxProfielen -Map $script:ThunderbirdMap | Where-Object { $_.Standaard }) | Select-Object -First 1 }
    catch { return $null }
}

function Copy-ThunderbirdProfiel([string] $bron, [string] $doel) {
    # Je Thunderbird: accounts, mappen op deze computer ('Lokale mappen', POP-mail), adresboek, filters en
    # instellingen. NOOIT de wachtwoorden (logins.json, key4.db): in BugOS vraagt Thunderbird ze één keer.
    $xf = @('logins.json', 'logins-backup.json', 'logins.db', 'logins.db-wal', 'logins.db-shm', 'key4.db', 'key3.db', 'signons.sqlite', 'cookies.sqlite*', 'sessionstore*', 'parent.lock', '.parentlock', 'lock')
    $argumenten = @($bron, $doel, '/E', '/R:1', '/W:1', '/XJ', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XF') + $xf + @('/XD') + $script:ThunderbirdNietMee
    $null = & robocopy @argumenten
    if ($LASTEXITCODE -ge 16) { throw (T 'Thunderbird kopiëren lukte niet.' 'Copying Thunderbird failed.') }
    # 8-15: some files did not come along (usually: Thunderbird is open). What did come along stays; you hear it.
    if ($LASTEXITCODE -ge 8) {
        $script:Deels += 'Thunderbird'
        Add-CopyLog (T "Thunderbird - een paar bestanden konden niet mee (robocopy $LASTEXITCODE). Sluit Thunderbird en kopieer opnieuw." "Thunderbird - a few files could not be copied (robocopy $LASTEXITCODE). Close Thunderbird and copy again.")
    }
}

function Get-OutlookBestanden {
    # Outlook-mailbestanden (.pst) die NIET al in Documenten staan (die gaan daar al mee). .ost-bestanden laten we
    # liggen: dat is alleen een kopie van wat op de server staat.
    if (-not (Test-Path -LiteralPath $script:OutlookMap)) { return @() }
    return @(Get-ChildItem -LiteralPath $script:OutlookMap -Filter '*.pst' -File -Force -ErrorAction SilentlyContinue)
}

function Test-ExtraMap([string] $pad, [string] $doelSchijf = '') {
    # Mag deze map mee als extra map? Geeft '' (ja) of de reden (nee), in gewone woorden.
    # Niet: iets dat niet bestaat, een hele schijf (C:\ of D:\: kies een map ERIN, anders sleep je ook Windows
    # of programma's mee), de mappen van Windows zelf, een map die al meegaat (of erin zit), de USB-schijf zelf.
    if (-not $pad -or -not (Test-Path -LiteralPath $pad -PathType Container)) { return (T 'Die map bestaat niet.' 'That folder does not exist.') }
    $vol = [System.IO.Path]::GetFullPath($pad).TrimEnd('\')
    if ($vol -match '^[A-Za-z]:$') { return (T 'Kies een map op die schijf, niet de hele schijf.' 'Choose a folder on that drive, not the whole drive.') }
    if ($doelSchijf -and $vol.StartsWith($doelSchijf.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
        return (T 'Die map staat op de USB-schijf zelf.' 'That folder is on the USB drive itself.')
    }
    foreach ($systeem in @($env:windir, $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, $env:APPDATA, $env:LOCALAPPDATA)) {
        if ($systeem -and ($vol + '\').StartsWith($systeem.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            return (T 'Dat is een map van Windows of van je programma''s. Die werkt niet op BugOS.' 'That is a folder of Windows or your programs. It does not work on BugOS.')
        }
    }
    foreach ($al in @($script:Mappen | ForEach-Object { Get-BekendeMap $_.Sleutel }) + @($script:ExtraMappen)) {
        if (-not $al) { continue }
        $alVol = [System.IO.Path]::GetFullPath($al).TrimEnd('\')
        if (($vol + '\').StartsWith($alVol + '\', [StringComparison]::OrdinalIgnoreCase)) { return (T 'Die map gaat al mee.' 'That folder already goes along.') }
        if (($alVol + '\').StartsWith($vol + '\', [StringComparison]::OrdinalIgnoreCase)) {
            return (T 'In die map zit een map die al meegaat. Kies een map die er niet omheen zit.' 'That folder contains a folder that already goes along. Choose one that does not.')
        }
    }
    return ''
}

function Get-ExtraNaam([string] $pad, [System.Collections.Generic.HashSet[string]] $gebruikt) {
    # De naam van een extra map op de schijf (Extra\<naam>): de mapnaam, en bij twee dezelfde (D:\Foto's en
    # E:\Foto's) 'Foto's (2)'. Tekens die op een FAT32-stick of in BugOS lastig zijn, worden een _.
    $naam = (Split-Path $pad -Leaf) -replace '[<>:"/\\|?*\x00-\x1f]', '_'
    if (-not $naam) { $naam = 'Map' }
    $kandidaat = $naam; $n = 2
    while ($gebruikt.Contains($kandidaat)) { $kandidaat = "$naam ($n)"; $n++ }
    [void]$gebruikt.Add($kandidaat)
    return $kandidaat
}

function Get-TeGrootVoorFat32 {
    # FAT32 (veel USB-sticks) kan geen bestanden van 4 GB of groter bewaren. Welke van de bestanden die meegaan zijn
    # dat? Dan kunnen we het VOORAF zeggen in plaats van halverwege.
    # Alleen wat echt meegaat: mappen met een vinkje, zonder wat je bij 'Niet mee' uitsloot.
    $grens = 4GB - 1
    $uit = New-Object System.Collections.Generic.List[object]
    foreach ($m in @(Get-MeeMappen)) {
        foreach ($f in (Get-Bestanden $m.Pad)) {
            if ($f.Length -gt $grens -and -not ((-not $script:CloudMee) -and (Test-AlleenInCloud $f))) { $uit.Add($f) }
        }
    }
    if (Test-Mee 'outlook') { foreach ($p in @(Get-OutlookBestanden)) { if ($p.Length -gt $grens) { $uit.Add($p) } } }
    return $uit.ToArray()
}

# ------------------------------------------------- meenemen: formaat 2 --
# Wat er naast de bestanden mee gaat (zie windows-switch/FORMAT.md, het contract met BugOS). Elke Get-* hieronder
# leest alleen (niets wordt veranderd) en is los te proberen. Regel van de eigenaar: NOOIT een wachtwoord op de schijf
# (geen wifi-sleutels, geen browser-wachtwoorden of cookies). Programma's worden alleen opgesomd: BugOS stelt voor,
# installeert nooit zelf.

# Waar de browsers hun gegevens bewaren. Script-variabelen, zodat een test ze naar een nep-map kan laten wijzen.
$script:ChromiumMappen = [ordered]@{
    'Chrome' = "$env:LOCALAPPDATA\Google\Chrome\User Data"
    'Edge'   = "$env:LOCALAPPDATA\Microsoft\Edge\User Data"
    'Brave'  = "$env:LOCALAPPDATA\BraveSoftware\Brave-Browser\User Data"
}
$script:FirefoxMap = "$env:APPDATA\Mozilla\Firefox"
# Mappen in het Firefox-profiel die groter zijn dan dit, blijven thuis (meestal 'storage' van websites): die maken
# de schijf vol en BugOS heeft ze niet nodig. We zeggen wel welke het waren.
$script:FirefoxGrens = 300MB
$script:FirefoxOverslagen = @()
# Thunderbird bewaart zijn profielen op dezelfde manier als Firefox (profiles.ini met [Profile..] en [Install..]),
# alleen in een andere map. Daarom leest Get-FirefoxProfielen ook die van Thunderbird (parameter -Map).
$script:ThunderbirdMap = "$env:APPDATA\Thunderbird"
# Lettertypen die je zelf installeerde, staan sinds Windows 10 (1809) per gebruiker hier. Die van Windows zelf
# (C:\Windows\Fonts) nemen we NIET mee: die zijn van Microsoft en mogen niet zomaar naar een andere computer.
$script:LettertypeMap = "$env:LOCALAPPDATA\Microsoft\Windows\Fonts"
# Outlook bewaart losse mailbestanden (.pst) in Documenten\Outlook-bestanden (gaat al mee met Documenten) of hier.
$script:OutlookMap = "$env:LOCALAPPDATA\Microsoft\Outlook"
# Extra mappen die je zelf kiest (bijvoorbeeld op D:), bovenop de vaste zes. Volle paden.
$script:ExtraMappen = New-Object System.Collections.Generic.List[string]
# Je bureaubladachtergrond, zoals Windows hem zelf bewaart.
$script:AchtergrondBestand = "$env:APPDATA\Microsoft\Windows\Themes\TranscodedWallpaper"
# Bestanden die alleen in OneDrive (de cloud) staan, en of je die mee wilt (eerst downloaden) of niet.
$script:Cloud = $null
$script:CloudMee = $true

function Get-Waarde($obj, [string] $naam) {
    # Een eigenschap lezen die er misschien niet is. Met Set-StrictMode geeft $obj.Naam anders een fout als de
    # eigenschap ontbreekt (bijv. een registersleutel zonder DisplayName).
    if ($null -eq $obj) { return $null }
    $eig = $obj.PSObject.Properties[$naam]
    if ($eig) { return $eig.Value }
    return $null
}

function Get-SchermSchaal {
    # De schaal van het hoofdscherm in procent (100, 125, 150...). Alleen juist als het programma 'DPI-bewust' is:
    # anders zegt Windows altijd 96 dpi. Dat zetten we hier (nog een keer) aan; twee keer kan geen kwaad.
    # Het is de schaal van het scherm waarop Windows bij het aanmelden begon (zo werkt 'system DPI').
    try { if ('BugOS.Dpi' -as [type]) { [void][BugOS.Dpi]::SetProcessDPIAware() } } catch { Write-Verbose 'Niet DPI-bewust.' }
    $g = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero)
    try { return [int][math]::Round($g.DpiX * 100.0 / 96.0) } finally { $g.Dispose() }
}

function Get-Toetsenborden([object[]] $talen) {
    # De toetsenbordindelingen (KLID, 8 hexadecimale tekens) in de volgorde van Windows.
    # Eerst uit de taallijst: elke 'InputMethodTip' is 'taal:KLID', bijv. '0409:00020409' (VS-internationaal).
    # Een IME (Japans, Chinees) is '{guid}{guid}': die heeft geen KLID en slaan we over.
    $klids = New-Object System.Collections.Generic.List[string]
    foreach ($taal in @($talen)) {
        foreach ($tip in @(Get-Waarde $taal 'InputMethodTips')) {
            if ("$tip" -match '^[0-9A-Fa-f]{4}:([0-9A-Fa-f]{8})$') {
                $k = $Matches[1].ToUpperInvariant()
                if (-not $klids.Contains($k)) { $klids.Add($k) }
            }
        }
    }
    if ($klids.Count -eq 0) {
        # Reserve: HKCU\Keyboard Layout\Preload (1, 2, 3...). Een waarde als 'd0010409' is een verwijzing die in
        # 'Substitutes' naar de echte KLID wijst.
        $voor = Get-ItemProperty 'HKCU:\Keyboard Layout\Preload' -ErrorAction SilentlyContinue
        $vervang = Get-ItemProperty 'HKCU:\Keyboard Layout\Substitutes' -ErrorAction SilentlyContinue
        if ($voor) {
            $namen = @($voor.PSObject.Properties | Where-Object { $_.Name -match '^\d+$' } | Sort-Object { [int]$_.Name })
            foreach ($n in $namen) {
                $k = "$($n.Value)"
                $echt = Get-Waarde $vervang $k
                if ($echt) { $k = "$echt" }
                if ($k -match '^[0-9A-Fa-f]{8}$') {
                    $k = $k.ToUpperInvariant()
                    if (-not $klids.Contains($k)) { $klids.Add($k) }
                }
            }
        }
    }
    return $klids.ToArray()
}

function Get-Instellingen {
    # Taal, notatie, tijdzone, toetsenbord, donker/licht, muis en schaal. Wat niet te lezen is, laten we weg:
    # BugOS slaat een ontbrekend onderdeel dan over (FORMAT.md).
    $uit = [ordered]@{}
    $talen = @()
    # Get-WinUserLanguageList geeft de hele lijst als één object (een List<>) terug; ForEach-Object pakt hem uit tot
    # losse talen, anders zou $talen[0] de lijst zelf zijn en geen taal.
    try { $talen = @(Get-WinUserLanguageList -ErrorAction Stop | ForEach-Object { $_ }) } catch { Write-Verbose 'Geen taallijst.' }
    # De weergavetaal: de eerste taal in de lijst van Windows (Instellingen > Tijd en taal).
    if ($talen.Count -gt 0 -and (Get-Waarde $talen[0] 'LanguageTag')) { $uit.taal = "$($talen[0].LanguageTag)" }
    else { try { $uit.taal = (Get-UICulture).Name } catch { Write-Verbose 'Geen weergavetaal.' } }
    # De notatie (datum, getallen, valuta) staat los van de taal: iemand kan Engels lezen met een Nederlandse notatie.
    try { $uit.notatie = (Get-Culture).Name } catch { Write-Verbose 'Geen notatie.' }
    # De Windows-naam van de tijdzone (bijv. 'W. Europe Standard Time'); BugOS zet die om naar Europe/Amsterdam enz.
    try { $uit.tijdzone = [System.TimeZoneInfo]::Local.Id } catch { Write-Verbose 'Geen tijdzone.' }
    try {
        $klids = @(Get-Toetsenborden $talen)
        if ($klids.Count -gt 0) { $uit.toetsenborden = @($klids) }
    } catch { Write-Verbose 'Geen toetsenborden.' }
    # Donker of licht: AppsUseLightTheme = 0 betekent donker. Ontbreekt de waarde, dan zeggen we niets (geen gok).
    $thema = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -ErrorAction SilentlyContinue
    $licht = Get-Waarde $thema 'AppsUseLightTheme'
    if ($null -ne $licht) { $uit.donker = ([int]$licht -eq 0) }
    # De muis. Het register bewaart deze waarden als tekst ("1", "10", "3").
    $muis = [ordered]@{}
    $m = Get-ItemProperty 'HKCU:\Control Panel\Mouse' -ErrorAction SilentlyContinue
    $wissel = Get-Waarde $m 'SwapMouseButtons'
    if ($null -ne $wissel) { $muis.linkshandig = ("$wissel" -eq '1') }
    $snel = 0
    if ([int]::TryParse("$(Get-Waarde $m 'MouseSensitivity')", [ref]$snel) -and $snel -ge 1 -and $snel -le 20) { $muis.snelheid = $snel }
    $bureau = Get-ItemProperty 'HKCU:\Control Panel\Desktop' -ErrorAction SilentlyContinue
    $regels = 0
    # -1 betekent in Windows 'een heel scherm per keer': dat kent BugOS niet als getal, dus dan laten we het weg.
    if ([int]::TryParse("$(Get-Waarde $bureau 'WheelScrollLines')", [ref]$regels) -and $regels -ge 1) { $muis.scrollregels = $regels }
    if ($muis.Count -gt 0) { $uit.muis = $muis }
    try { $uit.schaal = Get-SchermSchaal } catch { Write-Verbose 'Geen schaal.' }
    return $uit
}

function Get-XmlTekst([xml] $doc, [string] $naam) {
    # De tekst van het eerste element met deze naam, waar ook in het bestand. Met local-name(), zodat de
    # namespaces van Microsoft (v1, v3, v4) niet in de weg zitten.
    $knoop = $doc.SelectSingleNode("//*[local-name()='$naam']")
    if ($knoop) { return $knoop.InnerText }
    return $null
}

function Get-WifiBeveiliging([string] $auth, [string] $oneX) {
    # De 'authentication' uit het profiel in woorden die mensen (en BugOS) kennen. 'Enterprise' = school- of
    # werknetwerk met een eigen inlog (802.1X): BugOS zegt dan "log één keer in".
    $soort = switch ($auth) {
        'open'       { 'Open' }
        'shared'     { 'WEP' }
        'WPA'        { 'WPA-Enterprise' }
        'WPAPSK'     { 'WPA-Personal' }
        'WPA2'       { 'WPA2-Enterprise' }
        'WPA2PSK'    { 'WPA2-Personal' }
        'WPA3'       { 'WPA3-Enterprise' }
        'WPA3ENT'    { 'WPA3-Enterprise' }
        'WPA3ENT192' { 'WPA3-Enterprise' }
        'WPA3SAE'    { 'WPA3-Personal' }
        'OWE'        { 'OWE' }
        default      { if ($auth) { $auth } else { 'Onbekend' } }
    }
    # Een 'open' netwerk met 802.1X (oude WEP-schoolnetwerken) is toch een inlog-netwerk.
    if ($oneX -eq 'true' -and $soort -notlike '*Enterprise') { $soort = "$soort-Enterprise" }
    return $soort
}

function Get-WifiNetwerken {
    # De opgeslagen wifi-netwerken: naam, beveiliging en of het netwerk verborgen is. NOOIT de sleutel.
    # Hoe: 'netsh wlan export profile' ZONDER key=clear. Dat geeft XML-bestanden waarin de sleutel versleuteld staat
    # (alleen deze Windows kan hem lezen). We lezen er alleen naam en soort uit, in een eigen tijdelijke map op deze
    # pc (nooit op de USB-schijf), en gooien die map daarna meteen weg.
    # Waarom XML en niet de tekst van 'netsh wlan show profile': die tekst is vertaald (Nederlands, Engels, Duits...)
    # en dus lastig te lezen; de XML is overal hetzelfde.
    $netwerken = New-Object System.Collections.Generic.List[object]
    $gezien = @{}
    $tijdelijk = Join-Path ([System.IO.Path]::GetTempPath()) ('bugos-wifi-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $tijdelijk | Out-Null
    try {
        # 1. Alles in één keer.
        $null = & netsh.exe wlan export profile "folder=$tijdelijk"
        # 2. Daarnaast elk profiel apart, in een eigen submap. Sommige Windows-versies geven elk bestand dezelfde naam
        #    (bijv. 'WiFi-.xml'), zodat stap 1 bij meer netwerken er maar één overhoudt. De namen komen uit
        #    'netsh wlan show profiles': in elke taal zijn dat regels '    <iets>  : <naam>'. Een naam met
        #    vreemde tekens kan hier verminkt zijn; die zit dan nog wel in stap 1.
        $lijst = @(& netsh.exe wlan show profiles)
        $nr = 0
        foreach ($regel in $lijst) {
            if ("$regel" -match '^\s+\S.*?\s:\s(.+?)\s*$') {
                $nr++
                $sub = Join-Path $tijdelijk "$nr"
                New-Item -ItemType Directory -Force -Path $sub | Out-Null
                $null = & netsh.exe wlan export profile "name=$($Matches[1])" "folder=$sub"
            }
        }
        foreach ($bestand in @(Get-ChildItem -LiteralPath $tijdelijk -Recurse -File -Filter '*.xml' -ErrorAction SilentlyContinue)) {
            try {
                [xml] $doc = Get-Content -LiteralPath $bestand.FullName -Raw -Encoding UTF8
                $profiel = Get-XmlTekst $doc 'name'
                # De naam van het netwerk zelf (SSID). Die kan anders zijn dan de profielnaam, en BugOS heeft de
                # SSID nodig om het netwerk te vinden. Ontbreekt hij, dan uit de hex-vorm, en anders de profielnaam.
                $ssidKnoop = $doc.SelectSingleNode("//*[local-name()='SSIDConfig']/*[local-name()='SSID']")
                $ssid = $null
                if ($ssidKnoop) {
                    $n = $ssidKnoop.SelectSingleNode("*[local-name()='name']")
                    if ($n -and $n.InnerText) { $ssid = $n.InnerText }
                    else {
                        $h = $ssidKnoop.SelectSingleNode("*[local-name()='hex']")
                        if ($h -and $h.InnerText -match '^([0-9A-Fa-f]{2})+$') {
                            $bytes = [byte[]]@(for ($i = 0; $i -lt $h.InnerText.Length; $i += 2) { [Convert]::ToByte($h.InnerText.Substring($i, 2), 16) })
                            $ssid = [System.Text.Encoding]::UTF8.GetString($bytes)
                        }
                    }
                }
                if (-not $ssid) { $ssid = $profiel }
                if (-not $ssid -or $gezien.ContainsKey($ssid)) { continue }
                $gezien[$ssid] = $true
                $netwerken.Add([ordered]@{
                    naam        = $ssid
                    beveiliging = Get-WifiBeveiliging (Get-XmlTekst $doc 'authentication') (Get-XmlTekst $doc 'useOneX')
                    verborgen   = ((Get-XmlTekst $doc 'nonBroadcast') -eq 'true')
                })
            } catch { Write-Verbose "Wifi-profiel niet te lezen: $($bestand.Name)" }
        }
    } finally {
        # Weg met de tijdelijke XML-bestanden (daar staat de versleutelde sleutel in), wat er ook gebeurde.
        Remove-Item -LiteralPath $tijdelijk -Recurse -Force -ErrorAction SilentlyContinue
    }
    return $netwerken.ToArray()
}

function Get-NetwerkPrinters {
    # Alleen printers op het netwerk (met een IP-adres of hostnaam). Een USB-printer vindt BugOS zelf als je hem
    # insteekt; 'Microsoft Print to PDF' en dergelijke hebben geen adres en vallen zo vanzelf af.
    $uit = New-Object System.Collections.Generic.List[object]
    # De standaardprinter: Get-Printer weet dat niet, WMI wel.
    $standaard = @{}
    try { foreach ($w in @(Get-CimInstance Win32_Printer -ErrorAction Stop)) { $standaard["$($w.Name)"] = [bool]$w.Default } } catch { Write-Verbose 'Geen standaardprinter bekend.' }
    foreach ($p in @(Get-Printer -ErrorAction Stop)) {
        $adres = $null
        if ("$($p.Type)" -eq 'Connection') {
            # Gedeeld via een andere pc of printserver (\\server\printer): het adres is die server.
            $adres = "$(Get-Waarde $p 'ComputerName')".Trim('\')
        } else {
            $poort = Get-PrinterPort -Name $p.PortName -ErrorAction SilentlyContinue
            $host_ = "$(Get-Waarde $poort 'PrinterHostAddress')"
            if ($host_) { $adres = $host_ }
            elseif ("$($p.PortName)" -match '^(https?|ipp)://') {
                # Een internetpoort (IPP): het adres zit in de URL.
                try { $adres = ([uri]"$($p.PortName)").Host } catch { Write-Verbose 'Geen URL.' }
            } elseif ("$($p.PortName)" -match '(?<![\d.])((\d{1,3}\.){3}\d{1,3})(?![\d.])') {
                # Een TCP/IP-poort waarvan Windows alleen de naam weet, zoals 'IP_192.168.1.40'. Geen \b: '_' telt
                # als letter, dus tussen 'IP_' en het adres zit voor de regex geen woordgrens.
                $adres = $Matches[1]
            }
        }
        if (-not $adres) { continue }
        $uit.Add([ordered]@{ naam = "$($p.Name)"; adres = $adres; standaard = [bool]$standaard["$($p.Name)"] })
    }
    return $uit.ToArray()
}

function Get-Programmas {
    # De geïnstalleerde programma's uit de Uninstall-sleutels (64-bit, 32-bit en alleen-voor-deze-gebruiker), zoals
    # 'Apps en onderdelen' ze laat zien. Weg: systeemonderdelen, updates/hotfixes, stuurprogramma's en lege namen.
    # BugOS gebruikt de lijst alleen om apps uit de Store VOOR TE STELLEN (de keuze van de eigenaar).
    $sleutels = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )
    $gezien = @{}
    $uit = New-Object System.Collections.Generic.List[object]
    foreach ($sleutel in $sleutels) {
        foreach ($s in @(Get-ItemProperty -Path $sleutel -ErrorAction SilentlyContinue)) {
            $naam = "$(Get-Waarde $s 'DisplayName')".Trim()
            if (-not $naam) { continue }
            if ("$(Get-Waarde $s 'SystemComponent')" -eq '1') { continue }
            # Een update hangt onder een 'ouder' (ParentKeyName) of heeft een ReleaseType.
            if (Get-Waarde $s 'ParentKeyName') { continue }
            if ("$(Get-Waarde $s 'ReleaseType')" -match 'Update|Hotfix|Service Pack') { continue }
            if ($naam -match '\bKB\d{6,}\b' -or $naam -match '^(Security )?Update for|^Hotfix for') { continue }
            # Stuurprogramma's (Windows Driver Package, '... Driver', Nederlandse Windows: 'stuurprogramma').
            if ($naam -match '(?i)\bdrivers?\b|stuurprogramma|Treiber|Windows Driver Package') { continue }
            # Dubbelen (hetzelfde programma als 32- en 64-bit, of machine en gebruiker): één keer.
            $k = $naam.ToLowerInvariant()
            if ($gezien.ContainsKey($k)) { continue }
            $gezien[$k] = $true
            $uit.Add([ordered]@{ naam = $naam; uitgever = "$(Get-Waarde $s 'Publisher')".Trim(); versie = "$(Get-Waarde $s 'DisplayVersion')".Trim() })
        }
    }
    return @($uit | Sort-Object { $_.naam })
}

function Get-ChromiumProfielen {
    # Alle profielen van Chrome, Edge en Brave die bladwijzers hebben. 'Local State' (JSON) somt de profielen op met
    # hun naam ("Persoon 1", "Werk"). We lezen dat met de JavaScriptSerializer van .NET: ConvertFrom-Json van
    # PowerShell 5.1 struikelt over sleutels die alleen in hoofdletters verschillen, en die komen in dat bestand voor.
    Add-Type -AssemblyName System.Web.Extensions
    $uit = New-Object System.Collections.Generic.List[object]
    foreach ($b in $script:ChromiumMappen.GetEnumerator()) {
        $basis = $b.Value
        if (-not (Test-Path -LiteralPath $basis)) { continue }
        $profielen = [ordered]@{}
        try {
            $lezer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
            $lezer.MaxJsonLength = [int]::MaxValue
            $staat = $lezer.DeserializeObject([System.IO.File]::ReadAllText((Join-Path $basis 'Local State')))
            $cache = $staat['profile']['info_cache']
            foreach ($map in $cache.Keys) {
                $info = $cache[$map]
                $profielen[$map] = if ($info -is [System.Collections.IDictionary] -and $info.ContainsKey('name')) { "$($info['name'])" } else { $map }
            }
        } catch { Write-Verbose "Local State van $($b.Key) niet te lezen." }
        if ($profielen.Count -eq 0) {
            # Reserve: de mappen 'Default' en 'Profile 1', 'Profile 2'... (zonder naam: dan de mapnaam).
            foreach ($d in @(Get-ChildItem -LiteralPath $basis -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -eq 'Default' -or $_.Name -match '^Profile \d+$' })) {
                $profielen[$d.Name] = $d.Name
            }
        }
        foreach ($p in $profielen.GetEnumerator()) {
            $bestand = Join-Path (Join-Path $basis $p.Key) 'Bookmarks'
            if (-not (Test-Path -LiteralPath $bestand)) { continue }
            $uit.Add([pscustomobject]@{ Browser = $b.Key; Profiel = $p.Key; Naam = $p.Value; Bestand = $bestand })
        }
    }
    return $uit.ToArray()
}

function Get-FirefoxProfielen([string] $Map = $script:FirefoxMap) {
    # Alle Firefox-profielen uit profiles.ini, met de nieuwste bladwijzer-back-up (Firefox maakt die zelf elke dag,
    # als .jsonlz4) en welk profiel het standaardprofiel is. Met -Map $script:ThunderbirdMap: die van Thunderbird
    # (zelfde opbouw; daar is geen bladwijzer-back-up, dus Backup blijft leeg).
    $uit = New-Object System.Collections.Generic.List[object]
    $ini = Join-Path $Map 'profiles.ini'
    if (-not (Test-Path -LiteralPath $ini)) { return $uit.ToArray() }
    # profiles.ini in stukken [Kopje] met sleutel=waarde.
    $stukken = New-Object System.Collections.Generic.List[object]
    $huidig = $null
    foreach ($regel in (Get-Content -LiteralPath $ini -Encoding UTF8)) {
        if ($regel -match '^\s*\[(.+)\]\s*$') { $huidig = @{ '_kop' = $Matches[1] }; $stukken.Add($huidig) }
        elseif ($huidig -and $regel -match '^\s*([^=;#]+?)\s*=\s*(.*?)\s*$') { $huidig[$Matches[1]] = $Matches[2] }
    }
    # Nieuwe Firefox: het standaardprofiel staat bij [Install...] (per installatie). Oude Firefox: Default=1 bij het
    # profiel zelf. De eerste wint.
    $installStandaard = $null
    foreach ($s in $stukken) { if ($s['_kop'] -like 'Install*' -and $s['Default']) { $installStandaard = $s['Default']; break } }
    $profielen = @($stukken | Where-Object { $_['_kop'] -like 'Profile*' -and $_['Path'] })
    foreach ($s in $profielen) {
        $pad = if ($s['IsRelative'] -eq '1') { Join-Path $Map ($s['Path'] -replace '/', '\') } else { $s['Path'] }
        if (-not (Test-Path -LiteralPath $pad)) { continue }
        if ($installStandaard) { $isStandaard = ($s['Path'] -eq $installStandaard) }
        else { $isStandaard = ($s['Default'] -eq '1') -or ($profielen.Count -eq 1) }
        $backup = Get-ChildItem -LiteralPath (Join-Path $pad 'bookmarkbackups') -Filter '*.jsonlz4' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $uit.Add([pscustomobject]@{
            Profiel   = Split-Path $pad -Leaf
            Naam      = if ($s['Name']) { $s['Name'] } else { Split-Path $pad -Leaf }
            Pad       = $pad
            Standaard = [bool]$isStandaard
            Backup    = if ($backup) { $backup.FullName } else { $null }
        })
    }
    return $uit.ToArray()
}

function Copy-FirefoxProfiel([string] $bron, [string] $doel) {
    # Het Firefox-profiel meenemen (geschiedenis, bladwijzers, extensies, instellingen), maar ZONDER wachtwoorden,
    # cookies en open tabbladen (die laatste bevatten inlog-sessies). Geeft de namen terug van mappen die te groot
    # waren en thuis bleven.
    $grootTeVeel = New-Object System.Collections.Generic.List[string]
    $xd = New-Object System.Collections.Generic.List[string]
    # Rommel en privé-dingen die BugOS niet nodig heeft: de cache, sessies (inlog!), crashrapporten en telemetrie.
    foreach ($n in $script:FirefoxRommel) { $xd.Add($n) }
    foreach ($map in @(Get-ChildItem -LiteralPath $bron -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($xd.Contains($map.Name)) { continue }
        $som = (Get-ChildItem -LiteralPath $map.FullName -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
        if ($som -and $som -gt $script:FirefoxGrens) { $xd.Add($map.FullName); $grootTeVeel.Add($map.Name) }
    }
    # /XF: wachtwoorden (logins*.json, key4.db, key3.db, signons.sqlite), cookies, open tabbladen en de slotjes van
    # een draaiende Firefox. robocopy kijkt naar de bestandsnaam op elke diepte.
    $xf = @('logins.json', 'logins-backup.json', 'logins.db', 'logins.db-wal', 'logins.db-shm', 'key4.db', 'key3.db', 'signons.sqlite', 'cookies.sqlite*', 'sessionstore*', 'parent.lock', '.parentlock', 'lock')
    $argumenten = @($bron, $doel, '/E', '/R:1', '/W:1', '/XJ', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XF') + $xf + @('/XD') + $xd.ToArray()
    $null = & robocopy @argumenten
    if ($LASTEXITCODE -ge 16) { throw (T 'Het Firefox-profiel kopiëren lukte niet.' 'Copying the Firefox profile failed.') }
    if ($LASTEXITCODE -ge 8) {
        $script:Deels += 'Firefox'
        Add-CopyLog (T "Firefox - een paar bestanden konden niet mee (robocopy $LASTEXITCODE). Sluit Firefox en kopieer opnieuw." "Firefox - a few files could not be copied (robocopy $LASTEXITCODE). Close Firefox and copy again.")
    }
    return $grootTeVeel.ToArray()
}

function Add-CopyLog([string[]] $regels) {
    # A line in copy-log.txt on the stick (in BugOS-Switch): what could not come along, so you can look it up.
    # BugOS points to it when the field 'log' is in bugos-switch.json (FORMAT.md).
    if (-not $script:CopyLog) { return }
    try { [System.IO.File]::AppendAllText($script:CopyLog, (($regels -join "`r`n") + "`r`n"), (New-Object System.Text.UTF8Encoding($false))) }
    catch { Write-Verbose 'Could not write copy-log.txt.' }
}

function Test-Kopie([string] $bron, [string] $kopie, [string] $naam) {
    # After robocopy: is every file that should go along really in the copy, with the same size? robocopy can skip
    # files without saying so in its exit code (a file that is open, a OneDrive folder it sees as a link with /XJ).
    # Whatever is missing, we copy once more one by one. What still fails goes in copy-log.txt, and the folder in
    # Deels, so you hear it on Windows AND in BugOS. Returns how many files are still missing.
    $bron = [System.IO.Path]::GetFullPath($bron).TrimEnd('')
    $kopie = [System.IO.Path]::GetFullPath($kopie).TrimEnd('')
    $daar = New-Object 'System.Collections.Generic.Dictionary[string,int64]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($f in (Get-Bestanden $kopie -ZonderRegels)) { $daar[$f.FullName.Substring($kopie.Length + 1)] = $f.Length }
    $mist = New-Object System.Collections.Generic.List[string]
    foreach ($f in (Get-Bestanden $bron)) {
        if (-not $script:CloudMee -and (Test-AlleenInCloud $f)) { continue }
        $rel = $f.FullName.Substring($bron.Length + 1)
        $lengte = [int64]0
        if ($daar.TryGetValue($rel, [ref]$lengte) -and $lengte -eq $f.Length) { continue }
        $naar = Join-Path $kopie $rel
        try {
            [void][System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($naar))
            Copy-Item -LiteralPath $f.FullName -Destination $naar -Force -ErrorAction Stop
            $f.Refresh()
            if ((Get-Item -LiteralPath $naar -Force -ErrorAction Stop).Length -ne $f.Length) { throw 'size differs' }
        } catch {
            $mist.Add($f.FullName)
        }
    }
    if ($mist.Count -gt 0) {
        Add-CopyLog (@((T "$naam - deze bestanden konden niet mee ($($mist.Count)):" "$naam - these files could not be copied ($($mist.Count)):")) + @($mist | ForEach-Object { "  $_" }))
    }
    return $mist.Count
}

function Invoke-Meenemen([string] $doelSchijf, [scriptblock] $Voortgang) {
    # Alleen wat een vinkje heeft op 'Kies wat meegaat', zonder wat je bij 'Niet mee' uitsloot ($script:NietMee en
    # $script:UitRegels; in het werk naast het venster gezet door Start-Werk).
    $doel = Join-Path $doelSchijf 'BugOS-Switch'
    New-Item -ItemType Directory -Force -Path $doel | Out-Null
    # A bugos-switch.json from an earlier time goes first: stops this copy halfway (you pressed Stop, the stick was
    # pulled out), then there is no summary that says everything is there. It is written again at the very end.
    Remove-Item -LiteralPath (Join-Path $doel 'bugos-switch.json') -Force -ErrorAction SilentlyContinue
    $script:CopyLog = Join-Path $doel 'copy-log.txt'
    Remove-Item -LiteralPath $script:CopyLog -Force -ErrorAction SilentlyContinue
    $stap = 0
    # Eerst opruimen wat er van een eerdere keer staat en nu niet meer mee moet (het venster vroeg dat al), dan de
    # mappen, en daarna: extra mappen, lettertypen, e-mail, bladwijzers, het Firefox-profiel, de achtergrond, en
    # instellingen/wifi/printers/programma's.
    $aantal = $script:Mappen.Count + 8
    # De balk gaat bij elk onderdeel een stukje verder, maar de tekst ('Firefox meenemen...') verandert alleen als dat
    # onderdeel er echt is en een vinkje heeft. Met een lege tekst houdt het venster de vorige tekst (zie Start-Werk).
    # Zo staat er nooit 'Firefox meenemen...' op een computer zonder Firefox (gemeld door de eigenaar, 2026-11-30).
    $meld = {
        param([bool] $echt, [string] $tekst)
        & $Voortgang ([int](100 * $stap / $aantal)) $(if ($echt) { $tekst } else { '' })
    }
    $stap++
    & $Voortgang ([int](100 * $stap / $aantal)) (T 'Opruimen wat niet meer mee moet...' 'Cleaning up what no longer goes along...')
    $null = Remove-OudeResten $doel
    $uitArg = Get-RobocopyUit
    $mee = @(Get-MeeMappen)
    $mappenMee = New-Object System.Collections.Generic.List[string]
    # Mappen waar een paar bestanden niet mee konden (open in een programma, groter dan 4 GB op FAT32, alleen in
    # OneDrive): de rest gaat gewoon door (U094).
    $script:Deels = @()
    # Wil je de bestanden die alleen in OneDrive staan niet mee (eerst downloaden duurt lang), dan slaat robocopy
    # bestanden met het kenmerk OFFLINE over (/XA:O). Windows geeft dat kenmerk aan OneDrive-bestanden die alleen in
    # de cloud staan. Wat er overblijft, staat in bugos-switch.json (cloud), zodat BugOS het kan zeggen.
    $cloudArg = @()
    if (-not $script:CloudMee) { $cloudArg = @('/XA:O') }
    foreach ($m in $script:Mappen) {
        $stap++
        if (-not @($mee | Where-Object { $_.Naam -eq $m.Naam })) { continue }
        $bron = Get-BekendeMap $m.Sleutel
        & $Voortgang ([int](100 * $stap / $aantal)) (T "Kopiëren: $(Get-MapNaam $m.Naam)..." "Copying: $(Get-MapNaam $m.Naam)...")
        if (-not $bron -or -not (Test-Path -LiteralPath $bron)) {
            # The folder had a tick but is gone now (Windows cannot find it): say so, never skip it silently.
            $script:Deels += $m.Naam
            Add-CopyLog (T "$($m.Naam) - de map is niet gevonden ($bron)." "$($m.Naam) - the folder was not found ($bron).")
            continue
        }
        if ($bron) {
            # Voluit (geen korte naam als RUNNER~1): robocopy vergelijkt een plek bij /XD met het pad zoals het hier staat.
            $bron = [System.IO.Path]::GetFullPath($bron).TrimEnd('\')
            $mappenMee.Add($m.Naam)
            # /E alle submappen, /R:1 /W:1 niet eindeloos wachten, /XJ geen snelkoppel-lussen,
            # /XF geen Windows-hulpbestanden (die zie je anders in elke map in BugOS) (U096), en daarachter (@uitArg)
            # wat je bij 'Niet mee' uitsloot: als bestand (/XF) en als map (/XD).
            $null = robocopy $bron (Join-Path $doel $m.Naam) /E /R:1 /W:1 /XJ /NFL /NDL /NJH /NJS /NP @cloudArg /XF desktop.ini Thumbs.db @uitArg
            # robocopy: 8 = een paar bestanden niet, 16 = helemaal mislukt (bijv. de schijf is weg).
            if ($LASTEXITCODE -ge 16) { throw (T "Kopiëren van $($m.Naam) lukte niet." "Copying $($m.Naam) failed.") }
            & $Voortgang ([int](100 * $stap / $aantal)) (T "Nakijken: $(Get-MapNaam $m.Naam)..." "Checking: $(Get-MapNaam $m.Naam)...")
            if ((Test-Kopie $bron (Join-Path $doel $m.Naam) $m.Naam) -gt 0 -and $script:Deels -notcontains $m.Naam) { $script:Deels += $m.Naam }
        }
    }

    # Extra mappen die je zelf koos (bijvoorbeeld D:\Foto's), elk in Extra\<naam>. Een vorige keer kan andere
    # extra mappen hebben gehad: die blijven op de schijf staan, maar BugOS kijkt alleen naar wat in de JSON staat.
    # De namen tellen over ALLE extra mappen (ook zonder vinkje), zodat een map steeds dezelfde naam houdt.
    $stap++
    & $meld ([bool]@($mee | Where-Object { $_.Extra }).Count) (T 'Kopiëren: je andere mappen...' 'Copying: your other folders...')
    $extra = New-Object System.Collections.Generic.List[object]
    $gebruikt = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($e in $script:ExtraMappen) {
        $naam = Get-ExtraNaam $e $gebruikt
        if (-not @($mee | Where-Object { $_.Extra -and $_.Pad -eq $e })) { continue }
        if (-not (Test-Path -LiteralPath $e)) {
            # A folder on a disk or network place that is not connected now: say so, never skip it silently.
            $script:Deels += $naam
            Add-CopyLog (T "$naam - de map is niet gevonden ($e). Zit de schijf erin?" "$naam - the folder was not found ($e). Is the drive connected?")
            continue
        }
        $extraDoel = Join-Path (Join-Path $doel 'Extra') $naam
        $null = robocopy ([System.IO.Path]::GetFullPath($e).TrimEnd('\')) $extraDoel /E /R:1 /W:1 /XJ /NFL /NDL /NJH /NJS /NP @cloudArg /XF desktop.ini Thumbs.db @uitArg
        if ($LASTEXITCODE -ge 16) { throw (T "Kopiëren van $naam lukte niet." "Copying $naam failed.") }
        if ((Test-Kopie $e $extraDoel $naam) -gt 0) { $script:Deels += $naam }
        $extra.Add([ordered]@{ naam = $naam; map = "Extra/$naam"; van = $e })
    }

    # Je eigen lettertypen (alleen die jij installeerde, niet die van Windows).
    $stap++
    $letters = @()
    if (Test-Mee 'lettertypen') { $letters = @(Get-Lettertypen) }
    & $meld ($letters.Count -gt 0) (T 'Lettertypen meenemen...' 'Taking fonts...')
    if ($letters.Count -gt 0) {
        $lmap = Join-Path $doel 'Lettertypen'
        New-Item -ItemType Directory -Force -Path $lmap | Out-Null
        $nietMee = @()
        foreach ($f in $letters) {
            try { Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $lmap $f.Name) -Force -ErrorAction Stop }
            catch { $nietMee += $f.FullName }
        }
        if ($nietMee.Count -gt 0) {
            $script:Deels += 'Lettertypen'
            Add-CopyLog (@((T 'Lettertypen - niet gekopieerd:' 'Fonts - not copied:')) + @($nietMee | ForEach-Object { "  $_" }))
        }
    }

    # E-mail: je Thunderbird (zonder wachtwoorden), en Outlook-mailbestanden (.pst) die niet al in Documenten staan.
    $stap++
    $tbProfiel = $null
    $tb = $null
    if (Test-Mee 'thunderbird') { $tb = Get-ThunderbirdProfiel }
    $outlook = @()
    if (Test-Mee 'outlook') { $outlook = @(Get-OutlookBestanden) }
    & $meld ([bool]$tb -or $outlook.Count -gt 0) (T 'E-mail meenemen...' 'Taking e-mail...')
    if ($tb) {
        try {
            Copy-ThunderbirdProfiel $tb.Pad (Join-Path (Join-Path $doel 'Thunderbird') $tb.Profiel)
            $tbProfiel = "Thunderbird/$($tb.Profiel)"
        } catch {
            $script:Deels += 'Thunderbird'
            Add-CopyLog "Thunderbird - $($_.Exception.Message)"
        }
    }
    $pst = New-Object System.Collections.Generic.List[string]
    if ($outlook.Count -gt 0) {
        $omap = Join-Path $doel 'Outlook'
        New-Item -ItemType Directory -Force -Path $omap | Out-Null
        foreach ($p in $outlook) {
            # Een .pst die open is in Outlook, kan niet gekopieerd worden: dan staat hij niet in de lijst.
            try { Copy-Item -LiteralPath $p.FullName -Destination (Join-Path $omap $p.Name) -Force; $pst.Add("Outlook/$($p.Name)") }
            catch { $script:Deels += 'Outlook'; Add-CopyLog "Outlook - $($p.FullName): $($_.Exception.Message)" }
        }
    }
    # De .pst-bestanden die al met Documenten meegingen, ook noemen: BugOS legt dan uit hoe je ze opent. (Alleen als
    # Documenten meeging, en niet wat je bij 'Niet mee' uitsloot.)
    $docs = Get-BekendeMap 'MyDocuments'
    if ($docs -and $mappenMee.Contains('Documents') -and (Test-Path -LiteralPath $docs)) {
        foreach ($p in @((Get-Bestanden $docs) | Where-Object { $_.Extension -eq '.pst' })) {
            $pst.Add('Documents/' + ($p.FullName.Substring($docs.TrimEnd('\').Length + 1) -replace '\\', '/'))
        }
    }

    # Bladwijzers van ALLE profielen van Chrome, Edge en Brave (allemaal hetzelfde JSON-formaat), als
    # Bladwijzers/<Browser>-<Profiel>.json, en van Firefox de nieuwste back-up per profiel (FORMAT.md).
    $stap++
    & $Voortgang ([int](100 * $stap / $aantal)) (T 'Bladwijzers meenemen...' 'Taking bookmarks...')
    $bw = Join-Path $doel 'Bladwijzers'
    New-Item -ItemType Directory -Force -Path $bw | Out-Null
    # Wat er van een eerdere keer in de map Bladwijzers staat, eerst weg: de namen van versie 1 (één bestand per
    # browser; anders zou BugOS die bladwijzers twee keer binnenhalen) en profielen die nu geen vinkje hebben (BugOS
    # neemt elk bestand in die map mee). Alleen bladwijzerbestanden, en alleen in deze map op de USB-schijf.
    foreach ($oud in @(Get-ChildItem -LiteralPath $bw -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in @('.json', '.jsonlz4') })) {
        Remove-Item -LiteralPath $oud.FullName -Force -ErrorAction SilentlyContinue
    }
    $browsers = New-Object System.Collections.Generic.List[object]
    try {
        foreach ($p in @(Get-ChromiumProfielen | Where-Object { Test-Mee "bw:$($_.Browser):$($_.Profiel)" })) {
            $bestand = "$($p.Browser)-$($p.Profiel).json"
            Copy-Item -LiteralPath $p.Bestand -Destination (Join-Path $bw $bestand) -Force
            $browsers.Add([ordered]@{ browser = $p.Browser; profiel = $p.Profiel; naam = $p.Naam; bladwijzers = "Bladwijzers/$bestand" })
        }
    } catch { Write-Verbose 'Bladwijzers van Chrome/Edge/Brave niet (allemaal) gelukt.' }
    $firefox = @()
    try { $firefox = @(Get-FirefoxProfielen) } catch { Write-Verbose 'Firefox-profielen niet te lezen.' }
    foreach ($p in $firefox) {
        if (-not $p.Backup -or -not (Test-Mee "bw:Firefox:$($p.Profiel)")) { continue }
        try {
            $bestand = "Firefox-$($p.Profiel).jsonlz4"
            Copy-Item -LiteralPath $p.Backup -Destination (Join-Path $bw $bestand) -Force
            $browsers.Add([ordered]@{ browser = 'Firefox'; profiel = $p.Profiel; naam = $p.Naam; bladwijzers = "Bladwijzers/$bestand" })
        } catch { Write-Verbose "Bladwijzers van Firefox-profiel $($p.Profiel) niet gelukt." }
    }

    # Het standaardprofiel van Firefox (alleen als Windows Firefox heeft), zonder wachtwoorden en cookies. De tekst
    # 'Firefox meenemen...' alleen als er echt een Firefox is (eigenaar: 'ik heb geen Firefox', maar het stond er wel).
    $stap++
    $script:FirefoxOverslagen = @()
    $firefoxProfiel = $null
    $standaard = @($firefox | Where-Object { $_.Standaard }) | Select-Object -First 1
    & $meld ([bool]$standaard -and (Test-Mee 'firefox')) (T 'Firefox meenemen...' 'Taking Firefox...')
    if ($standaard -and (Test-Mee 'firefox')) {
        try {
            $script:FirefoxOverslagen = @(Copy-FirefoxProfiel $standaard.Pad (Join-Path (Join-Path $doel 'Firefox') $standaard.Profiel))
            $firefoxProfiel = "Firefox/$($standaard.Profiel)"
        } catch {
            $script:Deels += 'Firefox'
            Add-CopyLog "Firefox - $($_.Exception.Message)"
        }
    }

    # De bureaubladachtergrond, zodat BugOS meteen vertrouwd voelt.
    $stap++
    & $meld ((Test-Mee 'achtergrond') -and (Test-Path -LiteralPath $script:AchtergrondBestand)) (T 'Achtergrond meenemen...' 'Taking wallpaper...')
    if ((Test-Mee 'achtergrond') -and (Test-Path -LiteralPath $script:AchtergrondBestand)) { Copy-Item -LiteralPath $script:AchtergrondBestand -Destination (Join-Path $doel 'achtergrond.jpg') -Force }

    # Instellingen, wifi-namen, netwerkprinters en het lijstje programma's. Elk onderdeel apart: lukt er één niet
    # (bijv. geen wifi-kaart, of de printerdienst staat uit), dan laten we alleen dat veld weg.
    $stap++
    & $Voortgang ([int](100 * $stap / $aantal)) (T 'Instellingen, wifi-namen, printers en programma''s...' 'Settings, Wi-Fi names, printers and programs...')
    $instellingen = $null; $wifi = $null; $printers = $null; $programmas = $null
    # Zonder vinkje: het veld blijft weg (dan slaat BugOS dat deel over), net als wanneer het niet te lezen was.
    if (Test-Mee 'instellingen') { try { $instellingen = Get-Instellingen } catch { Write-Verbose 'Instellingen niet te lezen.' } }
    if (Test-Mee 'wifi') { try { $wifi = @(Get-WifiNetwerken) } catch { Write-Verbose 'Wifi niet te lezen.' } }
    if (Test-Mee 'printers') { try { $printers = @(Get-NetwerkPrinters) } catch { Write-Verbose 'Printers niet te lezen.' } }
    if (Test-Mee 'programmas') { try { $programmas = @(Get-Programmas) } catch { Write-Verbose 'Programma''s niet te lezen.' } }

    # Versie 2. De velden van versie 1 blijven precies zo, zodat een oude BugOS de schijf nog kan lezen.
    $info = [ordered]@{
        versie     = 2
        gemaakt    = (Get-Date).ToString('s')
        gebruiker  = $env:USERNAME
        computer   = $env:COMPUTERNAME
        taal       = (Get-Culture).Name
        mappen     = @($mappenMee.ToArray())
        deels      = @($script:Deels | Select-Object -Unique)
    }
    if (Test-Path -LiteralPath $script:CopyLog) { $info.log = 'copy-log.txt' }
    # De nieuwe velden alleen als ze gelezen konden worden: een ontbrekend veld betekent voor BugOS "sla over en zeg
    # het". @() om de lijsten, zodat één wifi-netwerk toch een lijst blijft (en geen los object) in de JSON.
    if ($instellingen -and $instellingen.Count -gt 0) { $info.instellingen = $instellingen }
    if ($null -ne $wifi) { $info.wifi = @($wifi) }
    if ($null -ne $printers) { $info.printers = @($printers) }
    if ($null -ne $programmas) { $info.programmas = @($programmas) }
    $info.browsers = @($browsers.ToArray())
    if ($firefoxProfiel) { $info.firefox_profiel = $firefoxProfiel }
    # Bestanden slimmer (E). Elk veld alleen als er iets is: een ontbrekend veld = 'niets van dit soort'.
    if ($extra.Count -gt 0) { $info.extra = @($extra.ToArray()) }
    if ($letters.Count -gt 0) { $info.lettertypen = [ordered]@{ map = 'Lettertypen'; aantal = $letters.Count } }
    if ($tbProfiel) { $info.thunderbird_profiel = $tbProfiel }
    if ($pst.Count -gt 0) { $info.outlook = [ordered]@{ pst = @($pst.ToArray()) } }
    # Wat je uitzette en uitsloot (alleen ter info: BugOS doet al niets met wat er niet op staat; FORMAT.md).
    if ($script:NietMee.Count -gt 0) { $info.niet_mee = @($script:NietMee | Sort-Object) }
    if ($script:Uitsluiten.Count -gt 0) { $info.uitgesloten = @($script:Uitsluiten.ToArray()) }
    if ($script:Cloud -and $script:Cloud.Aantal -gt 0) {
        $info.cloud = [ordered]@{
            aantal      = $script:Cloud.Aantal
            bytes       = $script:Cloud.Bytes
            voorbeelden = @($script:Cloud.Voorbeelden)
            meegenomen  = [bool]$script:CloudMee
        }
    }
    # -Depth: standaard stopt ConvertTo-Json na 2 lagen, en de muis-instellingen zitten op laag 3.
    $info | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $doel 'bugos-switch.json') -Encoding UTF8
    & $Voortgang 100 (T 'Klaar!' 'Done!')
}

# ========================================================== 4. USB-STICK ==
# (Vroeger stond hier '3. Ruimte maken': Windows kleiner maken voor BugOS ernaast. Dat doet het installatieprogramma op
# de stick nu zelf, met 'Eerst ruimte maken' na 'De schijf delen met Windows of een ander systeem'.)

function Test-UsbLetter([object] $logisch) {
    # Hangt deze schijfletter aan een USB-schijf? Eerst zoals 'USB-stick maken' (Get-Disk: BusType USB, ook voor snelle
    # USB-SSD's die zich als SCSI melden) (U296); lukt dat niet (geen beheerdersrechten), dan via WMI (U284).
    try {
        $bus = (Get-Partition -DriveLetter $logisch.DeviceID.Substring(0, 1) -ErrorAction Stop | Get-Disk -ErrorAction Stop).BusType
        if ("$bus" -eq 'USB') { return $true }
        if ($bus) { return $false }
    } catch { }
    try {
        foreach ($deel in @(Get-CimAssociatedInstance -InputObject $logisch -ResultClassName Win32_DiskPartition -ErrorAction Stop)) {
            foreach ($schijf in @(Get-CimAssociatedInstance -InputObject $deel -ResultClassName Win32_DiskDrive -ErrorAction Stop)) {
                if ($schijf.InterfaceType -eq 'USB' -or "$($schijf.PNPDeviceID)" -like 'USBSTOR*' -or "$($schijf.MediaType)" -like 'External*') { return $true }
            }
        }
    } catch { }
    return $false
}

function Get-UsbSchijven {
    Get-Disk | Where-Object { $_.BusType -eq 'USB' -and $_.Size -gt 7GB -and -not $_.IsBoot -and -not $_.IsSystem }
}

function Get-SchijfVanPad([string] $pad) {
    # The disk number a file or folder is on (a drive letter), or -1 (a network place, or not known).
    try {
        $vol = [System.IO.Path]::GetFullPath($pad)
        if ($vol -notmatch '^([A-Za-z]):') { return -1 }
        return [int](Get-Partition -DriveLetter $Matches[1] -ErrorAction Stop | Select-Object -First 1).DiskNumber
    } catch { return -1 }
}

function Get-StickOverzicht([int] $nummer, [string[]] $nodigHier) {
    # Before a disk is wiped: what would be lost. The backup (BugOS-Switch) and from which computer it came; every
    # other file outside LiveOS and our own text (you may keep your own files on a BugOS stick); and which of the
    # places in $nodigHier (the ISO, your extra folders, the Switch itself) are on this very disk.
    $map = Get-SwitchBackup $nummer
    $inhoud = if ($map) { Get-Inhoud $map } else { [pscustomobject]@{ Aantal = 0; Bytes = 0L } }
    $computer = ''
    if ($map) {
        try { $computer = "$(([System.IO.File]::ReadAllText((Join-Path $map 'bugos-switch.json'), [System.Text.Encoding]::UTF8) | ConvertFrom-Json).computer)" } catch { $computer = '' }
    }
    $andere = 0; $andereBytes = 0L
    foreach ($p in @(Get-Partition -DiskNumber $nummer -ErrorAction SilentlyContinue)) {
        if ("$($p.DriveLetter)" -notmatch '^[A-Za-z]$') { continue }
        $wortel = "$($p.DriveLetter):\"
        foreach ($i in @(Get-ChildItem -LiteralPath $wortel -Force -ErrorAction SilentlyContinue)) {
            if ($i.Name -in @('BugOS-Switch', 'LiveOS', 'System Volume Information', '$RECYCLE.BIN', 'Over deze BugOS-stick.txt', 'About this BugOS stick.txt')) { continue }
            if ($i -is [System.IO.DirectoryInfo]) {
                $x = Get-Inhoud $i.FullName; $andere += $x.Aantal; $andereBytes += $x.Bytes
            } else { $andere++; $andereBytes += $i.Length }
        }
    }
    $botst = @($nodigHier | Where-Object { $_ -and (Get-SchijfVanPad $_) -eq $nummer })
    return [pscustomobject]@{ Map = $map; Grootte = [int64]$inhoud.Bytes; Computer = $computer; Andere = $andere; AndereBytes = $andereBytes; Botst = $botst }
}

function Get-SwitchBackup([int] $nummer) {
    # Staat er op deze schijf (een USB-stick) al een backup van je bestanden: de map BugOS-Switch met bugos-switch.json?
    # Geeft het pad van die map (bijv. 'E:\BugOS-Switch'), of $null. Gebruikt bij 'USB-stick maken': die wist de stick,
    # dus een backup die erop staat, moet eerst veilig (U095: vroeger weigerde de Switch dan; nu bewaart hij hem).
    foreach ($p in @(Get-Partition -DiskNumber $nummer -ErrorAction SilentlyContinue)) {
        if ("$($p.DriveLetter)" -match '^[A-Za-z]$') {
            $map = "$($p.DriveLetter):\BugOS-Switch"
            if (Test-Path -LiteralPath (Join-Path $map 'bugos-switch.json')) { return $map }
        }
    }
    return $null
}

function Test-SwitchBestanden([int] $nummer) {
    # Kort: staat er een backup op deze schijf? (Zie Get-SwitchBackup.)
    return [bool](Get-SwitchBackup $nummer)
}

# Wat BugOS zelf op de stick inneemt als we de ISO nog niet kennen: een schatting met ruim marge (de ISO is nu zo'n
# 4,7 GB; het opstartdeel en de marge erbij). Zodra je een ISO kiest, rekenen we met de echte grootte.
$script:BugOSSchatting = 6.5e9
# De echte grootte van de gekozen ISO (alles wat erop staat), gezet door 'USB-stick maken' zodra je een ISO kiest.
$script:IsoGrootte = 0L

function Get-BugOSRuimte {
    # Hoeveel ruimte BugOS zelf op de stick nodig heeft, in bytes. Met een gekozen ISO: de echte grootte van wat erop
    # komt plus het opstartdeel en wat marge (zie Write-BugOSStick: minstens 256 MB voor het opstartdeel). Zonder ISO:
    # de schatting hierboven, zodat de maat nooit te krap uitvalt.
    if ($script:IsoGrootte -gt 0) { return [double]$script:IsoGrootte + 512MB }
    return $script:BugOSSchatting
}

function Test-PastOpStick([int64] $schijfBytes, [int64] $bestanden, [double] $bugos) {
    # Past BugOS plus je bestanden op een stick van $schijfBytes (de echte grootte, zoals Windows hem meet)? Met dezelfde
    # marge als Get-UsbAdvies: 10 procent en 256 MB op je bestanden (kleine bestanden nemen op een grote stick meer
    # plek in dan ze groot zijn), en BugOS zelf zonder marge (daar zit hij al in).
    return ([double]$schijfBytes -ge ([double]$bestanden * 1.10 + 256MB + $bugos))
}

function Get-BugOSStickVolume([switch] $Test) {
    # De BugOS-stick die nu in de computer zit: de schijf BUGOS met de map LiveOS (die maakte 'USB-stick maken').
    # Alleen een schijf aan USB telt (Test-UsbLetter), zodat een toevallige schijf die ook BUGOS heet niet meedoet.
    # -Test: alleen voor de zelftest op GitHub, waar de 'stick' een nep-schijf uit een bestand is (niet aan USB).
    # Geeft Letter ('E:'), Vrij (vrije bytes) en Grootte (bytes van de hele schijf BUGOS), of $null als er geen is.
    try {
        foreach ($v in @(Get-Volume -ErrorAction Stop | Where-Object { $_.FileSystemLabel -eq $script:StickLabel -and "$($_.DriveLetter)" -match '^[A-Za-z]$' })) {
            $letter = "$($v.DriveLetter):"
            if (-not (Test-Path -LiteralPath "$letter\LiveOS\squashfs.img")) { continue }
            $logisch = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$letter'" -ErrorAction SilentlyContinue
            if (-not $Test -and $logisch -and -not (Test-UsbLetter $logisch)) { continue }
            return [pscustomobject]@{ Letter = $letter; Vrij = [int64]$v.SizeRemaining; Grootte = [int64]$v.Size }
        }
    } catch { Write-Verbose 'Kon de schijven niet bekijken.' }
    return $null
}

# ------------------------------------------------- 4b. een stick die in Windows bruikbaar blijft --
# Vroeger schreven we de ISO 'rauw' op de stick. Dan zag Windows drie rare stukken (een ISO-deel, een opstartdeel en
# een leeg deel) en was de rest van de stick niet meer te gebruiken. Nu doen we het zoals Ventoy:
#   - partition 1: a small boot part (FAT32, type EF, active) called BUGOS START. The computer starts from it (shim,
#     grub, kernel, initrd). Windows does not show a part of type EF. It comes first and has its own name because
#     the computer's boot menu lists the parts of a stick: 'BUGOS START' (or 'Partition 1') is the one to pick, not
#     BUGOS (2026-12: a user picked BUGOS in the boot menu and nothing started).
#   - partition 2: an ordinary exFAT drive called BUGOS. Windows shows it, with the rest of the space free for your
#     own files and the backup. BugOS itself is on it (LiveOS\squashfs.img, bigger than 4 GB: hence exFAT, not
#     FAT32; and a computer only starts from FAT32, hence the two parts: like Ventoy and Rufus).
# grub start BugOS met root=live:LABEL=BUGOS. Dat kan alleen als de ISO exFAT kan lezen: zo'n ISO heeft het merkteken
# bugos.stick=2 in grub.cfg (iso_live/src/build.sh). Een oudere ISO zonder merkteken gaat op de oude manier.
#
# De ISO lezen we zelf (ISO 9660), zonder hem in Windows te openen: de BugOS-ISO heeft geen Windows-namen (Joliet) en
# een bestand van meer dan 4 GB in stukken ('multi-extent'). Windows laat zo'n ISO niet altijd goed zien.

$script:StickLabel = 'BUGOS'
$script:EfiLabel = 'BUGOS START'   # at most 11 characters (FAT32)
$script:StickMerk = 'bugos.stick=2'

function Get-IsoNaam([byte[]] $data, [int] $i, [int] $len, [int] $naamLen) {
    # De echte naam uit Rock Ridge (NM), anders de ISO-naam zonder ';1' in kleine letters.
    $su = $i + 33 + $naamLen
    if ($naamLen % 2 -eq 0) { $su++ }
    $eind = $i + $len
    $rr = ''
    while ($su + 4 -le $eind) {
        $sig = [System.Text.Encoding]::ASCII.GetString($data, $su, 2)
        $elen = [int]$data[$su + 2]
        if ($elen -lt 4 -or $su + $elen -gt $eind) { break }
        if ($sig -eq 'NM' -and $elen -gt 5) { $rr += [System.Text.Encoding]::UTF8.GetString($data, $su + 5, $elen - 5) }
        $su += $elen
    }
    if ($rr) { return $rr }
    $naam = [System.Text.Encoding]::ASCII.GetString($data, $i + 33, $naamLen)
    return (($naam -replace ';\d+$', '').TrimEnd('.')).ToLowerInvariant()
}

function Read-IsoMap([string] $iso) {
    # Alle bestanden in de ISO: pad ('LiveOS/squashfs.img', hoofdletters tellen niet) -> stukken (begin, lengte) in bytes.
    $s = [System.IO.File]::Open($iso, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        $sector = New-Object byte[] 2048
        $pvd = $null
        for ($lba = 16; $lba -lt 64; $lba++) {
            [void]$s.Seek([int64]$lba * 2048, [System.IO.SeekOrigin]::Begin)
            if ($s.Read($sector, 0, 2048) -ne 2048) { break }
            if ([System.Text.Encoding]::ASCII.GetString($sector, 1, 5) -ne 'CD001') { break }
            if ($sector[0] -eq 1) { $pvd = $sector.Clone(); break }
            if ($sector[0] -eq 255) { break }
        }
        if ($null -eq $pvd) { throw (T 'Dit is geen BugOS-bestand (geen ISO).' 'This is not a BugOS file (not an ISO).') }
        $label = [System.Text.Encoding]::ASCII.GetString($pvd, 40, 32).Trim()
        $bestanden = @{}
        $rij = New-Object 'System.Collections.Generic.Queue[object]'
        $rij.Enqueue(@('', [BitConverter]::ToUInt32($pvd, 158), [BitConverter]::ToUInt32($pvd, 166)))
        $gezien = New-Object 'System.Collections.Generic.HashSet[uint32]'
        while ($rij.Count -gt 0) {
            $map = $rij.Dequeue()
            $pad = [string]$map[0]; $plek = [uint32]$map[1]; $lengte = [int]$map[2]
            if (-not $gezien.Add($plek) -or $lengte -le 0 -or $lengte -gt 64MB) { continue }
            $data = New-Object byte[] $lengte
            [void]$s.Seek([int64]$plek * 2048, [System.IO.SeekOrigin]::Begin)
            $gelezen = 0
            while ($gelezen -lt $lengte) {
                $n = $s.Read($data, $gelezen, $lengte - $gelezen)
                if ($n -le 0) { break }
                $gelezen += $n
            }
            $i = 0
            while ($i -lt $lengte) {
                $len = [int]$data[$i]
                if ($len -eq 0) { $i = ([int][math]::Floor($i / 2048) + 1) * 2048; continue }
                if ($len -lt 34 -or $i + $len -gt $lengte) { break }
                $naamLen = [int]$data[$i + 32]
                # \0 en \1 zijn 'deze map' en 'de map erboven'.
                if (-not ($naamLen -eq 1 -and $data[$i + 33] -le 1)) {
                    $naam = Get-IsoNaam $data $i $len $naamLen
                    $volledig = if ($pad) { "$pad/$naam" } else { $naam }
                    $extPlek = [BitConverter]::ToUInt32($data, $i + 2)
                    $extLen = [BitConverter]::ToUInt32($data, $i + 10)
                    if (([int]$data[$i + 25] -band 2) -ne 0) {
                        $rij.Enqueue(@($volledig, $extPlek, $extLen))
                    } else {
                        # Een bestand van meer dan 4 GB staat er meerdere keren, elk met het volgende stuk.
                        if (-not $bestanden.ContainsKey($volledig)) { $bestanden[$volledig] = New-Object 'System.Collections.Generic.List[object]' }
                        $bestanden[$volledig].Add(@(([int64]$extPlek * 2048), [int64]$extLen))
                    }
                }
                $i += $len
            }
        }
        return [pscustomobject]@{ Label = $label; Bestanden = $bestanden; Pad = $iso }
    } finally { $s.Dispose() }
}

function Get-IsoGrootte($kaart, [string] $naam) {
    $som = 0L
    foreach ($stuk in $kaart.Bestanden[$naam]) { $som += [int64]$stuk[1] }
    return $som
}

function Read-IsoBytes($kaart, [string] $naam) {
    $uit = New-Object System.IO.MemoryStream
    $in = [System.IO.File]::Open($kaart.Pad, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        foreach ($stuk in $kaart.Bestanden[$naam]) {
            $buf = New-Object byte[] ([int]$stuk[1])
            [void]$in.Seek([int64]$stuk[0], [System.IO.SeekOrigin]::Begin)
            $gelezen = 0
            while ($gelezen -lt $buf.Length) { $n = $in.Read($buf, $gelezen, $buf.Length - $gelezen); if ($n -le 0) { break }; $gelezen += $n }
            $uit.Write($buf, 0, $gelezen)
        }
        return $uit.ToArray()
    } finally { $in.Dispose(); $uit.Dispose() }
}

function Copy-UitIso($kaart, [string] $naam, [string] $doel, [hashtable] $teller, [scriptblock] $Voortgang) {
    # Let op: BugOS is groter dan 2 GB. Max met een klein getal (1) eerst kiest in PowerShell de Int32-versie en gaat dan stuk
    # ('Value was either too large or too small for an Int32'): rekenen met [int64] (gevonden op een echte stick).
    # Eén bestand uit de ISO naar de stick, met voortgang over het geheel ($teller.Klaar van $teller.Totaal).
    if (-not $kaart.Bestanden.ContainsKey($naam)) { throw ((T 'Er ontbreekt iets in het BugOS-bestand: ' 'Something is missing in the BugOS file: ') + $naam) }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $doel) | Out-Null
    $in = [System.IO.File]::Open($kaart.Pad, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    $uit = New-Object System.IO.FileStream($doel, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None, 4MB)
    $buffer = New-Object byte[] (4MB)
    try {
        foreach ($stuk in $kaart.Bestanden[$naam]) {
            [void]$in.Seek([int64]$stuk[0], [System.IO.SeekOrigin]::Begin)
            $rest = [int64]$stuk[1]
            while ($rest -gt 0) {
                $n = $in.Read($buffer, 0, [int][math]::Min([int64]$buffer.Length, $rest))
                if ($n -le 0) { throw (T 'Het BugOS-bestand is niet compleet. Download het opnieuw.' 'The BugOS file is incomplete. Download it again.') }
                $uit.Write($buffer, 0, $n)
                $rest -= $n
                $teller.Klaar += $n
                if ($Voortgang -and ([DateTime]::Now - $teller.Laatste).TotalMilliseconds -gt 250) {
                    $teller.Laatste = [DateTime]::Now
                    & $Voortgang ([int](100 * $teller.Klaar / [math]::Max([int64]1, [int64]$teller.Totaal))) (T "BugOS op de stick zetten: $([math]::Round($teller.Klaar / 1GB, 1)) van $([math]::Round($teller.Totaal / 1GB, 1)) GB" "Putting BugOS on the stick: $([math]::Round($teller.Klaar / 1GB, 1)) of $([math]::Round($teller.Totaal / 1GB, 1)) GB")
                }
            }
        }
        $uit.Flush($true)
    } finally { $uit.Dispose(); $in.Dispose() }
}

function ConvertTo-StickGrub([string] $tekst) {
    # De grub.cfg van de ISO, maar voor de stick: BugOS zelf op de exFAT-schijf BUGOS, en grub zoekt de kernel op het
    # opstartdeel BUGOS START (niet op de ISO, die er niet is).
    $t = $tekst -replace 'root=live:CDLABEL=\S+', "root=live:LABEL=$($script:StickLabel)"
    $t = [regex]::Replace($t, "(search\b[^\r\n]*?\s(?:-l|--label)\s+)(['""]?)[^'""\s]+\2", "`$1'$($script:EfiLabel)'")
    return $t
}

function Get-IsoStickInfo([string] $iso) {
    # Kan deze ISO op een stick die in Windows bruikbaar blijft? Alleen met het merkteken en alle bestanden.
    $kaart = Read-IsoMap $iso
    $nodig = @('LiveOS/squashfs.img', 'images/pxeboot/vmlinuz', 'images/pxeboot/initrd.img', 'EFI/BOOT/BOOTX64.EFI')
    $mist = @($nodig | Where-Object { -not $kaart.Bestanden.ContainsKey($_) })
    $grub = @($kaart.Bestanden.Keys | Where-Object { $_ -like 'EFI/*/grub.cfg' })
    $merk = $false
    foreach ($g in $grub) {
        if ([System.Text.Encoding]::UTF8.GetString((Read-IsoBytes $kaart $g)) -match [regex]::Escape($script:StickMerk)) { $merk = $true }
    }
    $groot = 0L
    foreach ($n in $kaart.Bestanden.Keys) { $groot += Get-IsoGrootte $kaart $n }
    return [pscustomobject]@{ Kaart = $kaart; Bruikbaar = ($mist.Count -eq 0 -and $merk -and $grub.Count -gt 0); Mist = $mist; Grub = $grub; Grootte = $groot }
}

function Test-StickSchijf($schijf, [string] $id = '', [switch] $Test) {
    # Alleen een USB-stick (en in de zelftest op GitHub een nep-schijf uit een bestand), nooit de schijf van Windows.
    $bus = "$($schijf.BusType)"
    $mag = $bus -eq 'USB' -or ($Test -and $bus -eq 'File Backed Virtual')
    if (-not $mag -or $schijf.IsBoot -or $schijf.IsSystem) {
        throw (T 'Veiligheidsstop: dit is geen USB-stick.' 'Safety stop: this is not a USB stick.')
    }
    if ($id -and "$($schijf.UniqueId)" -ne $id) {
        throw (T 'Veiligheidsstop: dit is niet meer de USB-stick die je koos. Kies hem opnieuw.' 'Safety stop: this is no longer the USB stick you chose. Choose it again.')
    }
}

function Clear-Stick([int] $nummer, [string] $id = '', [switch] $Test) {
    # Alles van de stick af en een nieuwe, lege indeling (MBR: oudere Windows en elke computer kunnen dat lezen).
    # The safety check right here, just before the wipe, so no caller can skip it.
    $schijf = Get-Disk -Number $nummer
    Test-StickSchijf $schijf $id -Test:$Test
    if ($schijf.IsOffline) { Set-Disk -Number $nummer -IsOffline $false }
    if ($schijf.IsReadOnly) { Set-Disk -Number $nummer -IsReadOnly $false }
    if ("$($schijf.PartitionStyle)" -ne 'RAW') { Clear-Disk -Number $nummer -RemoveData -RemoveOEM -Confirm:$false }
    Start-Sleep -Milliseconds 800
    # Een echte USB-stick (verwisselbaar) wordt na Clear-Disk niet 'leeg' (RAW): Windows houdt hem als MBR. Dan is
    # Initialize-Disk fout ('The disk has already been initialized'). Alleen initialiseren als hij echt leeg is.
    $schijf = Get-Disk -Number $nummer
    $stijl = "$($schijf.PartitionStyle)"
    if ($stijl -eq 'RAW') {
        Initialize-Disk -Number $nummer -PartitionStyle MBR
    } elseif ($stijl -ne 'MBR') {
        Set-Disk -Number $nummer -PartitionStyle MBR
    }
    # Wat er nog aan delen staat (dat zou niet moeten), ook weg.
    foreach ($deel in @(Get-Partition -DiskNumber $nummer -ErrorAction SilentlyContinue)) {
        Remove-Partition -DiskNumber $nummer -PartitionNumber $deel.PartitionNumber -Confirm:$false -ErrorAction SilentlyContinue
    }
}

function Get-Letter([int] $nummer, [int] $deel) {
    # Een stationsletter voor een deel, pas NA het formatteren (anders vraagt Windows 'Wil je deze schijf formatteren?').
    $p = Get-Partition -DiskNumber $nummer -PartitionNumber $deel
    if (-not ("$($p.DriveLetter)" -match '^[A-Za-z]$')) {
        Add-PartitionAccessPath -DiskNumber $nummer -PartitionNumber $deel -AssignDriveLetter
    }
    for ($i = 0; $i -lt 40; $i++) {
        $letter = "$((Get-Partition -DiskNumber $nummer -PartitionNumber $deel).DriveLetter)"
        if ($letter -match '^[A-Za-z]$' -and (Test-Path -LiteralPath "$($letter):\")) { return "$($letter):\" }
        Start-Sleep -Milliseconds 250
    }
    throw (T 'Windows gaf de USB-stick geen stationsletter. Haal hem eruit, steek hem er weer in en probeer het opnieuw.' 'Windows did not give the USB stick a drive letter. Unplug it, plug it in again and try again.')
}

function Copy-Backup([string] $van, [string] $naar) {
    # Een backup (de map BugOS-Switch) in zijn geheel kopiëren, met robocopy: die kan lange paden en houdt de datums.
    # /E: ook lege mappen; /R:1 /W:1: niet eindeloos opnieuw proberen bij een bestand dat niet wil. Robocopy geeft 0-7
    # als het gelukt is (8 en hoger: er ging iets mis).
    $null = & robocopy.exe $van $naar /E /COPY:DAT /DCOPY:T /R:1 /W:1 /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) { throw (T "Je backup kopiëren lukte niet (van $van naar $naar)." "Copying your backup failed (from $van to $naar).") }
    # And check it: the same number of files with the same total size. Only then does the copy count.
    $a = Get-Inhoud $van; $b = Get-Inhoud $naar
    if ($a.Aantal -ne $b.Aantal -or $a.Bytes -ne $b.Bytes) {
        throw (T "Je backup kopiëren lukte niet helemaal (van $van naar ${naar}: $($b.Aantal) van de $($a.Aantal) bestanden)." "Copying your backup did not fully work (from $van to ${naar}: $($b.Aantal) of $($a.Aantal) files).")
    }
}

function Get-Inhoud([string] $map) {
    # How many files a folder holds (all subfolders) and how big they are together.
    $aantal = 0; $bytes = 0L
    if (Test-Path -LiteralPath $map) {
        foreach ($f in @(Get-ChildItem -LiteralPath $map -Recurse -File -Force -ErrorAction SilentlyContinue)) { $aantal++; $bytes += $f.Length }
    }
    return [pscustomobject]@{ Aantal = $aantal; Bytes = $bytes }
}

# Where a backup from the stick is kept on this computer while the stick is made. Each time a NEW folder (with the
# date and time), and never one that is already there: an earlier one can be the only full copy (2026-12 review: a
# retry after a failed restore replaced the full copy with the half one from the stick).
$script:BewaarBasis = Join-Path $env:LOCALAPPDATA 'BugOS Switch'

function Get-NieuweBewaarMap {
    return (Join-Path $script:BewaarBasis ('Backup bewaard ' + (Get-Date).ToString('yyyy-MM-dd HH.mm.ss')))
}

function Get-BewaardeBackups {
    # Backups that are still kept on this computer from an earlier time (the stick making went wrong after the
    # wipe, or the backup did not fit back): newest first.
    if (-not (Test-Path -LiteralPath $script:BewaarBasis)) { return @() }
    return @(Get-ChildItem -LiteralPath $script:BewaarBasis -Directory -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like 'Backup bewaard*' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'bugos-switch.json')) } |
        Sort-Object LastWriteTime -Descending)
}

function Write-BugOSStick([string] $iso, [int] $nummer, [scriptblock] $Voortgang, [string] $id = '', [switch] $Test, [string] $Bewaar = '') {
    # BugOS op de stick, zo dat hij in Windows bruikbaar blijft (zie 4b). Met -Bewaar: een backup die al op de stick
    # staat (de map BugOS-Switch), eerst in die map op de computer zetten, en na het schrijven weer terug op de stick.
    # Zo raak je hem niet kwijt als je de stick (opnieuw) maakt nadat je je bestanden er al op had gezet.
    & $Voortgang -1 (T 'Het BugOS-bestand nakijken...' 'Checking the BugOS file...')
    $info = Get-IsoStickInfo $iso
    if (-not $info.Bruikbaar) { throw (T 'Deze BugOS-versie kan nog niet op een stick die bruikbaar blijft. Download de nieuwste BugOS.' 'This BugOS version cannot go on a stick that stays usable yet. Download the newest BugOS.') }
    $kaart = $info.Kaart
    $schijf = Get-Disk -Number $nummer
    Test-StickSchijf $schijf $id -Test:$Test

    # Wat er op het opstartdeel komt: de map EFI (shim, grub, MokManager) en de kernel met zijn initrd.
    $opEfi = @($kaart.Bestanden.Keys | Where-Object { $_ -like 'EFI/*' }) + @('images/pxeboot/vmlinuz', 'images/pxeboot/initrd.img')
    $efiBytes = 0L
    foreach ($n in $opEfi) { $efiBytes += Get-IsoGrootte $kaart $n }
    $efiMB = [int64][math]::Max(256.0, [math]::Ceiling(($efiBytes * 1.15 + 32MB) / 64MB) * 64)
    $squash = Get-IsoGrootte $kaart 'LiveOS/squashfs.img'
    if ($squash + $efiMB * 1MB + 256MB -gt $schijf.Size) { throw (T 'De USB-stick is te klein.' 'The USB stick is too small.') }

    # De backup eerst veilig op de computer, VOOR er iets gewist wordt. Lukt dat niet, dan stopt alles hier en staat de
    # stick er nog precies zo bij als eerst.
    # -Bewaar is either a NEW folder (the stick holds a backup: keep it there meanwhile) or a folder that is already
    # there with a backup in it (kept at an earlier attempt: put that one on the new stick). An existing folder is
    # never written over or emptied.
    $backup = $null
    if ($Bewaar) {
        $opStick = Get-SwitchBackup $nummer
        if ($opStick) {
            if (Test-Path -LiteralPath $Bewaar) { throw (T "Veiligheidsstop: de map $Bewaar bestaat al. Er is niets gewist." "Safety stop: the folder $Bewaar already exists. Nothing was erased.") }
            & $Voortgang -1 (T 'Je backup even op deze computer bewaren...' 'Keeping your backup on this computer for a moment...')
            try { Copy-Backup $opStick $Bewaar }
            catch { throw ((T 'Er is niets gewist. ' 'Nothing was erased. ') + $_.Exception.Message) }
            $backup = $Bewaar
        } elseif (Test-Path -LiteralPath (Join-Path $Bewaar 'bugos-switch.json')) {
            $backup = $Bewaar
        }
    }

    & $Voortgang -1 (T 'USB-stick leegmaken...' 'Erasing USB stick...')
    Clear-Stick $nummer $id -Test:$Test
    $schijf = Get-Disk -Number $nummer
    # The boot part first (active): in the computer's boot menu it is then the first (and 'Partition 1'). Then the
    # big part BUGOS. (Windows before 10 version 1703 showed only the first part of a stick; the Switch needs
    # Windows 10 or 11, which show both.)
    $efi = New-Partition -DiskNumber $nummer -Size ($efiMB * 1MB) -MbrType FAT32 -IsActive
    $data = New-Partition -DiskNumber $nummer -UseMaximumSize
    & $Voortgang -1 (T 'USB-stick klaarmaken...' 'Preparing the USB stick...')
    Format-Volume -Partition $data -FileSystem exFAT -NewFileSystemLabel $script:StickLabel -Confirm:$false | Out-Null
    Format-Volume -Partition $efi -FileSystem FAT32 -NewFileSystemLabel $script:EfiLabel -Confirm:$false | Out-Null
    $dataLetter = Get-Letter $nummer $data.PartitionNumber
    $efiLetter = Get-Letter $nummer $efi.PartitionNumber

    $teller = @{ Klaar = 0L; Totaal = ($squash + $efiBytes); Laatste = [DateTime]::MinValue }
    foreach ($n in $opEfi) {
        Copy-UitIso $kaart $n (Join-Path $efiLetter ($n -replace '/', '\')) $teller $Voortgang
    }
    # grub.cfg: voor de stick (BugOS op BUGOS, de kernel op BUGOS START). Zonder BOM: dat leest grub niet.
    $zonderBom = New-Object System.Text.UTF8Encoding($false)
    foreach ($g in $info.Grub) {
        $tekst = ConvertTo-StickGrub ([System.Text.Encoding]::UTF8.GetString((Read-IsoBytes $kaart $g)))
        [System.IO.File]::WriteAllText((Join-Path $efiLetter ($g -replace '/', '\')), $tekst, $zonderBom)
    }
    Copy-UitIso $kaart 'LiveOS/squashfs.img' (Join-Path $dataLetter 'LiveOS\squashfs.img') $teller $Voortgang
    $uitleg = (T "Dit is je BugOS-stick.`r`n`r`nStart je computer van deze stick om BugOS te proberen of te installeren. Zie je in het opstartmenu twee keuzes voor de stick? Kies dan BUGOS START (of 'Partition 1').`r`nJe kunt er gewoon ook je eigen bestanden op zetten. Laat alleen de map LiveOS staan.`r`n`r`nWil je de stick weer helemaal leeg? Gebruik 'Stick leeg maken' in BugOS Switch.`r`n" "This is your BugOS stick.`r`n`r`nStart your computer from this stick to try or install BugOS. Do you see two choices for the stick in the boot menu? Then choose BUGOS START (or 'Partition 1').`r`nYou can also put your own files on it. Just leave the LiveOS folder alone.`r`n`r`nWant the stick completely empty again? Use 'Empty the stick' in BugOS Switch.`r`n")
    [System.IO.File]::WriteAllText((Join-Path $dataLetter (T 'Over deze BugOS-stick.txt' 'About this BugOS stick.txt')), $uitleg, [System.Text.Encoding]::UTF8)
    # (Hier kwam vroeger BugOS-keuze.json: de keuze uit de oude stap 'Waar komt BugOS?'. Niets in BugOS las die; de keuze
    # maak je nu in het installatieprogramma zelf.)


    & $Voortgang -1 (T 'Afronden...' 'Finishing...')
    # Het opstartdeel verbergen: type EF (EFI). Windows laat zo'n deel niet zien; de computer start er juist van.
    Remove-PartitionAccessPath -DiskNumber $nummer -PartitionNumber $efi.PartitionNumber -AccessPath $efiLetter -ErrorAction SilentlyContinue
    try {
        Set-Partition -DiskNumber $nummer -PartitionNumber $efi.PartitionNumber -MbrType 0xEF
    } catch {
        $opdracht = "select disk $nummer`r`nselect partition $($efi.PartitionNumber)`r`nset id=EF override`r`n"
        $bestand = Join-Path $env:TEMP 'bugos-switch-diskpart.txt'
        [System.IO.File]::WriteAllText($bestand, $opdracht, [System.Text.Encoding]::ASCII)
        $null = & diskpart.exe /s $bestand
        Remove-Item -LiteralPath $bestand -Force -ErrorAction SilentlyContinue
    }
    Update-HostStorageCache -ErrorAction SilentlyContinue

    # Pas nu (de stick is af en het opstartdeel verborgen) de backup terug op de stick. Lukt dat niet (bijv. de stick is toch te vol), dan blijft hij op de computer staan en
    # zeggen we waar: weggooien doen we hem dan nooit.
    if ($backup) {
        & $Voortgang -1 (T 'Je backup terugzetten op de stick...' 'Putting your backup back on the stick...')
        $opStick = Join-Path $dataLetter 'BugOS-Switch'
        try {
            Copy-Backup $Bewaar $opStick
        } catch {
            # A half backup must not stay on the stick: the next time it would look like a real one. The full one is on
            # this computer (checked when it was copied there).
            Remove-Item -LiteralPath $opStick -Recurse -Force -ErrorAction SilentlyContinue
            throw (T "BugOS staat op de stick, maar je backup paste er niet meer bij. Hij staat veilig op deze computer, in $Bewaar. Zet je bestanden opnieuw op de stick in de stap 'Bestanden meenemen' (zet eventueel iets uit), daarna mag die map weg." "BugOS is on the stick, but your backup no longer fit. It is safe on this computer, in $Bewaar. Put your files on the stick again in the step 'Take your files' (untick something if needed); after that, that folder may go.")
        }
        Remove-Item -LiteralPath $Bewaar -Recurse -Force -ErrorAction SilentlyContinue
    }
    & $Voortgang 100 (T 'Klaar.' 'Done.')
    return $dataLetter
}

function Reset-Stick([int] $nummer, [scriptblock] $Voortgang, [string] $id = '', [switch] $Test) {
    # 'Stick weer gewoon maken': alles eraf en één gewone schijf, zoals een nieuwe stick. Tot 32 GB FAT32 (dat lezen ook
    # tv's en autoradio's), groter exFAT.
    $schijf = Get-Disk -Number $nummer
    Test-StickSchijf $schijf $id -Test:$Test
    & $Voortgang -1 (T 'USB-stick leegmaken...' 'Erasing USB stick...')
    Clear-Stick $nummer $id -Test:$Test
    $deel = New-Partition -DiskNumber $nummer -UseMaximumSize
    $soort = if ($schijf.Size -le 32GB) { 'FAT32' } else { 'exFAT' }
    & $Voortgang -1 (T 'USB-stick klaarmaken...' 'Preparing the USB stick...')
    Format-Volume -Partition $deel -FileSystem $soort -NewFileSystemLabel 'USB-STICK' -Confirm:$false | Out-Null
    $letter = Get-Letter $nummer $deel.PartitionNumber
    Update-HostStorageCache -ErrorAction SilentlyContinue
    & $Voortgang 100 (T 'Klaar.' 'Done.')
    return $letter
}

# ========================================================== DOWNLOADEN ==

$script:Repo = '253UgurSahin/BugOS'

function Test-NieuweNvidia([string] $gpu) {
    # Het Nvidia-stuurprogramma van BugOS (de 'open' versie) werkt alleen met GTX 16, RTX, MX 450 en nieuwer, en de
    # zakelijke T- en A-kaarten van die tijd. Oudere GeForce-kaarten (GTX 10, 9, 7, GT 710/1030, MX 110-350) niet (U396).
    # Per kaart kijken: een Intel Arc A770 naast een oude GTX 1060 is geen nieuwe Nvidia (U408).
    foreach ($naam in ($gpu -split ',\s*')) {
        if ($naam -notmatch 'NVIDIA') { continue }
        if ($naam -match 'RTX' -or $naam -match 'GTX\s*16\d\d' -or $naam -match 'MX\s*(4[5-9]\d|[5-9]\d\d)' -or
            $naam -match '\bT(400|500|550|600|1000|1200|2000)\b' -or $naam -match '\bA\d{3,4}\b') { return $true }
    }
    return $false
}

function Get-IsoSoort {
    $gpu = (Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ', '
    if (Test-NieuweNvidia $gpu) { 'nvidia' } else { 'main' }
}

function Get-IsoInfo([string] $soort) {
    # Zoek de nieuwste ISO-release van deze soort (tag: iso-<soort>-<datum>-<nr>).
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $releases = Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/$($script:Repo)/releases?per_page=50" -Headers @{ 'User-Agent' = 'BugOS-Switch' }
    $rel = $releases | Where-Object { $_.tag_name -like "iso-$soort-*" } | Sort-Object { [datetime]$_.published_at } -Descending | Select-Object -First 1
    if (-not $rel) { return $null }
    $jsonAsset = $rel.assets | Where-Object { $_.name -eq 'bugos-iso.json' } | Select-Object -First 1
    if (-not $jsonAsset) { return $null }
    $info = Invoke-RestMethod -UseBasicParsing -Uri $jsonAsset.browser_download_url -Headers @{ 'User-Agent' = 'BugOS-Switch' }
    $urls = @{}
    foreach ($a in $rel.assets) { $urls[$a.name] = $a.browser_download_url }
    [pscustomobject]@{ Info = $info; Urls = $urls; Versie = $rel.name }
}

function Save-BugOSIso([object] $gevonden, [string] $map, [scriptblock] $Voortgang) {
    Add-Type -AssemblyName System.Net.Http
    $info = $gevonden.Info
    $doel = Join-Path $map $info.naam
    $totaal = [int64](($info.delen | Measure-Object grootte -Sum).Sum)
    $vrij = (Get-PSDrive (Split-Path $map -Qualifier).TrimEnd(':')).Free
    # Een half bestand van een eerdere poging wordt overschreven: die ruimte telt mee (U287).
    if (Test-Path -LiteralPath $doel) { $vrij += (Get-Item -LiteralPath $doel).Length }
    if ($vrij -lt $totaal + 1GB) { throw (T "Te weinig ruimte: er is $([math]::Round($totaal / 1GB, 1)) GB nodig." "Not enough space: $([math]::Round($totaal / 1GB, 1)) GB is needed.") }

    $client = New-Object System.Net.Http.HttpClient
    $client.Timeout = [TimeSpan]::FromHours(6)
    $client.DefaultRequestHeaders.UserAgent.ParseAdd('BugOS-Switch')
    $uit = [System.IO.File]::Create($doel)
    $buffer = New-Object byte[] (1MB)
    $klaar = 0L
    $laatste = [DateTime]::MinValue
    $gelukt = $false
    try {
        foreach ($deel in $info.delen) {
            # Alle stukjes worden direct achter elkaar in één bestand geschreven.
            $antwoord = $client.GetAsync($gevonden.Urls[$deel.bestand], [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).Result
            [void]$antwoord.EnsureSuccessStatusCode()
            $stroom = $antwoord.Content.ReadAsStreamAsync().Result
            try {
                while (($n = $stroom.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    $uit.Write($buffer, 0, $n)
                    $klaar += $n
                    if (([DateTime]::Now - $laatste).TotalMilliseconds -gt 300) {
                        $laatste = [DateTime]::Now
                        & $Voortgang ([int](100 * $klaar / $totaal)) (T "Downloaden: $([math]::Round($klaar / 1GB, 1)) van $([math]::Round($totaal / 1GB, 1)) GB" "Downloading: $([math]::Round($klaar / 1GB, 1)) of $([math]::Round($totaal / 1GB, 1)) GB")
                    }
                }
            } finally { $stroom.Dispose() }
        }
        $gelukt = $true
    } catch {
        # Een halve download is niets waard: weg ermee, en een gewone uitleg in plaats van een .NET-fout (U287).
        # Met de echte reden erachter (bijv. 'schijf vol', of GitHub weigert even): 'opnieuw proberen' helpt niet altijd (U298).
        $reden = if ($_.Exception.InnerException) { $_.Exception.InnerException.Message } else { $_.Exception.Message }
        throw ((T 'Het downloaden is gestopt. Is de verbinding weggevallen, of is de schijf vol? Probeer het opnieuw.' 'The download stopped. Did the connection drop, or is the disk full? Please try again.') + "`n`n($reden)")
    } finally {
        $uit.Dispose()
        $client.Dispose()
        if (-not $gelukt) { Remove-Item -LiteralPath $doel -Force -ErrorAction SilentlyContinue }
    }

    & $Voortgang -1 (T 'Controleren of alles goed is overgekomen...' 'Checking that everything arrived correctly...')
    $hash = (Get-FileHash -LiteralPath $doel -Algorithm SHA256).Hash
    if ($hash -ne $info.sha256.ToUpper()) {
        Remove-Item -LiteralPath $doel -Force
        throw (T 'Het bestand is beschadigd overgekomen. Probeer het opnieuw.' 'The file arrived damaged. Please try again.')
    }
    return $doel
}

# ============================================================= HUISSTIJL ==
# Kleuren, letters en plaatjes van BugOS, zodat dit venster eruitziet als de
# rest van BugOS. We schalen alles zelf, zodat het scherp blijft op schermen
# die op 125% of 150% staan (anders rekt Windows het venster wazig op).

try {
    Add-Type -Namespace BugOS -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();' -ErrorAction Stop
    [void][BugOS.Dpi]::SetProcessDPIAware()
} catch { Write-Verbose 'Scherp schalen lukt hier niet; het venster wordt dan iets waziger.' }
# De boom in het info-scherm in de stijl van de Verkenner (pijltjes en zachte kleuren in plaats van plus-hokjes).
try {
    Add-Type -Namespace BugOS -Name Thema -MemberDefinition '[DllImport("uxtheme.dll", CharSet = CharSet.Unicode)] public static extern int SetWindowTheme(IntPtr hWnd, string app, string id);' -ErrorAction Stop
} catch { Write-Verbose 'Geen Verkenner-stijl voor de boom.' }

$script:Schaal = 1.0
try {
    $scherm = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero)
    $script:Schaal = [math]::Max(1.0, $scherm.DpiX / 96.0)
    $scherm.Dispose()
} catch { $script:Schaal = 1.0 }

function Px([double] $v) { [int][math]::Round($v * $script:Schaal) }
function Fx([double] $v) { [single]($v * $script:Schaal) }
function Punt([double] $x, [double] $y) { New-Object System.Drawing.PointF((Fx $x), (Fx $y)) }
function Plaats($c, [double] $x, [double] $y, [double] $b, [double] $h) { $c.SetBounds((Px $x), (Px $y), (Px $b), (Px $h)) }
function Kleur([string] $hex) { [System.Drawing.ColorTranslator]::FromHtml($hex) }

$Rood = Kleur '#DE2F3E'
$RoodBoven = Kleur '#C82434'
$RoodDruk = Kleur '#A8153A'
$RoodUit = Kleur '#F0A2A9'
$RoodZacht = Kleur '#FDE9E9'
$RoodTekst = Kleur '#C1222F'
$Koraal = Kleur '#FF5C50'
$Inkt = Kleur '#16171C'
$Grijs = Kleur '#5D6270'
$Grijs3 = Kleur '#6B7080'
$Lijn = Kleur '#E6E2E2'
$RandSterk = Kleur '#D5D0D0'
$KnopVlak = Kleur '#F1EEEE'
$KnopBoven = Kleur '#E8E4E4'
$Wit = [System.Drawing.Color]::White
# The December 2026 look (docs/BRAND.md, 'One system, one look'): the page has the window colour, content sits on
# white cards with a hairline, and only what needs attention gets colour, on a soft tile.
$Achter = Kleur '#F6F5F5'
$KaartVlak = $Wit
$KaartBoven = Kleur '#FBF9F9'
$Goed = Kleur '#0E7A48'
$GoedZacht = Kleur '#E3F5EC'
$LetOp = Kleur '#8F5600'
$LetOpZacht = Kleur '#FFF3DC'
$Fout = Kleur '#C8213A'
$FoutZacht = Kleur '#FDE8EA'

# Letters in beeldpunten, zelf geschaald (zie boven).
function Letter([double] $pt, [switch] $Vet) {
    $naam = if ($Vet) { 'Segoe UI Semibold' } else { 'Segoe UI' }
    New-Object System.Drawing.Font($naam, [single]($pt * 96.0 / 72.0 * $script:Schaal), [System.Drawing.GraphicsUnit]::Pixel)
}

function Maak-Letters {
    $script:LetterGewoon = Letter 11
    $script:LetterVet = Letter 11 -Vet
    $script:LetterKlein = Letter 10
    $script:LetterKnop = Letter 10.5 -Vet
    $script:LetterStap = Letter 10.5
    $script:LetterStapNu = Letter 10.5 -Vet
    $script:LetterNoot = Letter 9
    $script:LetterOog = Letter 9 -Vet
    $script:LetterKop = Letter 20 -Vet
    $script:LetterTitel = Letter 14 -Vet
}

function Lees-Beeld([string] $tekst) {
    $bytes = [Convert]::FromBase64String(($tekst -replace '\s', ''))
    [System.Drawing.Image]::FromStream((New-Object System.IO.MemoryStream(, $bytes)))
}

function Zet-Dubbel($c) {
    # Niet knipperen bij het tekenen.
    try { $c.GetType().GetProperty('DoubleBuffered', [System.Reflection.BindingFlags]'NonPublic, Instance').SetValue($c, $true, $null) } catch { Write-Verbose 'Geen dubbele buffer.' }
}

function Rond-Pad([double] $x, [double] $y, [double] $b, [double] $h, [double] $straal) {
    $pad = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = [single]($straal * 2)
    $pad.AddArc([single]$x, [single]$y, $d, $d, [single]180, [single]90)
    $pad.AddArc([single]($x + $b - $d), [single]$y, $d, $d, [single]270, [single]90)
    $pad.AddArc([single]($x + $b - $d), [single]($y + $h - $d), $d, $d, [single]0, [single]90)
    $pad.AddArc([single]$x, [single]($y + $h - $d), $d, $d, [single]90, [single]90)
    $pad.CloseFigure()
    $pad
}

function Nieuwe-Pen($kleur, [double] $dikte) {
    $pen = New-Object System.Drawing.Pen($kleur, (Fx $dikte))
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    $pen
}

function Teken-KaartVorm($g, [double] $b, [double] $h, [double] $straal = 12, $vul = $null, $rand = $null) {
    # A white card with a hairline (BRAND.md: cards 12, fields and rows 8), in device pixels.
    if (-not $vul) { $vul = $KaartVlak }
    if (-not $rand) { $rand = $Lijn }
    $vorm = Rond-Pad 0.5 0.5 ($b - 1) ($h - 1) (Fx $straal)
    $kwast = New-Object System.Drawing.SolidBrush($vul)
    $g.FillPath($kwast, $vorm)
    $pen = New-Object System.Drawing.Pen($rand, [single][math]::Max(1.0, $script:Schaal))
    $g.DrawPath($pen, $vorm)
    $kwast.Dispose(); $pen.Dispose(); $vorm.Dispose()
}

function Toont-Focus($c) {
    # Alleen een focusrand als iemand met het toetsenbord werkt (net als Windows zelf).
    try { [bool]$c.GetType().GetProperty('ShowFocusCues', [System.Reflection.BindingFlags]'NonPublic, Instance').GetValue($c, $null) } catch { $false }
}

# --- knoppen: rond, rood (hoofd) of lichtgrijs (gewoon) ------------------------
function Nieuw-Knop([string] $tekst, [double] $x, [double] $y, [double] $b = 240, [string] $soort = 'gewoon', $ouder = $null) {
    if (-not $ouder) { $ouder = $vlak }
    $k = New-Object System.Windows.Forms.Button
    Plaats $k $x $y $b 42
    $k.Text = $tekst
    $k.Font = $script:LetterKnop
    $k.FlatStyle = 'Flat'
    $k.FlatAppearance.BorderSize = 0
    $k.Cursor = [System.Windows.Forms.Cursors]::Hand
    $k.Tag = @{ Soort = $soort; Boven = $false; Druk = $false }
    $k.Add_MouseEnter({ $this.Tag.Boven = $true; $this.Invalidate() })
    $k.Add_MouseLeave({ $this.Tag.Boven = $false; $this.Tag.Druk = $false; $this.Invalidate() })
    $k.Add_MouseDown({ $this.Tag.Druk = $true; $this.Invalidate() })
    $k.Add_MouseUp({ $this.Tag.Druk = $false; $this.Invalidate() })
    $k.Add_Paint({ param($s, $e) Teken-Knop $s $e })
    $ouder.Controls.Add($k)
    return $k
}

function Teken-Knop($k, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear($k.Parent.BackColor)
    # Pills (BRAND.md). 'hoofd': the one red button. 'gewoon': white with a border. 'stil': only text (Back), a calm
    # grey when you point at it.
    $soort = $k.Tag.Soort
    $hoofd = $soort -eq 'hoofd'
    $stil = $soort -eq 'stil'
    $rand = $null
    if (-not $k.Enabled) {
        $vul = if ($hoofd) { $RoodUit } elseif ($stil) { $null } else { $KnopVlak }
        $tekstKleur = if ($hoofd) { $Wit } else { Kleur '#A3A7B1' }
    } elseif ($k.Tag.Druk) {
        $vul = if ($hoofd) { $RoodDruk } else { $KnopBoven }
        $tekstKleur = if ($hoofd) { $Wit } else { $Inkt }
    } elseif ($k.Tag.Boven) {
        $vul = if ($hoofd) { $RoodBoven } else { $KnopVlak }
        $tekstKleur = if ($hoofd) { $Wit } else { $Inkt }
        if (-not $hoofd -and -not $stil) { $rand = $RandSterk }
    } else {
        $vul = if ($hoofd) { $Rood } elseif ($stil) { $null } else { $Wit }
        $tekstKleur = if ($hoofd) { $Wit } else { $Inkt }
        if (-not $hoofd -and -not $stil) { $rand = $RandSterk }
    }
    $hoog = $k.Height - 1
    $pad = Rond-Pad 0.5 0.5 ($k.Width - 1) $hoog ($hoog / 2)
    if ($vul) {
        $kwast = New-Object System.Drawing.SolidBrush($vul)
        $g.FillPath($kwast, $pad)
        $kwast.Dispose()
    }
    if ($rand) {
        $pen = New-Object System.Drawing.Pen($rand, [single][math]::Max(1.0, $script:Schaal))
        $g.DrawPath($pen, $pad)
        $pen.Dispose()
    }
    $pad.Dispose()
    if ($k.Focused -and (Toont-Focus $k)) {
        # Keyboard focus: a 2 px red ring (BRAND.md).
        $pen = New-Object System.Drawing.Pen($Rood, (Fx 2))
        $ring = Rond-Pad (Fx 1) (Fx 1) ($k.Width - (Fx 2) - 1) ($k.Height - (Fx 2) - 1) (($k.Height - (Fx 2)) / 2)
        $g.DrawPath($pen, $ring)
        $pen.Dispose(); $ring.Dispose()
    }
    $vlag = [System.Windows.Forms.TextFormatFlags]'HorizontalCenter, VerticalCenter, SingleLine, EndEllipsis'
    [System.Windows.Forms.TextRenderer]::DrawText($g, $k.Text, $k.Font, $k.ClientRectangle, $tekstKleur, $vlag)
}

# --- voortgangsbalk: rond, met een rood verloop ---------------------------------
function Nieuw-Balk([double] $x, [double] $y, [double] $b, $ouder) {
    $balk = New-Object System.Windows.Forms.Panel
    Plaats $balk $x $y $b 12
    # Bezig: geen procent bekend (bijv. 'kijken wat er mee gaat'): dan schuift er een stukje heen en weer (Fase 0..1).
    $balk.Tag = @{ Waarde = 0.0; Bezig = $false; Fase = 0.0 }
    Zet-Dubbel $balk
    $balk.Add_Paint({ param($s, $e) Teken-Balk $s $e })
    $ouder.Controls.Add($balk)
    return $balk
}

function Zet-Balk($balk, [double] $waarde) {
    $balk.Tag.Waarde = [math]::Max(0.0, [math]::Min(100.0, $waarde))
    $balk.Invalidate()
    $balk.Update()
}

function Teken-Balk($balk, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear($balk.Parent.BackColor)
    $b = $balk.Width - 1; $h = $balk.Height - 1
    $spoor = Rond-Pad 0 0 $b $h ($h / 2)
    $kwast = New-Object System.Drawing.SolidBrush($Lijn)
    $g.FillPath($kwast, $spoor)
    $kwast.Dispose(); $spoor.Dispose()
    if ($balk.Tag.Bezig) {
        # Een stukje van een kwart dat van links naar rechts loopt: er gebeurt iets, ook al weten we niet hoeveel.
        $stuk = [math]::Max($h * 3, $b * 0.25)
        $x = ($b + $stuk) * $balk.Tag.Fase - $stuk
        $links = [math]::Max(0.0, $x); $rechts = [math]::Min([double]$b, $x + $stuk)
        if ($rechts - $links -ge $h) {
            $vak = New-Object System.Drawing.RectangleF([single]$links, 0, [single]($rechts - $links), [single]$h)
            $verloop = New-Object System.Drawing.Drawing2D.LinearGradientBrush($vak, $Koraal, $Rood, [single]0)
            $deel = Rond-Pad $links 0 ($rechts - $links) $h ($h / 2)
            $g.FillPath($verloop, $deel)
            $verloop.Dispose(); $deel.Dispose()
        }
        return
    }
    $vol = $b * $balk.Tag.Waarde / 100.0
    if ($vol -ge $h) {
        $vak = New-Object System.Drawing.RectangleF(0, 0, [single]$vol, [single]$h)
        $verloop = New-Object System.Drawing.Drawing2D.LinearGradientBrush($vak, $Koraal, $Rood, [single]0)
        $stuk = Rond-Pad 0 0 $vol $h ($h / 2)
        $g.FillPath($verloop, $stuk)
        $verloop.Dispose(); $stuk.Dispose()
    }
}

# --- plaatjes (in het script zelf, zodat één bestand genoeg is) ----------------
$script:IcoonBeeld = Lees-Beeld @'
iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAML0lEQVR4nNxba2wc1RX+ZnZ2du3dtdePOCRNosSUhtAKhxAc07SF
IhGaUgi0paVSC43oQwV+UGgpqlqoCmnVxx9aFVRQKwStRKlaARIPEUBCQBNSIAGHhyAptnGc+BHbu/Z6d2dn5vbced6ZXT+yXiPb
116fPffcxznnnnvOuXfGCuZQzj//kmZNy30BMruYMWySZXmVaRqt9L2e0R9JkhCGbvko6MTPlCRLwzBxgsF8W0bkGVlW9x448NzJ
2WSTZiJu3Lg9lWqU9xh66Qcmg2KaJvhHZMYbaBHgvJAyINN3ORLRZQV/ypw0bj9y5JXsNCJOqwCpo2PbbkWN/lrTim2GYVIVCzV3
8TBcPPRIRIGqRgdLunnrmwf3PeQ0CpQIKpRzz9t+GwO7u1goJC0l8z+SAyRhMrti0dIZWauuG0lFka/42Jr1k8cH+vbNrICrrops
qU8/qJdKN2slXRLGtoeUnD3JB0dg7kVNNw1Dovoda9eubzm+vesZvP02q6iAcxPNN5dK2o90XUdl81q60CQnRj/b1k7ks6IleJum
o6PzElLZk0VNk6WwdS0jSD6BNob8pe6D+5/yFLB+/YXxpuZib76Qb8Mid2y1oNfVxU8MD6K9v39fXubVrW36LbTylvBuaLGhi7MQ
vrTpmqadtnJV5HreTqYKuVjUbjQMQ+js6C8wGJYNnSIDDF27hXBJ2ry1a7uu6S9pWgnSDJvHy8CWCT2qRBCPRT+jwGS7eKLjaswP
JdPAGtCLxQIMQwe3Ol5PWRsUSlqiauwjmZ9DHhU0ne1STMa6rPQWTvw0HY25OAvh86BTPMbk5ISVTgdKqYQiV0Qhj0R9AhEluiDz
i3TDNBCVlC6ZKlcyhyHmb56a43zVM5lMufBC4QrKTmShFQoLzo/1nUkrZZp0JaSQo6gxbjLDmvT+++5B95uvYfPmjjLht2zZjMPd
r+P+P99jtedbZKH4cXGTmaQAxho9IkJes0Z4bjJHR+ou7Np1Gdra2lBfX1+mgFQyhRUrVlhtOs/biqmp/ILx4+JkjY2RFW2rfhE+
4tYS8rSam//x4ydQokhz552/wsFDb1gntWg0SjBiOcG+D/vx7N7nMDAwgEcfe5zaauSpo9YYC8EXh4qiQDrrU1sYJQZYqKIVi6DD
FRQSln9Or4thfSyK5oiMw/kixWOGMxUV47QIvWT2vSXNau/2UWMxLFRRVRWKuDcWQtMyxdv2ZAJfbkpgZzqJdjXqhaQ7Bk6iOGXi
tlSTFZa4d36PFPC8lsfThRyGSCELxZcrtxLOmGqJpyjG3LCqDVe3NkCtmKbaK2EJ79DPiETx8XgU18SS+EdhEg/TJ7dA/HEou0gg
VMwTj9Isu1sbsXfTOlwzjfCW0EzAmY2bTjve51vxFB5qaMNlaj0iNeRPxBVRMwhpqiqcPt9va8b1p6UheXOJwopMmAHcFJXh1DdJ
EdxU14i0JOOhfNZPa2vEr2xnSMFQUS2ejEi4t30VbjitCXbEcTKvkPDMkt2tN208JLzJ7JFd/FraEnclWlAnoWb88iJ7R0YJwt6s
Dv9GcwMubEj4wgl721sA5iiFC2mJLttKYb6lmKLFeFDCNiWGy6PJmvHr+ADTZw72ini4FMJnoF9Mgt+0uqXMzF1hyyzBVYJlAVJQ
CdbKQ/AJtiXwr99WkziXFHGq/E1HlwPMhjOnMJyGniRvf/uaFeV73gwpIVzvuQJ/ZVhAOQ4U+svU7pZYmpzk3Pmbia7A0xQLHaPn
jl/blkZrJBISFnjg+AgeGT6Jo4UizojHsXtlK65sSYeYQEDYxybG8O9cBkdLRaynBOmKRBpX0se0HJdtCc3kEK+IJvBIabIqfiUp
4ANm0NhcIH2upr0fFv7FsSzu6D2Gt6YKKFB9N+X2N3/wIQ5NTDnbQfKkd4U/XJjCnvFBvFMqQKOVeU8v4reZQeynXEBsx+fdpSQQ
OMVWAe0oICCiw5or3lEfRyvl1OG9/lJ2ApXKa7kcfHMXHCLBV4v5in26tUJoW0hoorU7MxLDfPmX55tJXZpOlTs8wo9OVT5f9Bc1
wRcEV/CDUrFinwFds0Oio1zXErrkWA0yQfHmBL4XDnaanr6R0lYxo3MtYAcpplLZlqhHIBpYY9pp8efiyYp9zonWh7adrYQzI+qs
/M1GD/gATANnorfHVGFF/cG/uqIZncnguf/ihhQpJu2394ax/fMFpIDzY8E+W9Q67Kxr8KYVk6MVNvvV80+jTX8aFCyj4mmKfhrJ
87dw7++sSEDTpIyHP3E69mdtB0YP59CZSgZDotOOOZDb5++a1uCN4hR0Z7wOUgAv7mlR5LeFnuzxcdk0/M3GPy/eWQBScG/MBV+l
KL5CWYjuwG2phNWAeRbim3F4hXiOwr+dTUK7TSzhBUuB0JWvfyudFYb4lVuV12LyfK6VjtGlhZ/hoUwYb1uw4IqLaa4J07Mg5vRn
TFCq5/jgtxPmm+TCV8k/L5XzgDlmVFl6wlI0WSA+20wHlWEzL4XMn5uh6dPDZwZXGUDggCSOWzQYcmBV829bQCUzYbOYkUDnSpAw
w0oTlMq2h1RmOWEhfYtASAi//RgzMF/+ZVcj1R4pD+Tyob0tlWncO90FTomA+4RADG3i5Yg4DnO2ARPGe8fUTpnfMK4EHJGQLM8V
f5Yyvp0Ntnd3c3V38AdGRvHI6CjGyEo+n0phz+pVfrQQMkcmzM/x308O4T/FSYoyCnaqKXylLh2g8wk42G9MnTK/ARw1OAu8MJGj
Z2xGYCU51Oh5490nhvA+ZX4j9MTnn+PjeH1qKuALEFYCwcN0DniimMUY2UePoeHB/CiNZcDdNpYFkOmUyNEcMApV8+3CgA+oJq2c
JOb+lZmwmWO+EvZNTpKHDj4G49YS8BHWOCbEo/BLWvAMwZ3cIb0QiBK87NVz9DyRYb78u6lUQDOniv9haMRShDh4Fz3kdI/Ibvli
qgFljhL+3uf1F6nBFJrfBZ4diQvzScjRg82/69mq+UXQAhAgVgPHSPg9J4Z9oeg3Soz/ZvVqUkQdNtADjp/RY69NsXhgmwi8eCvc
Lqu4sa4Fa2QFm5U4bq1rs8byHCSNf48+jkw4/lcJlbJKaZZO09AfzWbRQZceX0s32kLRZ3sige1kCQEl27+2L4BgAW49TXB5rBGX
q41eGPSuzOnP48YEXtBzp8xfZToEHwD4Kyjip0DfMzSEt/IFgKE8lIUzQJEpUUgB+j7F3h5HySn+VRurmr9KdLnaHLoSXiL43WP9
5O3zAWHLDkBOPcxgfz8JQln7g2YBP9cGYdSQX98HhMxiPvgYhb/dA/14ODOOSklRIFrADmn2rXBQaD9SMjxJZn97YRgTjlXUkl/v
2aD9eqlwhJwHrlFou2tkGHtzk/hhugVnqTF/cjfnZ54BwA2BcM3eMdD3jSL+UhpHN61+2RG3RvyG7gOCZuI9RZWqo7+Sz+PrUx9i
RyKJq5MN2BqvdzJG+Bkj4FmGq6RDJPDTpSxeJjif+Wel85/1G84o5AuFmGSx4zDjaKrWeJMcwY66BNZGFaTp+1NkIUWd4QK64c2S
1fSZJbxMHn4CJj4KfuLxeEba0L6xN5/Pr/M1BOHmZHnjiUTiPR4GT3iaCTssNl390qdzJZimMSibpvmGLLve2oXhSwa27OiSfbJ8
V5Yi8qOSJM+iueWH8/8tAskub1i3+nmygIxHRMhclilOBpA9a+Ppz0V6enr0pubWFiJ82uT/HOXGpmUM7feSo3989b+vPGXZ/kTm
5J1RJToiasp2lyF8mdDVWHQ4NzH2S45bChgdHc2aRukaVVVNKTSIiIfv1pYiPRaLmaZufHNkZMS6efFuLLLZzJHmphaDMrSLeAc3
VIjQDaTTvne3yOnWi5eK8uO+vv/9zZU7cGWTyYy92NLato5C4zkzvdW9FAt/LVaNqvf39R39qVgvhxv29hy5jhr+hLaDZTcstLeW
GuQWQWbPaN/fRMJ/Lyxvxf8cJUt4OZlMd1PHz9JAqaVqDXzV6+rivYZuXnesv+eBSm2k2QbZsOET39FK2o26rndwrRqGfxc333d1
aw15csO/W2+gy/IhNa7e23P0/ftmkm9WBTjCSp2dnSuHhsYupe9bqeaThmlsogvKViyCQoncSCSivEu8HZYl+dVEW9MTbx04MEjK
YLP1/T8AAAD//0K7iroAAAAGSURBVAMAs93G3Vk28tgAAAAASUVORK5CYII=
'@

$script:LogoBeeld = Lees-Beeld @'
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
SUVORK5CYII=
'@

$script:ZijBeeld = Lees-Beeld @'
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
j3Mlr1LRzZtXBKO341CTXdqTsfrsvqz09jOX7OUcuBtxMlrZLlXov7Z07DLO7r1PEw68U/1mtZitZqtZitYi2bLbI9H7L4Xs+HW4
uS710uWP/Vf3meZmpWWquCzlJpJebPf0YeOEwNWGhtXBR9X1Kct1NNPB4+2dz/Slhitka7XoYbXuYx6GbLdLc590tzXdLQtwfA/8
lx+jDNZ1p89n/Vav7L5l96m3JlLldR7D2fwHuHAKoyjlbb+LZ6vZfJZG2x6Gizr0Mtr0OLe7uvS6zGSRltZhukarZas590i0YZMt
0j3fsXwn3ThT4jbDK7Eru5/lr6frv+h5Hg3DZcX47Tg8n2bfNY10gt/4+Z9XUIwgoxSUUskl0Rjz56nWL+Px7vaqNFWhrWQuRyWu
6YlSFNDZleXJFLW0x0/KNj30PT4erscDVV/jBZnnKa+2xtVW/NNJ/qeom/I+uzflniY/OTPYZbH5mmwyWMrG+TNYzdwCrnx9t7Wk
IZL1f9I59jO7wGrs+FSte9k2/ktP5GV1E+Lj25Z/jfPZmS1mq1mO1ozj1Mma1mK1vVmqxlcDR71xfD09HNN+i1f7Ftua49spjPt6
vB0e68Moo6xgs/Xd/UrY+pqseepktZz7e9cZjNRjte5iuehrtZhueheOXNs9n8N7z7QVyks4Up2v5aL6nsbGcX2Uw3Jw6/Fta2z5
V6R/t/Q7Fr0MOS7yen4fH04pf37ZLpGG5mu56mC5+ZETmx3y3PU+xmC5MFiOITT5rZdnDP8AxW/1/Y8lYpTmoRWcpPJLxZ9OwWEj
geF0YOP/AKoKLfi+v1zM+bLWOkeNh2z7foWPQx2s1Wsw3M546s2S576nPulua7pbisDgp8T4xh8DXnnbNJvwju3+mZfenPlu3T2v
sRwt4bg8uIWR/FxTzj5QW36vN/oenaZeuqFNMKqoqMIRUYxXRLRA0efll2u3o8fH1xkKaFSzHyQmS1M7W+OJLQZMZk8iOVlGun5Z
4RX2nFlLpCLl9vud2xnN4FWn7xc14QT+p0p75n1+Xy/LPHx1x/8ArNZ4GOxmqx7syWZaiGbLa9Gz12Eq7DhuHq6xgs/Xdnlaqu3x
1NK155pfU9lZvoVzvxHX4GP/AGyZbXoY7Wa7WYbWVjrzZbWdH2ap5+JXXvauGS9W/wCEzmW7HpPZujk4RO5722N5+S0/kjO/ieJh
25p/nt0LHuY7Xqa7TFa9zKPWzY7XqzBc3r1Nlr3KcPw/vnG8Nh2s4ysTl6LV/sXnqbclxuVmMe1wGG9z4Ph8NlrGC5vV6v6sra9z
Za9zFd1OTe3vXGYySfTFc2mc659Ddc/A5173Lxycjb7NYP332npbjnChO6Xy2+rR9Bs6nnfYnCcnDcTjpLvWz7OL/wBY/wBv6Hob
Tl5ct5OrxsOvHv8AbHa9DBczbczn3PcrDNhueuZ6v2B4bzTxPFbI7fg1N/rJ/sjyNrbeUU228kvFn1zg3DlwvgOFwX5oQXO/GT1b
/VmfPlrHX7PHw7Z7/TW4lJLIa1oUkjitejMSJLQU0x010Kcpna3xxLyYZDOUOXIjadPzLwavk4RGX+cpS+32NFngWwlfY8Mor2ar
WZWw+w+9vy7HHrhIyW/MyWmuwx2loyzaOCV9pxyDy0rjKf0y+56Wzqcf2bqztxN2WyjBfv8Awdie2plnfb0/Dx1xb/bJa9zFabLf
MxW7CLZsdzyzPa4Cl4bg+Gpy1Vaz9Xr9zx9VPvGPpo6zmo/qz3diS0W3QpyX4jr/AOOw/wC2THbpoYbjdd1MFuzKR2ZxhuZ1PZPD
uzi12Ja0qryXrJ/wmcq96M9T7J4fs+CWX5a22v8ARafyOS6wR4nH25p/nt1bTDczdat2YLjmj1eRgv6nMve7OjdsU4XhPfvaHB4V
rOM7E5ei1f0Rfeptx5423UfQOF4P3DgOFwuWThWub/s9X9WWtzNlmufQx27M4d7u3p3HU1GC97nOvbyZ0Lupzb9S8c2cbPZbAf8A
Ie1mHjKOddL7afpHZfrkfVWvM8l7AYDk4fiuIzjrbNVwf+sd/q/oewa8ji58t5OvxsNY7/ZTQuWiHS2EzRha68cSGs2RkMyDIptt
ovLUnl0L5eQZEbTp/9k=
'@

# ==================================================== beheerder-taken =====
# Het programma start zichzelf opnieuw als beheerder voor de USB-stick (maken en weer leeg maken).

# Windows en BugOS naast elkaar: Windows houdt de klok van de pc in de lokale tijd, BugOS (zoals Linux) in UTC. Dan loopt
# na elke wissel de klok aan een kant 1 of 2 uur verkeerd. Windows ook UTC laten gebruiken (U446). Bij het maken van de
# USB-stick: die stap doet iedereen (hij is verplicht), ook wie BugOS later naast Windows of op een tweede schijf zet
# (U453). Vroeger ook bij 'Ruimte maken', maar die stap is weg (het installatieprogramma maakt nu zelf ruimte).
# Onschuldig als Windows later alleen draait (Windows 10/11 kunnen dit gewoon).
function Set-KlokUtc {
    try { Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\TimeZoneInformation' -Name 'RealTimeIsUniversal' -Value 1 -Type DWord -ErrorAction Stop } catch { Write-Verbose 'Klok niet op UTC gezet.' }
    # Windows 'Snel opstarten' uit: dan laat 'Afsluiten' de Windows-schijf half in slaap achter. BugOS opent die schijf, en
    # wat je daar neerzet, kan bij de volgende Windows-start verdwijnen of de schijf beschadigen (U535).
    try { Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' -Name 'HiberbootEnabled' -Value 0 -Type DWord -ErrorAction Stop } catch { Write-Verbose 'Snel opstarten niet uitgezet.' }
}

function Schrijf-Voortgang([string] $pad, [hashtable] $staat) {
    # Voortgang voor het hoofdvenster: eerst een tijdelijk bestand, dan in één keer op zijn plek (nooit half te lezen).
    if (-not $pad) { return }
    try {
        [System.IO.File]::WriteAllText("$pad.tmp", ($staat | ConvertTo-Json -Compress), [System.Text.Encoding]::UTF8)
        Move-Item -LiteralPath "$pad.tmp" -Destination $pad -Force
    } catch { Write-Verbose 'Voortgang niet geschreven.' }
}

if ($Taak -in 'Usb', 'Herstel') {
    # Een beheerder-taak draait onzichtbaar; het hoofdvenster laat de voortgang zien (uit $VoortgangBestand).
    $script:LaatsteMelding = [DateTime]::MinValue
    $script:LaatsteStap = ''
    $melden = {
        param($p, $t)
        if ($t) { $script:LaatsteStap = $t }
        if (([DateTime]::Now - $script:LaatsteMelding).TotalMilliseconds -ge 200 -or $p -ge 100) {
            $script:LaatsteMelding = [DateTime]::Now
            Schrijf-Voortgang $VoortgangBestand @{ p = $p; t = $t }
        }
    }
    # Terwijl de stick wordt leeggemaakt en ingedeeld, ziet Windows heel even een deel zonder bestandssysteem en vraagt
    # dan 'Je moet de schijf formatteren. Wil je dat?'. Die vraag komt van de dienst ShellHWDetection (automatisch
    # afspelen): die zetten we zolang even stil, en daarna weer aan.
    $hwStil = $false
    if ($Taak -in 'Usb', 'Herstel') {
        try {
            $hw = Get-Service -Name 'ShellHWDetection' -ErrorAction Stop
            if ($hw.Status -eq 'Running') { Stop-Service -Name 'ShellHWDetection' -Force -ErrorAction Stop; $hwStil = $true }
        } catch { Write-Verbose 'Automatisch afspelen niet stilgezet.' }
    }
    try {
        switch ($Taak) {
            'Usb' {
                # Altijd een stick die in Windows bruikbaar blijft: daar komen je bestanden straks ook op. (De oude manier,
                # de ISO rauw op de stick, is weg: dan paste er niets meer bij.)
                [void](Write-BugOSStick $IsoPad $SchijfNummer $melden $SchijfId -Test:$TestSchijf -Bewaar $BewaarMap)
                Set-KlokUtc
            }
            'Herstel' { [void](Reset-Stick $SchijfNummer $melden $SchijfId -Test:$TestSchijf) }
        }
        Schrijf-Voortgang $VoortgangBestand @{ p = 100; t = ''; klaar = $true }
        exit 0
    } catch {
        # Waar het misging (de stap en de regel), zodat we het kunnen vinden als het op een echte stick misgaat.
        $fout = $_.Exception.Message
        if ($script:LaatsteStap) { $fout += "`n" + (T 'Bij: ' 'During: ') + $script:LaatsteStap }
        $fout += " (r. $($_.InvocationInfo.ScriptLineNumber))"
        if ($VoortgangBestand) { Schrijf-Voortgang $VoortgangBestand @{ p = 0; t = ''; fout = $fout; klaar = $true } }
        else { Toon $fout 'Error' }
        exit 1
    } finally {
        if ($hwStil) { try { Start-Service -Name 'ShellHWDetection' -ErrorAction Stop } catch { Write-Verbose 'Automatisch afspelen niet weer aangezet.' } }
    }
}

# ================================================================ VENSTER ==
# Links een donkere zijbalk met het logo en de stappen, rechts de inhoud.

if ($Taak -eq 'Foto' -and $FotoSchaal -gt 0) {
    $script:Schaal = $FotoSchaal
} else {
    # Past het venster niet op het scherm? Dan alles iets kleiner maken.
    $werk = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    $past = [math]::Min(($werk.Width - 40) / 880.0, ($werk.Height - 70) / 560.0)
    if ($script:Schaal -gt $past) { $script:Schaal = [math]::Max(1.0, $past) }
}
Maak-Letters
$script:Breedte = 548   # breedte van de inhoud (zonder schaal)

$form = New-Object System.Windows.Forms.Form
$form.Text = "BugOS Switch $($script:Versie)"
$form.AutoScaleMode = 'None'
$form.Font = $script:LetterGewoon
$form.ClientSize = New-Object System.Drawing.Size((Px 880), (Px 560))
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.BackColor = $Achter
$form.ForeColor = $Inkt
try { $form.Icon = [System.Drawing.Icon]::FromHandle(([System.Drawing.Bitmap]$script:IcoonBeeld).GetHicon()) } catch { Write-Verbose 'Geen icoon.' }
# Uitleg als je met de muis op een vinkje blijft staan (de hele plek van een map, wat er precies meegaat).
$script:Tip = New-Object System.Windows.Forms.ToolTip

$zij = New-Object System.Windows.Forms.Panel
Plaats $zij 0 0 240 560
$zij.BackColor = $Inkt
Zet-Dubbel $zij
$zij.Add_Paint({ param($s, $e) Teken-Zijbalk $s $e })
$form.Controls.Add($zij)

# Above the title, small and calm: 'Step 2 of 4' (sentence case, like the welcome app of BugOS).
$stapLabel = New-Object System.Windows.Forms.Label
Plaats $stapLabel 280 34 560 20
$stapLabel.ForeColor = $Grijs
$stapLabel.Font = $script:LetterKlein
$form.Controls.Add($stapLabel)

$kop = New-Object System.Windows.Forms.Label
Plaats $kop 280 58 560 44
$kop.Font = $script:LetterKop
$kop.ForeColor = $Inkt
$form.Controls.Add($kop)

$vlak = New-Object System.Windows.Forms.Panel
Plaats $vlak 280 116 568 352
$vlak.AutoScroll = $true
$form.Controls.Add($vlak)

# (No line above the buttons: one surface per window, BRAND.md.)
$terug = Nieuw-Knop (T 'Terug' 'Back') 268 501 110 'stil' $form
$verder = Nieuw-Knop (T 'Volgende' 'Next') 710 501 130 'hoofd' $form
$form.AcceptButton = $verder

# ============================================================ ACHTERGROND ==
# Het venster liep vast: alles (kijken wat er mee gaat, kopiëren, downloaden, controleren, de stick maken) gebeurde in
# het venster zelf. Dan tekent Windows het niet meer en zegt het 'Reageert niet'. Nu loopt zwaar werk ernaast:
#   - Start-Werk: in een eigen 'runspace' (een tweede PowerShell in hetzelfde programma), met de functies hierboven;
#   - Start-BeheerderTaak: als beheerder (de USB-stick maken of leeg maken), onzichtbaar; die schrijft zijn voortgang in een bestand.
# Een klokje kijkt elke 0,12 seconde hoe ver het is: de balk beweegt (ook als we niet weten hoeveel procent), de tekst
# zegt wat er gebeurt, en Terug/Volgende staan uit zolang er iets loopt dat je niet mag onderbreken.

$script:Werken = New-Object System.Collections.ArrayList
$script:InTik = $false
$script:PaginaTeller = 0
$script:FunctieTekst = ''
$script:WerkKlok = New-Object System.Windows.Forms.Timer
$script:WerkKlok.Interval = 120
$script:WerkKlok.Add_Tick({ Verwerk-Werken })

function Get-FunctieTekst {
    # De functies van dit programma (alles tussen Set-StrictMode en de beheerder-taken), voor in de runspace. De
    # eindmarkering staat hier niet letterlijk: dan zou deze regel zelf als einde gevonden worden.
    if (-not $script:FunctieTekst) {
        $code = [System.IO.File]::ReadAllText($PSCommandPath, [System.Text.Encoding]::UTF8)
        $eind = '# ' + ('=' * 52) + ' beheerder' + '-taken'
        $van = $code.IndexOf('Set-StrictMode')
        $script:FunctieTekst = $code.Substring($van, $code.IndexOf($eind) - $van).Replace('[System.Windows.Forms.Application]::EnableVisualStyles()', '')
    }
    return $script:FunctieTekst
}

function Test-Bezig {
    $lijst = $script:Werken.ToArray()
    for ($i = 0; $i -lt $lijst.Length; $i++) { if ($lijst[$i].Blokkeer) { return $true } }
    return $false
}

function Test-MagVerder {
    # Mag je naar de volgende stap? Bij 'USB-stick maken' pas als er een BugOS-stick klaar is: zonder stick kun je
    # BugOS niet installeren, en je bestanden gaan juist op die stick (wens van de eigenaar, 2026-11-30: eerst sloeg je
    # deze stap over, zette je een backup op de stick, en dan mocht BugOS er niet meer op).
    if ((Get-Blad) -eq 'stick' -and -not $script:StickKlaar) { return $false }
    return $true
}

function Zet-Navigatie {
    $bezig = Test-Bezig
    $terug.Enabled = ($script:Pagina -gt 0) -and -not $bezig
    $verder.Enabled = -not $bezig -and (Test-MagVerder)
    $terug.Invalidate(); $verder.Invalidate()
}

function Start-Werk([scriptblock] $Werk, [hashtable] $Mee = @{}, [scriptblock] $Klaar, $Balk = $null, $Label = $null,
                    [string] $Tekst = '', [switch] $Blokkeer, [string[]] $TerugVars = @(), $StopKnop = $null) {
    # -StopKnop: a 'Stop' button that shows while this work runs (see Stop-Werk). Klaar then gets .Gestopt.
    # $Werk draait in de runspace; daar heet wat je meegeeft $Mee. Klaar krijgt de staat: .Uitkomst, .Fout, .Terug.
    # Zonder -Blokkeer mag je weg van de pagina: dan wordt Klaar niet meer aangeroepen (de pagina is er niet meer).
    # Wat je koos op 'Kies wat meegaat' (vinkjes en 'Niet mee') gaat altijd mee: de runspace heeft eigen variabelen.
    $Mee = $Mee.Clone()
    if (-not $Mee.ContainsKey('NietMee')) { $Mee['NietMee'] = @($script:NietMee) }
    if (-not $Mee.ContainsKey('Uitsluiten')) { $Mee['Uitsluiten'] = @($script:Uitsluiten) }
    $staat = [hashtable]::Synchronized(@{ Procent = -1; Tekst = $Tekst; Klaar = $false; Fout = $null; Uitkomst = $null
                                          Terug = @{}; TerugNamen = $TerugVars; Werk = $Werk.ToString() })
    $rs = [runspacefactory]::CreateRunspace()
    $rs.ApartmentState = 'STA'   # Shell.Application (de map Downloads, BitLocker) wil STA
    $rs.ThreadOptions = 'ReuseThread'
    $rs.Open()
    $rs.SessionStateProxy.SetVariable('Staat', $staat)
    $rs.SessionStateProxy.SetVariable('Mee', $Mee)
    $rs.SessionStateProxy.SetVariable('BugOSNL', $script:NL)
    $ps = [powershell]::Create()
    $ps.Runspace = $rs
    $start = @'
$script:NL = $BugOSNL
if ($Mee.ContainsKey('ExtraMappen')) { $script:ExtraMappen.Clear(); foreach ($e in $Mee.ExtraMappen) { [void]$script:ExtraMappen.Add($e) } }
if ($Mee.ContainsKey('CloudMee')) { $script:CloudMee = $Mee.CloudMee }
if ($Mee.ContainsKey('Cloud')) { $script:Cloud = $Mee.Cloud }
if ($Mee.ContainsKey('NietMee')) { Set-NietMee $Mee.NietMee }
if ($Mee.ContainsKey('Uitsluiten')) { Set-Uitsluiten $Mee.Uitsluiten }
# (Altijd $Staat['...'] en nooit $Staat.Naam: een gedeelde hashtable met een punt geeft in Windows PowerShell 5.1
# 'Argument types do not match'.)
$Voortgang = { param($p, $t) $Staat['Procent'] = $p; if ($t) { $Staat['Tekst'] = $t } }
try {
    $Staat['Uitkomst'] = & ([scriptblock]::Create($Staat['Werk']))
} catch {
    $Staat['Fout'] = $_.Exception.Message
}
$terugNaar = @{}
foreach ($naam in $Staat['TerugNamen']) { $terugNaar[$naam] = Get-Variable -Name $naam -Scope Global -ValueOnly -ErrorAction SilentlyContinue }
$Staat['Terug'] = $terugNaar
$Staat['Klaar'] = $true
'@
    [void]$ps.AddScript((Get-FunctieTekst) + "`n" + $start)
    $handle = $ps.BeginInvoke()
    [void]$script:Werken.Add(@{ Soort = 'runspace'; Staat = $staat; PS = $ps; RS = $rs; Handle = $handle; Klaar = $Klaar
                         Balk = $Balk; Label = $Label; Blokkeer = [bool]$Blokkeer; Pagina = $script:PaginaTeller
                         StopKnop = $StopKnop; Gestopt = $false })
    if ($Balk) { $Balk.Visible = $true; $Balk.Tag.Bezig = $true }
    if ($Label -and $Tekst) { $Label.Text = $Tekst }
    if ($StopKnop) { Zet-StopKnop $StopKnop $true }
    $script:WerkKlok.Start()
    Zet-Navigatie
}

function Zet-StopKnop($knop, [bool] $aan) {
    # The Stop button takes the place of the button next to it (Tag.Vervangt) while the work runs.
    $knop.Enabled = $true
    $knop.Visible = $aan
    if ($knop.Tag.Vervangt) { $knop.Tag.Vervangt.Visible = -not $aan }
}

function Stop-Werk($knop) {
    # Stops the download or the copy that belongs to this button, the same way closing the window does. What is
    # already copied stays; a half download is removed (the finally in Save-BugOSIso).
    $lijst = $script:Werken.ToArray()
    for ($i = 0; $i -lt $lijst.Length; $i++) {
        $w = $lijst[$i]
        if ($w.Soort -ne 'runspace' -or -not [object]::ReferenceEquals($w.StopKnop, $knop) -or $w.Gestopt) { continue }
        $w.Gestopt = $true
        $knop.Enabled = $false
        if ($w.Label) { $w.Label.Text = (T 'Stoppen…' 'Stopping…') }
        try { [void]$w.PS.BeginStop($null, $null) } catch { Write-Verbose 'Stopping did not work.' }
    }
}

function Nieuw-OpnieuwKnop([double] $x, [double] $y) {
    # Next to an empty USB list: draw the page again, which looks for USB drives again (no Back and Next needed).
    $k = Nieuw-Knop (T 'Opnieuw kijken' 'Look again') $x $y 160
    $k.Add_Click({ if (-not (Test-Bezig)) { Toon-Pagina } })
    return $k
}

function Nieuw-StopKnop([double] $x, [double] $y, $vervangt = $null) {
    $k = Nieuw-Knop (T 'Stoppen' 'Stop') $x $y 140
    $k.Tag.Vervangt = $vervangt
    $k.Visible = $false
    $k.Add_Click({ Stop-Werk $this })
    return $k
}

function Start-BeheerderTaak([string[]] $Argumenten, [scriptblock] $Klaar, $Balk = $null, $Label = $null, [string] $Tekst = '') {
    # De USB-stick (maken of leeg maken) als beheerder: Windows vraagt eerst toestemming. Het proces draait onzichtbaar; het hoofdvenster
    # leest zijn voortgang. Geeft $false als je 'Nee' zei op de vraag van Windows.
    $bestand = Join-Path $env:TEMP ('bugos-switch-' + [guid]::NewGuid().ToString('N') + '.json')
    $alles = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$PSCommandPath`"") + $Argumenten + @('-VoortgangBestand', "`"$bestand`"")
    if ((Test-Path variable:Taal) -and $Taal) { $alles += @('-Taal', $Taal) }
    try {
        if (Test-Beheerder) {
            # Al beheerder (bijv. 'Als administrator uitvoeren'): dan niet nog eens om toestemming vragen.
            $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $alles -WindowStyle Hidden -PassThru
        } else {
            $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $alles -Verb RunAs -WindowStyle Hidden -PassThru
        }
        $null = $p.Handle   # anders kent Windows PowerShell de afsluitcode straks soms niet
    } catch {
        return $false
    }
    [void]$script:Werken.Add(@{ Soort = 'proces'; Proces = $p; Bestand = $bestand; Klaar = $Klaar; Balk = $Balk; Label = $Label
                         Blokkeer = $true; Pagina = $script:PaginaTeller; Laatst = $null
                         # Rond-Af reads these under StrictMode; an admin task has no Stop button.
                         StopKnop = $null; Gestopt = $false })
    if ($Balk) { $Balk.Visible = $true; $Balk.Tag.Bezig = $true }
    if ($Label -and $Tekst) { $Label.Text = $Tekst }
    $script:WerkKlok.Start()
    Zet-Navigatie
    return $true
}

function Lees-Voortgang([string] $bestand) {
    if (-not (Test-Path -LiteralPath $bestand)) { return $null }
    try { return ([System.IO.File]::ReadAllText($bestand, [System.Text.Encoding]::UTF8) | ConvertFrom-Json) } catch { return $null }
}

function Verwerk-Werken {
    # Elke 0,12 seconde: de balk en de tekst bijwerken, en wat klaar is afronden. Niet twee keer tegelijk (een vraag of
    # melding van een Klaar laat het klokje doortikken).
    # (Een 'for' over een kopie, en de foreach/try/finally uit elkaar: Windows PowerShell 5.1 gaf 'Argument types do
    # not match' op 'foreach ($w in @($script:Werken))' binnen try/finally in het klokje.)
    if ($script:InTik) { return }
    $script:InTik = $true
    $lijst = $script:Werken.ToArray()
    for ($i = 0; $i -lt $lijst.Length; $i++) {
        try {
            Verwerk-Een $lijst[$i]
        } catch {
            # Een fout hier mag het venster niet laten hangen. In de zelftest: precies zeggen waar (en dan echt fout).
            if ((Test-Path variable:Taak) -and $Taak -eq 'Zelftest') {
                [Console]::WriteLine("FOUT in het klokje: $($_.Exception.Message)`n$($_.InvocationInfo.PositionMessage)")
                $script:InTik = $false
                throw
            }
            Write-Verbose "Klokje: $($_.Exception.Message)"
        }
    }
    $script:InTik = $false
    if ($script:Werken.Count -eq 0) { $script:WerkKlok.Stop() }
    Zet-Navigatie
}

function Verwerk-Een($w) {
    $p = -1.0; $t = ''; $af = $false
    if ($w.Soort -eq 'runspace') {
        # Met ['...']: een gedeelde (Synchronized) hashtable niet met een punt lezen (Windows PowerShell 5.1).
        $gedeeld = $w.Staat
        $p = [double]$gedeeld['Procent']; $t = [string]$gedeeld['Tekst']
        $af = [bool]$gedeeld['Klaar']
        if (-not $af) { $af = [bool]$w.Handle.IsCompleted }
    } else {
        $v = Lees-Voortgang $w.Bestand
        if ($v) {
            $w.Laatst = $v
            $vp = Get-Waarde $v 'p'
            if ($null -ne $vp) { $p = [double]$vp }
            $t = [string](Get-Waarde $v 't')
        }
        $af = [bool]$w.Proces.HasExited
    }
    if ($w.Balk) {
        if ($p -ge 0) { $w.Balk.Tag.Bezig = $false; Zet-Balk $w.Balk $p }
        else { $w.Balk.Tag.Bezig = $true; $w.Balk.Tag.Fase = ([double]$w.Balk.Tag.Fase + 0.022) % 1.0; $w.Balk.Invalidate() }
    }
    if ($w.Label -and $t) { $w.Label.Text = $t }
    if ($af) {
        [void]$script:Werken.Remove($w)
        Rond-Af $w
    }
}

function Rond-Af($w) {
    if ($w.Balk) { $w.Balk.Tag.Bezig = $false; $w.Balk.Invalidate() }
    if ($w.StopKnop) { Zet-StopKnop $w.StopKnop $false }
    if ($w.Soort -eq 'runspace') {
        # Een gewone kopie voor Klaar (daar mag dan gewoon $staat.Fout).
        $gedeeld = $w.Staat
        $staat = @{}
        foreach ($k in @('Procent', 'Tekst', 'Klaar', 'Fout', 'Uitkomst', 'Terug', 'TerugNamen', 'Werk')) { $staat[$k] = $gedeeld[$k] }
        try { [void]$w.PS.EndInvoke($w.Handle) } catch { if (-not $staat['Fout']) { $staat['Fout'] = $_.Exception.Message } }
        if (-not $staat['Klaar'] -and -not $staat['Fout'] -and $w.PS.Streams.Error.Count -gt 0) { $staat['Fout'] = "$($w.PS.Streams.Error[0])" }
        if ($null -eq $staat['Terug']) { $staat['Terug'] = @{} }
        # Stopped with the Stop button: no error message, Klaar says it was stopped.
        $staat['Gestopt'] = [bool]$w.Gestopt
        if ($w.Gestopt) { $staat['Fout'] = $null }
        $w.PS.Dispose(); $w.RS.Dispose()
    } else {
        $v = Lees-Voortgang $w.Bestand
        if (-not $v) { $v = $w.Laatst }
        Remove-Item -LiteralPath $w.Bestand, "$($w.Bestand).tmp" -Force -ErrorAction SilentlyContinue
        $code = -1
        try { $code = $w.Proces.ExitCode } catch { $code = -1 }
        # (Niet $fout: zo heet ook de rode kleur, en de Klaar hieronder ziet de namen van deze functie.)
        $foutTekst = [string](Get-Waarde $v 'fout')
        if ($code -ne 0 -and -not $foutTekst) { $foutTekst = T 'Dat lukte niet (de taak stopte zonder uitleg).' 'That did not work (the task stopped without explanation).' }
        $staat = @{ Code = $code; Fout = $foutTekst }
    }
    # Weg van de pagina (alleen bij werk dat je mocht onderbreken): de knoppen van toen zijn er niet meer.
    if (-not $w.Blokkeer -and $w.Pagina -ne $script:PaginaTeller) { return }
    if ($w.Klaar) {
        try { & $w.Klaar $staat } catch { Toon $_.Exception.Message 'Error' }
    }
}

$form.Add_FormClosing({
    param($s, $e)
    if (-not (Test-Bezig)) { return }
    $lijst = $script:Werken.ToArray()
    $proces = $false
    for ($i = 0; $i -lt $lijst.Length; $i++) { if ($lijst[$i].Soort -eq 'proces') { $proces = $true } }
    if ($proces) {
        # De stick wordt gemaakt (of Windows kleiner): halverwege stoppen kan de stick of de schijf beschadigen.
        Toon (T 'Even wachten: dit is nog bezig. Halverwege stoppen kan je USB-stick of schijf beschadigen.' 'Please wait: this is still running. Stopping halfway can damage your USB stick or disk.') 'Warning'
        $e.Cancel = $true
        return
    }
    if (-not (Vraag (T 'Er loopt nog iets (kopiëren of downloaden). Toch stoppen? Wat er al staat, blijft staan.' 'Something is still running (copying or downloading). Stop anyway? What is already there stays.'))) { $e.Cancel = $true; return }
    for ($i = 0; $i -lt $lijst.Length; $i++) { if ($lijst[$i].Soort -eq 'runspace') { try { $lijst[$i].PS.Stop() } catch { Write-Verbose 'Stoppen lukte niet.' } } }
})

function Teken-Zijbalk($zij, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.DrawImage($script:ZijBeeld, 0, 0, $zij.Width, $zij.Height)
    $g.DrawImage($script:LogoBeeld, (Fx 28), (Fx 32), (Fx 118), (Fx 32))

    $naam = @{ welkom = (T 'Welkom' 'Welcome'); controle = (T 'Controleren' 'Check')
               kiezen = (T 'Kies wat meegaat' 'Choose what to take'); stick = (T 'USB-stick maken' 'Make USB stick')
               bestanden = (T 'Bestanden meenemen' 'Take your files'); einde = (T 'Zo installeer je' 'How to install') }
    $namen = @(Get-Volgorde | ForEach-Object { $naam[$_] })
    $vlag = [System.Windows.Forms.TextFormatFlags]'VerticalCenter, SingleLine, EndEllipsis, NoPadding'
    for ($i = 0; $i -lt $namen.Count; $i++) {
        $y = 116 + $i * 50
        $nu = $i -eq $script:Pagina
        # A step with real work counts only when it was done (also after Back); the others once you passed them.
        $blad = (Get-Volgorde)[$i]
        $klaar = -not $nu -and $(if ($blad -in 'stick', 'bestanden') { $script:Gedaan.Contains($blad) } else { $i -lt $script:Pagina })
        if ($nu) {
            $pil = Rond-Pad (Fx 16) (Fx ($y - 8)) (Fx 208) (Fx 42) (Fx 12)
            $kwast = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(34, 255, 255, 255))
            $g.FillPath($kwast, $pil)
            $kwast.Dispose(); $pil.Dispose()
        }
        if ($i -lt $namen.Count - 1) {
            $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(70, 255, 255, 255), (Fx 2))
            $g.DrawLine($pen, (Punt 41 ($y + 31)), (Punt 41 ($y + 45)))
            $pen.Dispose()
        }
        if ($klaar) {
            $kwast = New-Object System.Drawing.SolidBrush($Rood)
            $g.FillEllipse($kwast, (Fx 28), (Fx $y), (Fx 26), (Fx 26))
            $kwast.Dispose()
            $pen = Nieuwe-Pen $Wit 2.2
            $g.DrawLines($pen, [System.Drawing.PointF[]]@((Punt 35.5 ($y + 13.5)), (Punt 39.5 ($y + 17.5)), (Punt 46.5 ($y + 9.5))))
            $pen.Dispose()
        } elseif ($nu) {
            $kwast = New-Object System.Drawing.SolidBrush($Wit)
            $g.FillEllipse($kwast, (Fx 28), (Fx $y), (Fx 26), (Fx 26))
            $kwast.Dispose()
            $kwast = New-Object System.Drawing.SolidBrush($Rood)
            $g.FillEllipse($kwast, (Fx 35), (Fx ($y + 7)), (Fx 12), (Fx 12))
            $kwast.Dispose()
        } else {
            $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(120, 255, 255, 255), (Fx 1.6))
            $g.DrawEllipse($pen, (Fx 29), (Fx ($y + 1)), (Fx 24), (Fx 24))
            $pen.Dispose()
        }
        $kleur = if ($nu) { $Wit } elseif ($klaar) { Kleur '#D9DBE0' } else { Kleur '#8F95A1' }
        $letter = if ($nu) { $script:LetterStapNu } else { $script:LetterStap }
        $vak = New-Object System.Drawing.Rectangle((Px 64), (Px ($y - 4)), (Px 154), (Px 34))
        [System.Windows.Forms.TextRenderer]::DrawText($g, $namen[$i], $letter, $vak, $kleur, $vlag)
    }
    $vak = New-Object System.Drawing.Rectangle((Px 28), (Px 518), (Px 190), (Px 24))
    [System.Windows.Forms.TextRenderer]::DrawText($g, (T "Versie $($script:Versie)" "Version $($script:Versie)"), $script:LetterNoot, $vak, (Kleur '#A6ABB6'), [System.Windows.Forms.TextFormatFlags]'WordBreak, NoPadding')
}

function Meet-Hoogte([string] $tekst, $letter, [double] $breedte) {
    $maat = [System.Windows.Forms.TextRenderer]::MeasureText($tekst, $letter, (New-Object System.Drawing.Size((Px $breedte), 0)), [System.Windows.Forms.TextFormatFlags]'WordBreak')
    [math]::Ceiling($maat.Height / $script:Schaal)
}

function Nieuw-Label([string] $tekst, [double] $y, [double] $h = 0, $kleur = $null, [switch] $Vet, [switch] $Klein) {
    $l = New-Object System.Windows.Forms.Label
    $l.Font = if ($Vet) { $script:LetterVet } elseif ($Klein) { $script:LetterKlein } else { $script:LetterGewoon }
    $l.ForeColor = if ($kleur) { $kleur } else { $Inkt }
    if ($h -le 0) { $h = (Meet-Hoogte $tekst $l.Font $script:Breedte) + 4 }
    Plaats $l 0 $y $script:Breedte $h
    $l.Text = $tekst
    $vlak.Controls.Add($l)
    return $l
}

# Een stuk tekst; geeft terug waar het ophoudt.
function Nieuw-Tekst([string] $tekst, [double] $y, $kleur = $null, [switch] $Vet, [switch] $Klein) {
    $l = Nieuw-Label $tekst $y 0 $kleur -Vet:$Vet -Klein:$Klein
    return $y + [math]::Ceiling($l.Height / $script:Schaal)
}

# Een genummerd kopje binnen een pagina ('1  Haal BugOS binnen'): zo zie je in welke volgorde je de knoppen gebruikt.
function Nieuw-Stap([string] $nummer, [string] $tekst, [double] $y) {
    $n = New-Object System.Windows.Forms.Label
    $n.Font = $script:LetterVet; $n.ForeColor = $RoodTekst; $n.Text = $nummer
    Plaats $n 0 $y 22 24
    $vlak.Controls.Add($n)
    $l = New-Object System.Windows.Forms.Label
    $l.Font = $script:LetterVet; $l.ForeColor = $Inkt; $l.Text = $tekst
    Plaats $l 22 $y ($script:Breedte - 22) 24
    $vlak.Controls.Add($l)
    return $y + 28
}

# Werk gestart onderaan een lange pagina: even naar beneden schuiven, zodat je de balk en de uitleg ziet.
function Toon-Onderaan($ctl) {
    try { $vlak.ScrollControlIntoView($ctl) } catch { Write-Verbose 'Schuiven lukte niet.' }
}

# Een rij met een rond icoontje (goed / let op / fout / nummer), een kopje en uitleg.
function Nieuw-Rij([string] $soort, [string] $titel, [string] $tekst, [double] $y, [string] $nummer = '') {
    $b = $script:Breedte - 54
    $tekstH = (Meet-Hoogte $tekst $script:LetterKlein $b) + 2
    $h = [math]::Max(42, 27 + $tekstH)
    $rij = New-Object System.Windows.Forms.Panel
    Plaats $rij 0 $y $script:Breedte $h
    $rij.Tag = @{ Soort = $soort; Nummer = $nummer }
    Zet-Dubbel $rij
    $rij.Add_Paint({ param($s, $e) Teken-Rijicoon $s $e })
    $kopje = New-Object System.Windows.Forms.Label
    Plaats $kopje 54 2 $b 24
    $kopje.Font = $script:LetterVet; $kopje.ForeColor = $Inkt; $kopje.Text = $titel
    $rij.Controls.Add($kopje)
    $uitleg = New-Object System.Windows.Forms.Label
    Plaats $uitleg 54 27 $b $tekstH
    $uitleg.Font = $script:LetterKlein; $uitleg.ForeColor = $Grijs; $uitleg.Text = $tekst
    $rij.Controls.Add($uitleg)
    $vlak.Controls.Add($rij)
    return $h
}

function Teken-Rijicoon($rij, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $soort = $rij.Tag.Soort
    # A soft tile with the sign in the strong colour (BRAND.md: only what needs attention gets colour).
    $zacht = switch ($soort) { 'goed' { $GoedZacht } 'let_op' { $LetOpZacht } 'fout' { $FoutZacht } default { $RoodZacht } }
    $sterk = switch ($soort) { 'goed' { $Goed } 'let_op' { $LetOp } 'fout' { $Fout } default { $RoodTekst } }
    $tegel = Rond-Pad (Fx 2) (Fx 2) (Fx 36) (Fx 36) (Fx 10)
    $kwast = New-Object System.Drawing.SolidBrush($zacht)
    $g.FillPath($kwast, $tegel)
    $kwast.Dispose(); $tegel.Dispose()
    $pen = Nieuwe-Pen $sterk 2.4
    switch ($soort) {
        'goed' { $g.DrawLines($pen, [System.Drawing.PointF[]]@((Punt 13 20.5), (Punt 18 25.5), (Punt 27.5 15))) }
        'let_op' {
            $g.DrawLine($pen, (Punt 20 12), (Punt 20 21.5))
            $stip = New-Object System.Drawing.SolidBrush($sterk)
            $g.FillEllipse($stip, (Fx 18.2), (Fx 25.4), (Fx 3.6), (Fx 3.6))
            $stip.Dispose()
        }
        'fout' { $g.DrawLine($pen, (Punt 15 15), (Punt 25 25)); $g.DrawLine($pen, (Punt 25 15), (Punt 15 25)) }
        default {
            $vak = New-Object System.Drawing.Rectangle((Px 2), (Px 2), (Px 36), (Px 36))
            [System.Windows.Forms.TextRenderer]::DrawText($g, $rij.Tag.Nummer, $script:LetterVet, $vak, $RoodTekst, [System.Windows.Forms.TextFormatFlags]'HorizontalCenter, VerticalCenter, SingleLine, NoPadding')
        }
    }
    $pen.Dispose()
}

function Nieuw-Lijst([double] $y, [double] $b) {
    $l = New-Object System.Windows.Forms.ComboBox
    $l.DropDownStyle = 'DropDownList'
    $l.Font = $script:LetterGewoon
    Plaats $l 0 $y $b 32
    $vlak.Controls.Add($l)
    return $l
}

# --- bouwstenen voor 'Kies wat meegaat' ------------------------------------------
# Een los stukje tekst op een plek naar keuze (ook in een ander vlak dan $vlak, zoals de inhoud van een tabblad).
function Nieuw-Etiket($ouder, [string] $tekst, [double] $x, [double] $y, [double] $b, [double] $h, $letter, $kleur, [switch] $Afkappen) {
    $l = New-Object System.Windows.Forms.Label
    $l.Font = $letter; $l.ForeColor = $kleur; $l.Text = $tekst
    if ($h -le 0) {
        # Hoogte 0: de tekst bepaalt zelf hoe hoog hij is (AutoSize met een vaste breedte, zoals Toon-Klaar): uitrekenen
        # met MeasureText viel op 150% te klein uit, dan schoof de volgende regel eroverheen.
        $l.Location = New-Object System.Drawing.Point((Px $x), (Px $y))
        $l.MaximumSize = New-Object System.Drawing.Size((Px $b), 0)
        $l.MinimumSize = New-Object System.Drawing.Size((Px $b), 0)
        $l.AutoSize = $true
    } else {
        Plaats $l $x $y $b $h
    }
    $l.AutoEllipsis = [bool]$Afkappen
    $ouder.Controls.Add($l)
    return $l
}

function Tekst-Grootte([int64] $b) {
    # 340 MB, 23,4 GB (met de komma of punt van Windows zelf), 12 kB; een lege map: 'leeg'.
    if ($b -le 0) { return (T 'leeg' 'empty') }
    if ($b -lt 1MB) { return ('{0:0} kB' -f [math]::Max(1.0, [math]::Ceiling($b / 1KB))) }
    if ($b -lt 1GB) { return ('{0:0} MB' -f ($b / 1MB)) }
    return ('{0:0.#} GB' -f ($b / 1GB))
}

# Een vinkje als kaartje (zoals de lijsten in Instellingen van Windows 11): lichtgrijs met ronde hoeken, links een rond
# hokje (rood met een wit vinkje als het meegaat), de naam met een korte uitleg eronder, en rechts de grootte. Het is
# een echte CheckBox (spatiebalk en Tab werken), die we zelf tekenen zoals de knoppen. Aan of uit zet de sleutel in
# $script:NietMee en telt het totaal bovenaan meteen opnieuw. -Pad: de uitleg is een plek (in het midden ingekort).
function Nieuw-Vinkje($ouder, [double] $x, [double] $y, [double] $b, [string] $tekst, [string] $rechts, [string] $sleutel, [string] $uitleg = '', [string] $sub = '', [switch] $Pad) {
    $c = New-Object System.Windows.Forms.CheckBox
    Plaats $c $x $y $b 46
    $c.Text = $tekst
    $c.Font = $script:LetterGewoon
    $c.Cursor = [System.Windows.Forms.Cursors]::Hand
    $c.Checked = Test-Mee $sleutel
    $c.Tag = @{ Sleutel = $sleutel; Rechts = $rechts; Boven = $false; Sub = $sub; Pad = [bool]$Pad }
    Zet-Dubbel $c
    $c.Add_MouseEnter({ $this.Tag.Boven = $true; $this.Invalidate() })
    $c.Add_MouseLeave({ $this.Tag.Boven = $false; $this.Invalidate() })
    $c.Add_Paint({ param($s, $e) Teken-Vinkje $s $e })
    $c.Add_CheckedChanged({
        if ($this.Checked) { [void]$script:NietMee.Remove($this.Tag.Sleutel) } else { [void]$script:NietMee.Add($this.Tag.Sleutel) }
        $this.Invalidate()
        Zet-Samenvatting
    })
    if ($uitleg) { $script:Tip.SetToolTip($c, $uitleg) }
    $ouder.Controls.Add($c)
    return $c
}

function Kort-Pad([string] $pad, $letter, [int] $breedte) {
    # Een plek die niet past, zelf korter maken: eerst de schijf en de laatste twee mappen (C:\…\jan\Documenten), dan
    # alleen de laatste (…\Documenten). PathEllipsis van Windows knipte soms gewoon letters af (gezien op 100%).
    $vlag = [System.Windows.Forms.TextFormatFlags]'SingleLine, NoPadding'
    $past = { param($t) [System.Windows.Forms.TextRenderer]::MeasureText($t, $letter, (New-Object System.Drawing.Size(32000, 100)), $vlag).Width -le $breedte }
    if (& $past $pad) { return $pad }
    $delen = @($pad.TrimEnd('\') -split '\\' | Where-Object { $_ })   # (-split is een regex: \\ = één \)
    if ($delen.Count -ge 3) {
        $poging = $delen[0] + '\…\' + $delen[-2] + '\' + $delen[-1]
        if (& $past $poging) { return $poging }
    }
    if ($delen.Count -ge 2) { return '…\' + $delen[-1] }
    return $pad
}

function Teken-Vinkje($c, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear($c.Parent.BackColor)
    Teken-KaartVorm $g $c.Width $c.Height 10 $(if ($c.Tag.Boven) { $KaartBoven } else { $KaartVlak }) $(if ($c.Tag.Boven) { $RandSterk } else { $Lijn })
    $bx = Fx 12; $by = ($c.Height - (Fx 20)) / 2
    $hok = Rond-Pad $bx $by (Fx 20) (Fx 20) (Fx 6)
    if ($c.Checked) {
        $kwast = New-Object System.Drawing.SolidBrush($Rood)
        $g.FillPath($kwast, $hok)
        $kwast.Dispose()
        $pen = Nieuwe-Pen $Wit 2.2
        $g.DrawLines($pen, [System.Drawing.PointF[]]@(
            (New-Object System.Drawing.PointF(($bx + (Fx 5.2)), ($by + (Fx 10.4)))),
            (New-Object System.Drawing.PointF(($bx + (Fx 8.6)), ($by + (Fx 13.8)))),
            (New-Object System.Drawing.PointF(($bx + (Fx 14.8)), ($by + (Fx 6.6))))))
        $pen.Dispose()
    } else {
        $kwast = New-Object System.Drawing.SolidBrush($Wit)
        $g.FillPath($kwast, $hok)
        $kwast.Dispose()
        $pen = New-Object System.Drawing.Pen($(if ($c.Tag.Boven) { $Grijs } else { $RandSterk }), (Fx 1.6))
        $g.DrawPath($pen, $hok)
        $pen.Dispose()
    }
    $hok.Dispose()
    if ($c.Focused -and (Toont-Focus $c)) {
        $pen = New-Object System.Drawing.Pen($Rood, (Fx 2))
        $ring = Rond-Pad (Fx 1) (Fx 1) ($c.Width - (Fx 2) - 1) ($c.Height - (Fx 2) - 1) (Fx 9)
        $g.DrawPath($pen, $ring)
        $pen.Dispose(); $ring.Dispose()
    }
    # Rechts de grootte (grijs), links de naam met de uitleg eronder: die krijgen wat er overblijft (met ...).
    $rechtsB = 0
    if ($c.Tag.Rechts) {
        $rechtsB = [System.Windows.Forms.TextRenderer]::MeasureText($c.Tag.Rechts, $script:LetterKlein).Width
        $vak = New-Object System.Drawing.Rectangle(($c.Width - (Px 12) - $rechtsB), 0, $rechtsB, $c.Height)
        [System.Windows.Forms.TextRenderer]::DrawText($g, $c.Tag.Rechts, $script:LetterKlein, $vak, $Grijs, [System.Windows.Forms.TextFormatFlags]'Right, VerticalCenter, SingleLine, NoPadding')
    }
    $links = Px 42
    $breedte = [math]::Max(10, $c.Width - $links - $rechtsB - (Px 28))
    $kleur = if ($c.Checked) { $Inkt } else { $Grijs }
    $vlag = [System.Windows.Forms.TextFormatFlags]'Left, VerticalCenter, SingleLine, EndEllipsis, NoPadding'
    if ($c.Tag.Sub) {
        $midden = [int]($c.Height / 2)
        [System.Windows.Forms.TextRenderer]::DrawText($g, $c.Text, $c.Font, (New-Object System.Drawing.Rectangle($links, ($midden - (Px 20)), $breedte, (Px 20))), $kleur, $vlag)
        $sub = if ($c.Tag.Pad) { Kort-Pad $c.Tag.Sub $script:LetterNoot $breedte } else { $c.Tag.Sub }
        [System.Windows.Forms.TextRenderer]::DrawText($g, $sub, $script:LetterNoot, (New-Object System.Drawing.Rectangle($links, ($midden + (Px 1)), $breedte, (Px 18))), $(if ($c.Checked) { $Grijs } else { $Grijs3 }), $vlag)
    } else {
        [System.Windows.Forms.TextRenderer]::DrawText($g, $c.Text, $c.Font, (New-Object System.Drawing.Rectangle($links, 0, $breedte, $c.Height)), $kleur, $vlag)
    }
}

# Tabbladen als één balk met drie delen (zoals in Windows 11): het gekozen deel is een wit pilletje op een lichtgrijze
# balk, de rest is rustig grijs. Elk deel is een echte knop (Tab en spatiebalk werken) die zich tekent als een stuk van
# de balk; alleen het eerste en laatste stuk hebben dus ronde hoeken. Aantal: een rood bolletje met een getal erin.
function Nieuw-Tab([string] $tab, [string] $tekst, [double] $x, [double] $y, [double] $b, [double] $totaal) {
    $k = New-Object System.Windows.Forms.Button
    # De rechterkant van dit deel is precies de linkerkant van het volgende (anders een witte naad op 150%).
    $k.SetBounds((Px $x), (Px $y), ((Px ($x + $b)) - (Px $x)), (Px 40))
    $k.Text = $tekst
    $k.Font = $script:LetterKnop
    $k.FlatStyle = 'Flat'
    $k.FlatAppearance.BorderSize = 0
    $k.Cursor = [System.Windows.Forms.Cursors]::Hand
    $k.Tag = @{ Tab = $tab; Actief = $false; Boven = $false; Aantal = 0; Links = $x; Totaal = $totaal }
    Zet-Dubbel $k
    $k.Add_MouseEnter({ $this.Tag.Boven = $true; $this.Invalidate() })
    $k.Add_MouseLeave({ $this.Tag.Boven = $false; $this.Invalidate() })
    $k.Add_Paint({ param($s, $e) Teken-Tab $s $e })
    $vlak.Controls.Add($k)
    return $k
}

function Teken-Tab($k, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear($k.Parent.BackColor)
    $t = $k.Tag
    # De hele balk, verschoven naar waar deze knop zit.
    $balk = Rond-Pad (0.5 - (Fx $t.Links)) 0.5 ((Fx $t.Totaal) - 1) ($k.Height - 1) (($k.Height - 1) / 2)
    $kwast = New-Object System.Drawing.SolidBrush($Lijn)
    $g.FillPath($kwast, $balk)
    $kwast.Dispose(); $balk.Dispose()
    if ($t.Actief -or $t.Boven) {
        if ($t.Actief) {
            $schaduw = Rond-Pad (Fx 4) (Fx 5) ($k.Width - (Fx 8)) ($k.Height - (Fx 9)) (($k.Height - (Fx 9)) / 2)
            $kwast = New-Object System.Drawing.SolidBrush($RandSterk)
            $g.FillPath($kwast, $schaduw)
            $kwast.Dispose(); $schaduw.Dispose()
        }
        $pil = Rond-Pad (Fx 4) (Fx 4) ($k.Width - (Fx 8)) ($k.Height - (Fx 9)) (($k.Height - (Fx 9)) / 2)
        $kwast = New-Object System.Drawing.SolidBrush($(if ($t.Actief) { $Wit } else { $KnopBoven }))
        $g.FillPath($kwast, $pil)
        $kwast.Dispose(); $pil.Dispose()
    }
    if ($k.Focused -and (Toont-Focus $k)) {
        $pen = New-Object System.Drawing.Pen($Rood, (Fx 2))
        $ring = Rond-Pad (Fx 2) (Fx 2) ($k.Width - (Fx 4)) ($k.Height - (Fx 5)) (($k.Height - (Fx 5)) / 2)
        $g.DrawPath($pen, $ring)
        $pen.Dispose(); $ring.Dispose()
    }
    $kleur = if ($t.Actief -or $t.Boven) { $Inkt } else { $Grijs }
    $vlag = [System.Windows.Forms.TextFormatFlags]'Left, VerticalCenter, SingleLine, NoPadding'
    $tekstB = [System.Windows.Forms.TextRenderer]::MeasureText($k.Text, $k.Font).Width
    $bolB = 0
    if ($t.Aantal -gt 0) { $bolB = [math]::Max((Px 20), [System.Windows.Forms.TextRenderer]::MeasureText("$($t.Aantal)", $script:LetterOog).Width + (Px 10)) + (Px 6) }
    $x = [int](($k.Width - $tekstB - $bolB) / 2)
    [System.Windows.Forms.TextRenderer]::DrawText($g, $k.Text, $k.Font, (New-Object System.Drawing.Rectangle($x, 0, ($tekstB + 2), ($k.Height - 1))), $kleur, $vlag)
    if ($bolB -gt 0) {
        $bx = $x + $tekstB + (Px 6); $bh = Px 20; $by = [int](($k.Height - 1 - $bh) / 2); $bb = $bolB - (Px 6)
        $bol = Rond-Pad $bx $by $bb $bh ($bh / 2)
        $kwast = New-Object System.Drawing.SolidBrush($(if ($t.Actief) { $Rood } else { $RoodZacht }))
        $g.FillPath($kwast, $bol)
        $kwast.Dispose(); $bol.Dispose()
        [System.Windows.Forms.TextRenderer]::DrawText($g, "$($t.Aantal)", $script:LetterOog, (New-Object System.Drawing.Rectangle($bx, $by, $bb, $bh)), $(if ($t.Actief) { $Wit } else { $RoodTekst }), [System.Windows.Forms.TextFormatFlags]'HorizontalCenter, VerticalCenter, SingleLine, NoPadding')
    }
}

# De kaart bovenaan 'Kies wat meegaat': links hoeveel er meegaat, rechts hoe groot je USB-schijf moet zijn.
function Nieuw-Kaart([double] $y) {
    $k = New-Object System.Windows.Forms.Panel
    Plaats $k 0 $y $script:Breedte 76
    $k.Tag = @{ Groot = ''; Advies = ''; Stick = ''; Bezig = $true }
    Zet-Dubbel $k
    $k.Add_Paint({ param($s, $e) Teken-Kaart $s $e })
    $vlak.Controls.Add($k)
    return $k
}

function Teken-Kaart($k, $e) {
    $g = $e.Graphics
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear($k.Parent.BackColor)
    Teken-KaartVorm $g $k.Width $k.Height 12
    $t = $k.Tag
    $vlag = [System.Windows.Forms.TextFormatFlags]'Left, Top, SingleLine, EndEllipsis, NoPadding'
    [System.Windows.Forms.TextRenderer]::DrawText($g, (T 'Wat gaat er mee' 'What goes along'), $script:LetterOog, (New-Object System.Drawing.Rectangle((Px 18), (Px 12), (Px 220), (Px 16))), $Grijs, $vlag)
    if ($t.Bezig) {
        [System.Windows.Forms.TextRenderer]::DrawText($g, (T 'Even rekenen…' 'Working it out…'), $script:LetterTitel, (New-Object System.Drawing.Rectangle((Px 18), (Px 30), (Px 220), (Px 26))), $Grijs, $vlag)
    } else {
        [System.Windows.Forms.TextRenderer]::DrawText($g, $t.Groot, $script:LetterKop, (New-Object System.Drawing.Rectangle((Px 18), (Px 27), (Px 226), (Px 38))), $Inkt, $vlag)
    }
    $pen = New-Object System.Drawing.Pen($Lijn, [single][math]::Max(1.0, $script:Schaal))
    $g.DrawLine($pen, (Punt 252 14), (Punt 252 62))
    $pen.Dispose()
    # A USB stick on a soft red tile: a body with a small plug on top, in line style.
    $tegel = Rond-Pad (Fx 266) (Fx 18) (Fx 36) (Fx 40) (Fx 10)
    $kwast = New-Object System.Drawing.SolidBrush($RoodZacht)
    $g.FillPath($kwast, $tegel)
    $kwast.Dispose(); $tegel.Dispose()
    $pen = Nieuwe-Pen $RoodTekst 2
    $lijf = Rond-Pad (Fx 277) (Fx 32) (Fx 14) (Fx 19) (Fx 3)
    $g.DrawPath($pen, $lijf)
    $g.DrawRectangle($pen, (Fx 280), (Fx 25), (Fx 8), (Fx 7))
    $pen.Dispose(); $lijf.Dispose()
    [System.Windows.Forms.TextRenderer]::DrawText($g, (T 'USB-stick nodig' 'USB stick needed'), $script:LetterOog, (New-Object System.Drawing.Rectangle((Px 316), (Px 12), (Px 220), (Px 16))), $Grijs, $vlag)
    $advies = if ($t.Bezig) { '…' } else { $t.Advies }
    [System.Windows.Forms.TextRenderer]::DrawText($g, $advies, $script:LetterTitel, (New-Object System.Drawing.Rectangle((Px 316), (Px 29), (Px 220), (Px 26))), $Inkt, $vlag)
    if (-not $t.Bezig -and $t.Stick) {
        [System.Windows.Forms.TextRenderer]::DrawText($g, $t.Stick, $script:LetterNoot, (New-Object System.Drawing.Rectangle((Px 316), (Px 55), (Px 222), (Px 16))), $Grijs, $vlag)
    }
}

# --- het info-scherm 'Wat gaat er niet mee?' --------------------------------------
# Een eigen venster met een boom: wat jij uitsloot (per regel welke mappen en bestanden, hoeveel en hoe groot), wat je
# uitvinkte, en wat BugOS Switch nooit meeneemt. Het zoeken loopt naast het venster (een groot project duurt even).
$script:InfoVenster = $null

function Takje($ouder, [string] $tekst, $kleur = $null) {
    # Een takje in de boom van het info-scherm, in gewone letters (de boom zelf is vet).
    $n = New-Object System.Windows.Forms.TreeNode($tekst)
    $n.NodeFont = $script:LetterGewoon
    if ($kleur) { $n.ForeColor = $kleur }
    [void]$ouder.Nodes.Add($n)
    return $n
}

function Nieuw-InfoVenster {
    $v = New-Object System.Windows.Forms.Form
    $v.Text = (T 'Wat gaat er niet mee?' 'What does not go along?')
    $v.AutoScaleMode = 'None'
    $v.Font = $script:LetterGewoon
    $v.ClientSize = New-Object System.Drawing.Size((Px 640), (Px 500))
    $v.StartPosition = 'CenterParent'
    $v.FormBorderStyle = 'FixedDialog'
    $v.MaximizeBox = $false; $v.MinimizeBox = $false; $v.ShowInTaskbar = $false
    $v.BackColor = $Achter; $v.ForeColor = $Inkt
    try { $v.Icon = $form.Icon } catch { Write-Verbose 'Geen icoon.' }
    [void](Nieuw-Etiket $v (T 'Wat gaat er niet mee?' 'What does not go along?') 32 24 576 32 $script:LetterTitel $Inkt)
    [void](Nieuw-Etiket $v (T 'Wat jij uitsloot, wat je uitvinkte en wat BugOS Switch nooit meeneemt. Op deze computer blijft alles gewoon staan.' 'What you excluded, what you unticked and what BugOS Switch never takes. Everything stays on this computer.') 32 58 576 0 $script:LetterKlein $Grijs)
    # Een dunne lijn om de boom: een vlak in de kleur van de lijn, met de boom er 1 beeldpunt binnen.
    $rand = New-Object System.Windows.Forms.Panel
    Plaats $rand 32 104 576 318
    $rand.BackColor = $Lijn
    $rand.Padding = New-Object System.Windows.Forms.Padding(1)
    $v.Controls.Add($rand)
    $boom = New-Object System.Windows.Forms.TreeView
    $boom.Dock = 'Fill'
    $boom.BorderStyle = 'None'
    $boom.BackColor = $Wit; $boom.ForeColor = $Inkt
    # De boom in vet; elk takje gewoon (een vet takje in een gewone boom valt anders aan het eind weg).
    $boom.Font = $script:LetterVet
    $boom.ShowLines = $false
    $boom.FullRowSelect = $true
    $boom.HideSelection = $true
    $boom.ItemHeight = Px 26
    $boom.Indent = Px 20
    $boom.ShowNodeToolTips = $true
    # (Met [NullString]::Value: een gewone $null wordt hier een lege tekst, en die zet de stijl van Windows juist uit.)
    $boom.Add_HandleCreated({ try { [void][BugOS.Thema]::SetWindowTheme($this.Handle, 'Explorer', [NullString]::Value) } catch { Write-Verbose 'Geen Verkenner-stijl.' } })
    $rand.Controls.Add($boom)
    $balk = Nieuw-Balk 32 438 300 $v
    $balk.Visible = $false
    $dicht = Nieuw-Knop (T 'Sluiten' 'Close') 488 436 120 'hoofd' $v
    $dicht.Add_Click({ $this.FindForm().Close() })
    $v.AcceptButton = $dicht; $v.CancelButton = $dicht
    # De knop heeft de focus, niet de boom: dan staat er geen blauwe regel bovenaan.
    $v.ActiveControl = $dicht
    $v.Tag = @{ Boom = $boom; Balk = $balk }
    $script:InfoVenster = $v

    # 1. Wat jij uitsloot: eerst 'even zoeken', het werk ernaast vult het in.
    $regels = New-Object System.Windows.Forms.TreeNode((T "Wat jij uitsloot (Niet mee)" 'What you excluded (Not taken)'))
    [void]$boom.Nodes.Add($regels)
    if ($script:Uitsluiten.Count -eq 0) {
        [void](Takje $regels (T 'Geen regels: alles in de mappen met een vinkje gaat mee.' 'No rules: everything in the ticked folders goes along.') $Grijs)
    } else {
        [void](Takje $regels (T 'Even zoeken…' 'Searching…') $Grijs)
        $balk.Visible = $true
        Start-Werk -Balk $balk -Mee @{ ExtraMappen = @($script:ExtraMappen); CloudMee = $true } -Werk {
            [pscustomobject]@{ Regels = @(Get-Uitgesloten) }
        } -Klaar {
            param($staat)
            $v = $script:InfoVenster
            if (-not $v -or $v.IsDisposed) { return }
            $v.Tag.Balk.Visible = $false
            $knoop = $v.Tag.Boom.Nodes[0]
            $knoop.Nodes.Clear()
            $u = @($staat.Uitkomst)[-1]
            if ($staat.Fout -or -not $u) { [void](Takje $knoop ((T 'Zoeken lukte niet: ' 'Searching did not work: ') + $staat.Fout) $Fout); return }
            foreach ($r in @($u.Regels | Where-Object { $_ })) {
                $delen = @()
                if ($r.Mappen -gt 0) { $delen += $(if ($r.Mappen -eq 1) { T '1 map' '1 folder' } else { T "$($r.Mappen) mappen" "$($r.Mappen) folders" }) }
                if ($r.Bestanden -gt 0) { $delen += $(if ($r.Bestanden -eq 1) { T '1 bestand' '1 file' } else { T "$($r.Bestanden) bestanden" "$($r.Bestanden) files" }) }
                $wat = if ($delen.Count -gt 0) { ($delen -join (T ' en ' ' and ')) + ', ' + (Tekst-Grootte $r.Bytes) } else { T 'niets gevonden' 'nothing found' }
                # Een hele plek kort (…\Projecten\Oud); de hele plek staat in de tooltip.
                $naam = $r.Regel
                if ($r.Soort -eq 'plek') { $naam = '…\' + (Split-Path (Split-Path $r.Regel -Parent) -Leaf) + '\' + (Split-Path $r.Regel -Leaf) }
                $tak = Takje $knoop "$naam   —   $wat"
                $tak.NodeFont = $script:LetterVet
                $tak.ToolTipText = $r.Regel
                foreach ($plek in $r.Plekken) {
                    $extra = if ($plek.Map) { T "  (map, $(Tekst-Grootte $plek.Bytes))" "  (folder, $(Tekst-Grootte $plek.Bytes))" } else { "  ($(Tekst-Grootte $plek.Bytes))" }
                    $kort = if ($plek.PSObject.Properties['Kort']) { $plek.Kort } else { $plek.Pad }
                    $blad = Takje $tak ($kort + $extra)
                    $blad.ToolTipText = $plek.Pad
                }
                $rest = $r.Mappen + $r.Bestanden - $r.Plekken.Count
                if ($rest -gt 0) { [void](Takje $tak (T "… en nog $rest" "… and $rest more") $Grijs) }
                # Een paar plekken: meteen open. Veel: dicht (klik op de regel om ze te zien).
                if ($r.Plekken.Count -le 20) { $tak.Expand() }
            }
            $knoop.Expand()
        }
    }
    # 2. Wat je uitvinkte (de namen zoals op de pagina).
    $uitgevinkt = New-Object System.Windows.Forms.TreeNode((T 'Wat je uitvinkte' 'What you unticked'))
    [void]$boom.Nodes.Add($uitgevinkt)
    $namen = @()
    foreach ($s in @($script:NietMee)) {
        $d = @($script:Overzicht | Where-Object { $_ -and $_.Sleutel -eq $s }) | Select-Object -First 1
        if ($d) { $namen += $d.Naam } elseif ($s -like 'map:*') { $namen += (Get-MapNaam $s.Substring(4)) } elseif ($s -like 'extra:*') { $namen += $s.Substring(6) }
    }
    if ($namen.Count -eq 0) { [void](Takje $uitgevinkt (T 'Niets: alles met een vinkje gaat mee.' 'Nothing: everything ticked goes along.') $Grijs) }
    foreach ($n in ($namen | Sort-Object)) { [void](Takje $uitgevinkt $n) }
    # 3. Wat nooit meegaat (zo werkt BugOS Switch; FORMAT.md).
    $nooit = New-Object System.Windows.Forms.TreeNode((T 'Gaat nooit mee' 'Never goes along'))
    [void]$boom.Nodes.Add($nooit)
    foreach ($regel in @(
        (T 'Wachtwoorden van wifi, browsers en Windows (BugOS vraagt ze opnieuw).' 'Passwords of Wi-Fi, browsers and Windows (BugOS asks again).'),
        (T 'Cookies, open tabbladen en inlog-sessies van je browsers.' 'Cookies, open tabs and sign-in sessions of your browsers.'),
        (T 'Browsercache en Firefox-mappen boven 300 MB.' 'Browser cache and Firefox folders over 300 MB.'),
        (T 'ImapMail van Thunderbird: Thunderbird haalt je mail opnieuw op.' 'Thunderbird ImapMail: Thunderbird fetches your mail again.'),
        (T "De programma's zelf: alleen een lijstje; BugOS stelt apps voor." 'The programs themselves: only a list; BugOS suggests apps.'),
        (T 'Lettertypen van Windows zelf (die zijn van Microsoft).' 'Fonts of Windows itself (they belong to Microsoft).'),
        (T 'desktop.ini en Thumbs.db: hulpbestanden van Windows.' 'desktop.ini and Thumbs.db: helper files of Windows.'),
        (T 'Koppelingen naar andere mappen (zoals Mijn muziek).' 'Links to other folders (like My Music).'))) {
        [void](Takje $nooit $regel)
    }
    $boom.ExpandAll()
    if ($boom.Nodes.Count -gt 0) { $boom.Nodes[0].EnsureVisible() }
    return $v
}

function Toon-NietMeeInfo {
    $v = Nieuw-InfoVenster
    try { [void]$v.ShowDialog($form) } finally { $script:InfoVenster = $null; $v.Dispose() }
}

$script:Pagina = 0
$script:W = @{}   # knoppen en vakjes die een klik later nog nodig heeft
$Paginas = @()

# --- Pagina 0: welkom -------------------------------------------------------
$Paginas += {
    $kop.Text = (T 'Welkom bij BugOS Switch' 'Welcome to BugOS Switch')
    $y = Nieuw-Tekst (T 'Dit programma helpt je van Windows over te stappen op BugOS:' 'This program helps you move from Windows to BugOS:') 0
    $y += 14
    # Eén stick voor alles (wens van de eigenaar, 2026-11-30): eerst kiezen wat meegaat, dan weet je hoe groot de stick
    # moet zijn; dan BugOS op de stick, en dan je bestanden erbij. Waar BugOS komt, kies je pas bij het installeren.
    $y += (Nieuw-Rij 'nummer' (T 'Controleren' 'Check') (T 'Kan je computer BugOS aan? Dat zie je meteen.' 'Can your computer run BugOS? You see it right away.') $y '1') + 10
    $y += (Nieuw-Rij 'nummer' (T 'Kies wat meegaat' 'Choose what to take') (T 'Mappen, bladwijzers, instellingen. Je ziet meteen hoe groot je USB-stick moet zijn.' 'Folders, bookmarks, settings. You see right away how big your USB stick must be.') $y '2') + 10
    $y += (Nieuw-Rij 'nummer' (T 'USB-stick maken' 'Make USB stick') (T 'BugOS op de stick. Daarvan start je straks je computer.' 'BugOS on the stick. You start your computer from it later.') $y '3') + 10
    [void](Nieuw-Rij 'nummer' (T 'Bestanden meenemen' 'Take your files') (T 'Je bestanden op diezelfde stick. BugOS zet ze straks terug.' 'Your files on that same stick. BugOS puts them back later.') $y '4')
}

# --- Pagina 1: controle -----------------------------------------------------
$script:ControleUitslag = $null
$Paginas += {
    $kop.Text = (T 'Kan mijn computer BugOS aan?' 'Can my computer run BugOS?')
    function script:Toon-Controle($uitslag) {
        $y = 0
        foreach ($r in @($uitslag)) {
            $soort = if (-not $r.Ok) { 'fout' } elseif ($r.Waarschuwing) { 'let_op' } else { 'goed' }
            $y += (Nieuw-Rij $soort $r.Naam $r.Tekst $y) + 10
        }
    }
    if ($script:ControleUitslag) { Toon-Controle $script:ControleUitslag; return }
    # Kijken duurt een paar seconden (Windows vragen naar geheugen, videokaart, BitLocker): ernaast, met een balk.
    $script:W.controleLabel = Nieuw-Label (T 'Even kijken naar je computer…' 'Looking at your computer…') 0 26 $Grijs
    $script:W.controleBalk = Nieuw-Balk 0 34 ($script:Breedte - 4) $vlak
    Start-Werk -Werk { Get-Controle } -Balk $script:W.controleBalk -Klaar {
        param($staat)
        $script:W.controleLabel.Visible = $false; $script:W.controleBalk.Visible = $false
        if ($staat.Fout) {
            [void](Nieuw-Rij 'fout' (T 'Kijken lukte niet' 'Checking did not work') $staat.Fout 0)
            return
        }
        $script:ControleUitslag = @($staat.Uitkomst)
        Toon-Controle $script:ControleUitslag
    }
}

# --- Pagina 2: meenemen -----------------------------------------------------
$Paginas += {
    $kop.Text = (T 'Je bestanden meenemen' 'Take your files with you')
    # In gewone woorden wat er mee gaat (formaat 2, zie FORMAT.md), en heel duidelijk dat wachtwoorden NOOIT
    # meegaan: dat is de keuze van de eigenaar, en mensen moeten weten dat ze hun wifi-wachtwoord nog één keer nodig
    # hebben. Kort gehouden (de rij 'andere mappen' kwam erbij), zodat de pagina ook op 150% zonder schuifbalk past.
    # Geen woorden met een koppelteken aan het eind van de zin: Windows brak 'wifi-namen' af als 'wifi' + '-namen' (en
    # een koppelteken dat niet afbreekt, U+2011, tekent Windows Forms als 'wifi- namen').
    # De grootte staat in een eigen label: die komt uit 'Kies wat meegaat' (of wordt hier even uitgerekend).
    # Waar de kopie heen gaat, kies je niet meer: altijd de BugOS-stick uit de vorige stap (wens van de eigenaar,
    # 2026-11-30: één stick voor alles). Geen lijstje met schijven dus, en ook geen 'dit mag je overslaan' meer
    # bovenaan: of Windows blijft, kies je pas bij het installeren. Wil je niets meenemen, dan klik je gewoon op Volgende.
    $y = Nieuw-Tekst (T 'Een kopie van je spullen op je BugOS-stick. Na het installeren zet BugOS ze terug. Hoeft er niets mee? Klik dan op Volgende.' 'A copy of your things on your BugOS stick. After installing, BugOS puts them back. Nothing to take? Then click Next.') 0
    $script:W.groot = Nieuw-Label (T 'Wat gaat er mee (even rekenen…)' 'What goes along (working it out…)') ($y + 8) 24 $null -Vet
    $y = Nieuw-Tekst (T "Wat je in stap $(Get-StapNr 'kiezen') koos (Terug om het te veranderen). Nooit wachtwoorden." "What you chose in step $(Get-StapNr 'kiezen') (Back to change it). Never passwords.") ($y + 32) $Grijs -Klein
    $y = Nieuw-Stap '1' (T 'Waar het heen gaat' 'Where it goes') ($y + 12)
    # De BugOS-stick die nu in de computer zit (de schijf BUGOS met de map LiveOS). Al = er staat al een kopie van een
    # eerdere keer; die wordt bijgewerkt (U286: wat er al staat, telt mee bij 'past het').
    $script:W.doel = $null
    $stick = Get-BugOSStickVolume
    if ($stick) {
        # Max: wat er hooguit vrij kan komen voor je bestanden (de hele schijf BUGOS min BugOS zelf). Past het daar niet
        # in, dan is de stick hoe dan ook te klein, ook als er al een kopie van een eerdere keer op staat.
        $squash = 0L
        try { $squash = [int64](Get-Item -LiteralPath "$($stick.Letter)\LiveOS\squashfs.img").Length } catch { $squash = 0L }
        $script:W.doel = [pscustomobject]@{ Letter = $stick.Letter; Vrij = $stick.Vrij; Max = [int64]($stick.Grootte - $squash)
                                            Al = (Test-Path -LiteralPath "$($stick.Letter)\BugOS-Switch\bugos-switch.json") }
        $script:W.doelLabel = Nieuw-Label (T "Je BugOS-stick ($($stick.Letter)), in de map BugOS-Switch. $(Tekst-Grootte $stick.Vrij) vrij." "Your BugOS stick ($($stick.Letter)), in the folder BugOS-Switch. $(Tekst-Grootte $stick.Vrij) free.") ($y + 6) 0 $Inkt
        $onder = $y + 6 + [math]::Ceiling($script:W.doelLabel.Height / $script:Schaal)
    } else {
        # Geen BugOS-stick: zeg waar hij vandaan komt (de stap ervoor), op de plek waar je kijkt.
        # Its height follows the text at its real width (next to the button): a fixed height cut the last line off.
        $geen = T "Geen BugOS-stick gevonden. Steek hem erin, of maak hem in stap $(Get-StapNr 'stick'). Klik daarna op Opnieuw kijken." "No BugOS stick found. Plug it in, or make it in step $(Get-StapNr 'stick'). Then click Look again."
        $hoog = [math]::Max(44, (Meet-Hoogte $geen $script:LetterGewoon ($script:Breedte - 176)) + 8)
        $script:W.doelLabel = Nieuw-Label $geen ($y + 6) $hoog $LetOp
        $script:W.doelLabel.Width = Px ($script:Breedte - 176)
        [void](Nieuw-OpnieuwKnop ($script:Breedte - 160) ($y + 4))
        $onder = $y + 6 + $hoog
    }
    # Past het op de stick? (Een hint; vlak voor het kopiëren rekenen we het nog precies na.)
    $script:W.past = Nieuw-Label '' ($onder + 8) 36 $Grijs -Klein
    $y = Nieuw-Stap '2' (T 'Kopiëren' 'Copy') ($onder + 48)
    $script:W.knop = Nieuw-Knop (T 'Bestanden kopiëren' 'Copy files') 0 $y 220 'hoofd'
    $script:W.kopieStop = Nieuw-StopKnop 232 $y
    $script:W.totaal = $null
    # script: zodat de knoppen en het werk (die later draaien, buiten deze pagina) de functies ook vinden.
    function script:Zet-Past {
        # Past wat meegaat op de BugOS-stick? Met dezelfde marge als de kaart op 'Kies wat meegaat'.
        $l = $script:W.past
        $s = $script:W.doel
        if (-not $s -or $null -eq $script:W.totaal) { $l.Text = ''; return }
        $nodig = [int64]$script:W.totaal
        if ($s.Vrij -ge ([double]$nodig * 1.10 + 256MB)) {
            $l.ForeColor = $Goed
            $l.Text = T "Past: er is $(Tekst-Grootte $s.Vrij) vrij, en er moet $(Tekst-Grootte $nodig) op." "Fits: $(Tekst-Grootte $s.Vrij) is free, and $(Tekst-Grootte $nodig) must go on it."
        } elseif ($s.Al -and $s.Max -ge ([double]$nodig * 1.10 + 256MB)) {
            # Er staat al een kopie: die wordt bijgewerkt, dus 'vrij' zegt te weinig. Alleen als het op een lege stick
            # (min BugOS) zou passen; anders is hij hoe dan ook te klein (zie hieronder).
            $l.ForeColor = $Grijs
            $l.Text = T 'Hier staat al een kopie van een eerdere keer; die wordt bijgewerkt. Of het past, rekenen we na als je op Kopiëren klikt.' 'There is already a copy from an earlier time here; it gets updated. Whether it fits, we check when you click Copy.'
        } elseif ($s.Vrij -ge $nodig) {
            $l.ForeColor = $LetOp
            $l.Text = T "Krap: er is $(Tekst-Grootte $s.Vrij) vrij, en er moet $(Tekst-Grootte $nodig) op. Het past misschien net." "Tight: $(Tekst-Grootte $s.Vrij) is free, and $(Tekst-Grootte $nodig) must go on it. It may just fit."
        } else {
            $l.ForeColor = $LetOp
            # Te klein: zeg wat je kunt doen. Iets uitzetten in 'Kies wat meegaat', of een grotere stick (die moet dan
            # opnieuw gemaakt worden, dus de maat inclusief BugOS zelf).
            $l.Text = T "Te klein: er is $(Tekst-Grootte $s.Vrij) vrij, en er moet $(Tekst-Grootte $nodig) op. Zet in stap $(Get-StapNr 'kiezen') iets uit, of gebruik een stick van minstens $(Get-UsbAdvies $nodig (Get-BugOSRuimte)) GB." "Too small: $(Tekst-Grootte $s.Vrij) is free, and $(Tekst-Grootte $nodig) must go on it. Untick something in step $(Get-StapNr 'kiezen'), or use a stick of at least $(Get-UsbAdvies $nodig (Get-BugOSRuimte)) GB."
        }
    }
    function script:Zet-Grootte {
        $script:W.groot.Text = if ($null -eq $script:W.totaal) { T 'Wat gaat er mee' 'What goes along' } else { T "Wat gaat er mee ($(Tekst-Grootte ([int64]$script:W.totaal)))" "What goes along ($(Tekst-Grootte ([int64]$script:W.totaal)))" }
        Zet-Past
    }
    # De grootte: al uitgerekend op 'Kies wat meegaat' (voor deze extra mappen en regels)? Dan meteen. Anders hier, naast
    # het venster (bij veel foto's kan dat een halve minuut duren).
    if ($null -ne $script:Overzicht -and $script:OverzichtVoor -eq (Get-OverzichtSleutel)) {
        $script:W.totaal = Get-GekozenTotaal
        Zet-Grootte
    } else {
        Start-Werk -Werk { Get-MeeneemGrootte } -Mee @{ ExtraMappen = @($script:ExtraMappen); CloudMee = $script:CloudMee } -Klaar {
            param($staat)
            if (-not $staat.Fout) { $script:W.totaal = [int64](@($staat.Uitkomst)[-1]) }
            Zet-Grootte
        }
    }
    $script:W.balk = Nieuw-Balk 0 ($y + 52) ($script:Breedte - 4) $vlak
    $script:W.balk.Visible = $false
    $script:W.status = Nieuw-Label '' ($y + 66) 60 $Grijs
    $script:W.knop.Add_Click({
        $status = $script:W.status
        if (-not $script:W.doel) { Toon (T "Steek eerst je BugOS-stick in (of maak hem in stap $(Get-StapNr 'stick')), en klik op Opnieuw kijken." "Plug in your BugOS stick first (or make it in step $(Get-StapNr 'stick')), then click Look again."); return }
        $letter = $script:W.doel.Letter + '\'
        # Een extra map die op de stick zelf staat, kan niet naar de stick gekopieerd worden.
        foreach ($e in @($script:ExtraMappen)) {
            if ((Test-Mee "extra:$e") -and ($e + '\').StartsWith($letter, [StringComparison]::OrdinalIgnoreCase)) {
                Toon (T "De map '$(Split-Path $e -Leaf)' staat op de stick zelf. Zet die map uit in stap $(Get-StapNr 'kiezen')." "The folder '$(Split-Path $e -Leaf)' is on the stick itself. Untick that folder in step $(Get-StapNr 'kiezen').") 'Warning'
                return
            }
        }
        $status.ForeColor = $Grijs
        Toon-Onderaan $status
        # Stap 1 (ernaast): kijken wat er mee gaat. OneDrive-bestanden tellen, FAT32 en de vrije ruimte.
        Start-Werk -Blokkeer -Balk $script:W.balk -Label $status -Tekst (T 'Even kijken wat er mee gaat…' 'Checking what goes along…') -Mee @{ ExtraMappen = @($script:ExtraMappen); Letter = $letter } -Werk {
            $letter = $Mee.Letter
            $cloud = Get-CloudBestanden
            $fs = ''
            try { $fs = (Get-Volume -DriveLetter $letter.Substring(0, 1) -ErrorAction Stop).FileSystem } catch { $fs = '' }
            $groot4 = @()
            if ($fs -eq 'FAT32') { $groot4 = @(Get-TeGrootVoorFat32 | ForEach-Object { $_.Name }) }
            $al = 0L
            if (Test-Path -LiteralPath "$($letter)BugOS-Switch") { $al = [int64](Get-ChildItem -LiteralPath "$($letter)BugOS-Switch" -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }
            # Wat er van een eerdere keer op de schijf staat en nu niet meer mee moet (de vraag komt zo).
            $resten = @(Get-OudeResten "$($letter)BugOS-Switch")
            [pscustomobject]@{ Cloud = $cloud; Fs = $fs; Groot4 = $groot4; Vrij = [int64](Get-PSDrive $letter.Substring(0, 1)).Free; Al = $al; Resten = $resten }
        } -Klaar {
            param($staat)
            $status = $script:W.status
            if ($staat.Fout) { $script:W.balk.Visible = $false; $status.Text = ''; Toon $staat.Fout 'Error'; return }
            $u = @($staat.Uitkomst)[-1]
            $letter = $script:W.doel.Letter + '\'
            # Van een eerdere keer: wat nu niet meer mee moet, gaat van de schijf (anders zet BugOS het straks toch terug).
            # Weghalen is iets anders dan kopiëren: eerst vragen, met een paar namen erbij.
            $resten = @($u.Resten | Where-Object { $_ })
            if ($resten.Count -gt 0) {
                $basis = "$($letter)BugOS-Switch\"
                $namen = (@($resten | Select-Object -First 3 | ForEach-Object { $_.Substring([math]::Min($_.Length, $basis.Length)) }) -join ', ')
                if ($resten.Count -gt 3) { $namen += (T " en nog $($resten.Count - 3)" " and $($resten.Count - 3) more") }
                if (-not (Vraag (T "Van een eerdere keer staat er op deze schijf nog iets dat nu niet meer meegaat: $namen.`n`nDat haal ik van de schijf (alleen uit de map BugOS-Switch), zodat BugOS het straks niet terugzet. Op deze computer blijft alles gewoon staan. Doorgaan?" "From an earlier time this drive still holds something that no longer goes along: $namen.`n`nI will remove that from the drive (only from the BugOS-Switch folder), so BugOS does not put it back later. Everything stays on this computer. Continue?"))) {
                    $script:W.balk.Visible = $false; $status.Text = ''; return
                }
            }
            # OneDrive (E): staan er bestanden alleen in de cloud? Vraag het VOORAF: eerst downloaden (kan lang duren en
            # vraagt internet), of laten staan (dan zegt BugOS straks welke het waren).
            $script:Cloud = $u.Cloud
            $script:CloudMee = $true
            if ($script:Cloud.Aantal -gt 0) {
                $cgb = [math]::Round($script:Cloud.Bytes / 1GB, 1)
                $script:CloudMee = Vraag (T "$($script:Cloud.Aantal) bestanden ($cgb GB) staan alleen in OneDrive, niet op deze computer. Zal Windows ze eerst downloaden, zodat ze ook meegaan? Dat kan even duren.`n`nKies je Nee, dan blijven ze in OneDrive. In BugOS open je ze dan via onedrive.live.com." "$($script:Cloud.Aantal) files ($cgb GB) are only in OneDrive, not on this computer. Should Windows download them first, so they come along too? That can take a while.`n`nIf you choose No, they stay in OneDrive. In BugOS you open them at onedrive.live.com.")
            }
            # FAT32 (E): bestanden van 4 GB of groter passen niet op zo'n stick. Zeg het nu, niet halverwege.
            $groot4 = @($u.Groot4)
            if ($u.Fs -eq 'FAT32' -and $groot4.Count -gt 0) {
                $namen = ($groot4 | Select-Object -First 3) -join ', '
                if (-not (Vraag (T "Deze schijf (FAT32) kan geen bestanden van 4 GB of groter bewaren. $($groot4.Count) bestand(en) passen er dus niet op, zoals: $namen.`n`nGebruik je liever een andere schijf (exFAT of NTFS)? Kies dan Nee. Kies Ja om zonder die bestanden door te gaan." "This drive (FAT32) cannot hold files of 4 GB or more. $($groot4.Count) file(s) will not fit, such as: $namen.`n`nWould you rather use another drive (exFAT or NTFS)? Choose No. Choose Yes to continue without those files."))) {
                    $script:W.balk.Visible = $false; $status.Text = ''; return
                }
            }
            $script:W.knop.Enabled = $false
            # Stap 2 (ernaast): uitrekenen of het past, en dan kopiëren. Wat er al in BugOS-Switch staat (een eerdere
            # keer), hoeft er niet nog een keer bij (U286).
            Start-Werk -Blokkeer -Balk $script:W.balk -Label $status -Tekst (T 'Uitrekenen hoeveel ruimte er nodig is…' 'Working out how much space is needed…') -TerugVars @('Deels', 'FirefoxOverslagen') -StopKnop $script:W.kopieStop -Mee @{ ExtraMappen = @($script:ExtraMappen); CloudMee = $script:CloudMee; Cloud = $script:Cloud; Letter = $letter; Vrij = $u.Vrij; Al = $u.Al } -Werk {
                $nodig = Get-MeeneemGrootte
                if ($Mee.Vrij + $Mee.Al -lt $nodig) { return [pscustomobject]@{ TeKlein = $true; Nodig = $nodig; Heb = ($Mee.Vrij + $Mee.Al); NogVrij = 0L } }
                $null = Invoke-Meenemen $Mee.Letter $Voortgang
                [pscustomobject]@{ TeKlein = $false; Nodig = $nodig; Heb = 0L; NogVrij = [int64](Get-PSDrive $Mee.Letter.Substring(0, 1)).Free }
            } -Klaar {
                param($staat)
                $status = $script:W.status
                $script:W.knop.Enabled = $true
                $script:W.balk.Visible = $false
                if ($staat.Gestopt) { $status.ForeColor = $LetOp; $status.Text = (T 'Gestopt. Wat al gekopieerd is, blijft op de schijf staan; klik nog eens op Bestanden kopiëren om verder te gaan.' 'Stopped. What was already copied stays on the drive; click Copy files again to carry on.'); return }
                if ($staat.Fout) { $status.Text = ''; Toon $staat.Fout 'Error'; return }
                $u = @($staat.Uitkomst)[-1]
                if ($u.TeKlein) {
                    # Precies zeggen hoeveel er nodig is en hoeveel er is, en wat je kunt doen: iets uitzetten, of een
                    # grotere stick (met BugOS erbij, want die moet dan opnieuw gemaakt worden).
                    $status.Text = ''
                    Toon (T "Er is niet genoeg ruimte op je BugOS-stick: er moet $([math]::Round($u.Nodig / 1GB, 1)) GB op, en er is $([math]::Round($u.Heb / 1GB, 1)) GB. Zet in stap $(Get-StapNr 'kiezen') iets uit, of gebruik een stick van minstens $(Get-UsbAdvies $u.Nodig (Get-BugOSRuimte)) GB (die maak je in stap $(Get-StapNr 'stick'))." "Not enough space on your BugOS stick: $([math]::Round($u.Nodig / 1GB, 1)) GB must go on it, and there is $([math]::Round($u.Heb / 1GB, 1)) GB. Untick something in step $(Get-StapNr 'kiezen'), or use a stick of at least $(Get-UsbAdvies $u.Nodig (Get-BugOSRuimte)) GB (you make it in step $(Get-StapNr 'stick')).") 'Warning'
                    return
                }
                $deels = @($staat.Terug['Deels'] | Where-Object { $_ })
                $firefox = @($staat.Terug['FirefoxOverslagen'] | Where-Object { $_ })
                # Een paar heel grote mappen van Firefox (meestal opslag van websites) bleven thuis: even zeggen.
                $ffTekst = ''
                if ($firefox.Count -gt 0) { $ffTekst = T "Uit Firefox bleven een paar heel grote mappen thuis ($($firefox -join ', ')); websites maken die vanzelf opnieuw." "A few very large Firefox folders stayed behind ($($firefox -join ', ')); websites make them again by themselves." }
                $script:BestandenMee = $true
                Zet-Gedaan 'bestanden'
                if ($deels.Count -eq 0) {
                    $letter = $script:W.doel.Letter
                    $tekst = T "Ze staan op je BugOS-stick ($letter), in de map BugOS-Switch. Op deze computer is niets veranderd.`n`nLaat de stick erin: daarmee installeer je BugOS, en daarna zet je alles terug met 'Haal alles van je oude pc'." "They are on your BugOS stick ($letter), in the folder BugOS-Switch. Nothing changed on this computer.`n`nKeep the stick in: you install BugOS with it, and afterwards you put everything back with 'Bring everything from your old PC'."
                    if ($ffTekst) { $tekst += "`n`n" + $ffTekst }
                    Toon-Klaar (T 'Je bestanden staan klaar' 'Your files are ready') $tekst (T 'Verder: zo installeer je' 'Next: how to install')
                    return
                }
                if ($deels.Count -gt 0 -and $u.NogVrij -lt 64MB) {
                    # Vol geraakt (kleine bestanden nemen op een grote stick meer ruimte in dan ze groot zijn) (U288).
                    $status.Text = (T "De schijf is vol geraakt: niet alles kon mee. Zet in stap $(Get-StapNr 'kiezen') iets uit en klik nog een keer, of gebruik een grotere stick." "The drive got full: not everything could be copied. Untick something in step $(Get-StapNr 'kiezen') and click again, or use a bigger stick.")
                    $status.ForeColor = $Fout
                } elseif ($deels.Count -gt 0) {
                    $welke = @($deels | ForEach-Object { Get-MapNaam $_ }) -join ', '
                    $status.Text = (T "Klaar, maar een paar bestanden uit $welke konden niet mee (bijv. open in een programma, groter dan 4 GB, of alleen in OneDrive). Sluit je programma's en klik nog een keer: wat er al staat, gaat sneller." "Done, but a few files from $welke could not be copied (e.g. open in a program, larger than 4 GB, or only in OneDrive). Close your programs and click again: what is already there goes faster.") + ' ' + (T 'Welke bestanden het zijn, staat op de stick in BugOS-Switch\copy-log.txt.' 'Which files they are is on the stick, in BugOS-Switch\copy-log.txt.')
                    $status.ForeColor = $LetOp
                }
                if ($ffTekst) { $status.Text += ' ' + $ffTekst }
            }
        }
    })
}

# --- Pagina 3: zo installeer je ---------------------------------------------
# De laatste pagina. Hier stonden vroeger ook 'Waar komt BugOS?' (in plaats van Windows, ernaast of op een andere
# schijf) en 'Ruimte maken' (Windows kleiner maken). Die zijn weg (wens van de eigenaar, 2026-11-30): de keuze veranderde
# onderweg het aantal stappen ('stap 2 van 6', later 'stap 4 van 5'), en het installatieprogramma op de stick kan het
# zelf, ook Windows kleiner maken ('Eerst ruimte maken'). Deze pagina noemt de keuzes zoals het installatieprogramma ze
# noemt (iso_live/src/bugos_webui.py): 'Share the disk with Windows or another system', 'Use the whole disk' and
# 'Choose another disk' (Dutch: 'De schijf delen met Windows of een ander systeem', 'De hele schijf gebruiken', 'Een andere
# schijf kiezen').
$script:BestandenMee = $false   # gezet door 'Bestanden meenemen' zodra je bestanden op de stick staan
# Steps with real work (the stick, your files) get a check mark in the step list only when it was done.
$script:Gedaan = New-Object 'System.Collections.Generic.HashSet[string]'
function Zet-Gedaan([string] $blad, [bool] $aan = $true) {
    if ($aan) { [void]$script:Gedaan.Add($blad) } else { [void]$script:Gedaan.Remove($blad) }
    $zij.Invalidate()
}
$Paginas += {
    $kop.Text = (T 'Zo installeer je BugOS' 'This is how you install BugOS')
    $y = 0
    # Geen bestanden meegenomen? Dan vooraan een waarschuwing: met 'De hele schijf gebruiken' ben je ze kwijt.
    if (-not $script:BestandenMee) {
        $y += (Nieuw-Rij 'let_op' (T 'Je bestanden zijn nog niet meegenomen' 'Your files have not been taken along yet') (T "Kies je straks 'De hele schijf gebruiken', dan gaan ze weg. Wil je ze bewaren? Ga terug naar stap $(Get-StapNr 'bestanden')." "If you choose 'Use the whole disk' later, they go away. Want to keep them? Go back to step $(Get-StapNr 'bestanden').") $y) + 12
    }
    $y += (Nieuw-Rij 'nummer' (T 'Start op vanaf de BugOS-stick' 'Start from the BugOS stick') (T "Laat de stick erin en start de computer opnieuw. Druk tijdens het aanzetten op F12, F11, F9 of Esc (verschilt per computer) en kies de USB-stick. Staat hij er twee keer? Kies dan BUGOS START (of 'Partition 1')." "Leave the stick in and restart the computer. While it starts, press F12, F11, F9 or Esc (differs per computer) and choose the USB stick. Is it there twice? Then choose BUGOS START (or 'Partition 1').") $y '1') + 10
    # Waar BugOS komt: de drie keuzes van de oude stap 2, nu met de woorden die je in het installatieprogramma ziet.
    $y += (Nieuw-Rij 'nummer' (T 'Kies waar BugOS komt' 'Choose where BugOS goes') (T "Naast Windows: 'De schijf delen met Windows of een ander systeem' (te weinig plek? Dan maak je Windows daar kleiner). In plaats van Windows: 'De hele schijf gebruiken'. Op een andere schijf: 'Een andere schijf kiezen'." "Next to Windows: 'Share the disk with Windows or another system' (not enough room? Then you make Windows smaller there). Instead of Windows: 'Use the whole disk'. On another disk: 'Choose another disk'.") $y '2') + 10
    [void](Nieuw-Rij 'nummer' (T 'Zet je bestanden terug' 'Put your files back') (T "Open in BugOS 'Haal alles van je oude pc', met de stick erin." "In BugOS, open 'Bring everything from your old PC', with the stick plugged in.") $y '3')
}

# --- Pagina 4: USB-stick ----------------------------------------------------
# Deze stap is verplicht (Test-MagVerder): pas met een BugOS-stick mag je verder. Zit er al een BugOS-stick in (van een
# eerdere keer, of net gemaakt), dan mag je meteen door; opnieuw maken kan altijd.
$script:IsoGekozen = ''
$script:StickKlaar = $false     # er zit een BugOS-stick in (gevonden, of net gemaakt)
$Paginas += {
    $kop.Text = (T 'BugOS op een USB-stick zetten' 'Put BugOS on a USB stick')
    $klaar = Get-BugOSStickVolume
    $script:StickKlaar = [bool]$klaar
    if ($klaar) {
        $y = Nieuw-Tekst (T "Er zit al een BugOS-stick in ($($klaar.Letter)). Klik op Volgende, of maak hem hieronder opnieuw." "There is already a BugOS stick plugged in ($($klaar.Letter)). Click Next, or make it again below.") 0 $Goed
    } else {
        $y = Nieuw-Tekst (T 'Van deze stick start je straks je computer, en je bestanden gaan er ook op. Zonder stick kun je niet verder.' 'You start your computer from this stick later, and your files go on it too. Without a stick you cannot continue.') 0
    }
    $y = Nieuw-Stap '1' (T 'Haal BugOS binnen' 'Get BugOS') ($y + 10)
    $download = Nieuw-Knop (T 'BugOS downloaden' 'Download BugOS') 0 $y 200 'hoofd'
    $kies = Nieuw-Knop (T 'Ik heb al een .iso-bestand…' 'I already have an .iso file…') 212 $y 270
    # Twee regels: de naam van het bestand en wat dat betekent voor de stick.
    $script:W.isoLabel = Nieuw-Label (T 'Nog geen BugOS gekozen.' 'No BugOS chosen yet.') ($y + 48) 40 $Grijs -Klein
    # De balk staat op de plek van de tweede regel: die is er pas als het nakijken of downloaden klaar is.
    $script:W.downloadBalk = Nieuw-Balk 0 ($y + 72) ($script:Breedte - 4) $vlak
    $script:W.downloadBalk.Visible = $false
    $script:W.downloadKnop = $download
    $script:W.downloadStop = Nieuw-StopKnop 212 $y $kies

    function script:Kijk-Iso([string] $pad) {
        # Kan deze ISO op een stick die bruikbaar blijft? Alleen dan: je bestanden moeten er straks bij. Een oudere BugOS
        # (zonder merkteken) nam de hele stick in; die weigeren we nu en we vragen om de nieuwste.
        $script:IsoGekozen = ''
        $script:IsoGrootte = 0L
        $script:W.isoPad = $pad
        $script:W.isoLabel.ForeColor = $Grijs
        $script:W.isoLabel.Text = (T 'Het bestand nakijken…' 'Checking the file…')
        Start-Werk -Blokkeer -Mee @{ Pad = $pad } -Balk $script:W.downloadBalk -Werk {
            $i = Get-IsoStickInfo $Mee.Pad
            [pscustomobject]@{ Bruikbaar = $i.Bruikbaar; Grootte = $i.Grootte }
        } -Klaar {
            param($staat)
            $script:W.downloadBalk.Visible = $false
            if ($staat.Fout) {
                $script:W.isoLabel.Text = (T 'Nog geen BugOS gekozen.' 'No BugOS chosen yet.')
                $script:W.isoLabel.ForeColor = $Grijs
                Toon ((T 'Dit bestand kan ik niet gebruiken: ' 'I cannot use this file: ') + $staat.Fout) 'Warning'
                return
            }
            $u = @($staat.Uitkomst)[-1]
            $pad = $script:W.isoPad
            if (-not $u.Bruikbaar) {
                $script:W.isoLabel.Text = (Split-Path -Leaf $pad) + "`n" + (T "Een oudere BugOS: die neemt de hele stick in, dan passen je bestanden er niet bij. Klik op 'BugOS downloaden' voor de nieuwste." "An older BugOS: it takes the whole stick, so your files would not fit on it. Click 'Download BugOS' for the newest.")
                $script:W.isoLabel.ForeColor = $LetOp
                return
            }
            $script:IsoGekozen = $pad
            $script:IsoGrootte = [int64]$u.Grootte
            Zet-IsoLabel
            # Het BugOS-bestand zelf (een paar GB, meestal in Downloads) hoeft niet mee: één keer vanzelf bij 'Niet mee'.
            # Kan dat niet (het staat niet in een map die meegaat), dan ging het toch al niet mee.
            [void](Voeg-UitRegel $pad -Stil)
            # Met de echte grootte van BugOS weten we nu precies of de gekozen stick groot genoeg is.
            Zet-StickPast
        }
    }
    function script:Zet-IsoLabel {
        # The chosen file and what it means for the stick (also when the page is drawn again: Back, Next, 'Look again').
        # Kijk-Iso only keeps a BugOS that leaves the rest of the stick free for your files.
        $script:W.isoLabel.Text = (Split-Path -Leaf $script:IsoGekozen) + "`n" + (T "Goed: BugOS neemt $(Tekst-Grootte $script:IsoGrootte) in; de rest van de stick blijft vrij voor je bestanden." "Good: BugOS takes $(Tekst-Grootte $script:IsoGrootte); the rest of the stick stays free for your files.")
        $script:W.isoLabel.ForeColor = $Goed
    }
    if ($script:IsoGekozen -and (Test-Path -LiteralPath $script:IsoGekozen)) { Zet-IsoLabel }

    $download.Add_Click({
        $label = $script:W.isoLabel
        Start-Werk -Blokkeer -Balk $script:W.downloadBalk -Label $label -Tekst (T 'BugOS zoeken…' 'Looking for BugOS…') -Werk {
            $soort = Get-IsoSoort
            $gevonden = $null
            try { $gevonden = Get-IsoInfo $soort } catch { $gevonden = $null }
            [pscustomobject]@{ Soort = $soort; Gevonden = $gevonden; Map = (Get-BekendeMap 'Downloads') }
        } -Klaar {
            param($staat)
            $label = $script:W.isoLabel
            $u = @($staat.Uitkomst)[-1]
            if ($staat.Fout -or -not $u -or -not $u.Gevonden) {
                $script:W.downloadBalk.Visible = $false
                $label.Text = (T 'Nog geen bestand gekozen.' 'No file chosen yet.')
                Toon (T 'Er staat nog geen BugOS klaar om te downloaden, of er is geen internet. Probeer het later nog eens.' 'There is no BugOS ready to download yet, or there is no internet. Please try again later.')
                return
            }
            $gevonden = $u.Gevonden
            $groot = [math]::Round((($gevonden.Info.delen | Measure-Object grootte -Sum).Sum) / 1GB, 1)
            $wat = if ($u.Soort -eq 'nvidia') { T 'de versie voor Nvidia-videokaarten' 'the version for Nvidia graphics cards' } else { T 'de gewone versie' 'the normal version' }
            if (-not (Vraag (T "Ik ga $($gevonden.Versie) downloaden ($wat, $groot GB) naar je map Downloads. Dit kan een tijdje duren; je kunt intussen andere programma's gebruiken. Doorgaan?" "I will download $($gevonden.Versie) ($wat, $groot GB) to your Downloads folder. This can take a while; you can use other programs in the meantime. Continue?"))) {
                $script:W.downloadBalk.Visible = $false
                $label.Text = (T 'Nog geen bestand gekozen.' 'No file chosen yet.')
                return
            }
            Start-Werk -Blokkeer -Balk $script:W.downloadBalk -Label $label -Tekst (T 'Downloaden…' 'Downloading…') -StopKnop $script:W.downloadStop -Mee @{ Gevonden = $gevonden; Map = $u.Map } -Werk {
                Save-BugOSIso $Mee.Gevonden $Mee.Map $Voortgang
            } -Klaar {
                param($staat)
                $script:W.downloadBalk.Visible = $false
                if ($staat.Gestopt) {
                    $script:W.isoLabel.Text = (T 'Het downloaden is gestopt. Klik op BugOS downloaden om opnieuw te beginnen.' 'The download was stopped. Click Download BugOS to start again.')
                    $script:W.isoLabel.ForeColor = $LetOp
                    return
                }
                if ($staat.Fout) {
                    $script:W.isoLabel.Text = (T 'Nog geen BugOS gekozen.' 'No BugOS chosen yet.')
                    $script:W.isoLabel.ForeColor = $Grijs
                    Toon $staat.Fout 'Error'
                    return
                }
                Kijk-Iso ([string](@($staat.Uitkomst)[-1]))
            }
        }
    })
    $kies.Add_Click({
        $d = New-Object System.Windows.Forms.OpenFileDialog
        $d.Filter = 'BugOS (*.iso)|*.iso'
        $d.InitialDirectory = Get-BekendeMap 'Downloads'
        if ($d.ShowDialog() -eq 'OK') { Kijk-Iso $d.FileName }
    })

    $y = Nieuw-Stap '2' (T 'Kies je USB-stick' 'Choose your USB stick') ($y + 96)
    $script:W.stick = Nieuw-Lijst $y 300
    $noot = Nieuw-Label (T 'Alles wat er nu op staat, wordt gewist.' 'Everything on it now gets erased.') ($y + 6) 24 $Grijs -Klein
    $noot.Left = Px 312; $noot.Width = Px ($script:Breedte - 312)
    # Onder het lijstje: past BugOS plus wat je in 'Kies wat meegaat' koos op deze stick? Alles komt op één stick, dus
    # dat zeggen we hier al, VOOR er iets gewist wordt (wens van de eigenaar: 'je weet dat ik een 8 GB-stick heb
    # ingeplugd, waarom waarschuw je niet dat er niet genoeg ruimte is?').
    $script:W.stickPast = Nieuw-Label '' ($y + 40) 36 $Grijs -Klein
    $y -= 4
    $lijst = $script:W.stick
    $script:W.sticks = @(Get-UsbSchijven)
    $sticks = $script:W.sticks
    $namen = @($sticks | ForEach-Object { "$($_.FriendlyName)  ($([math]::Round($_.Size / 1GB)) GB)" })
    for ($i = 0; $i -lt $sticks.Count; $i++) {
        # Two sticks with the same name and size: then the disk number tells them apart.
        $tekst = $namen[$i]
        if (@($namen | Where-Object { $_ -eq $tekst }).Count -gt 1) { $tekst += T "  (schijf $($sticks[$i].Number))" "  (disk $($sticks[$i].Number))" }
        [void]$lijst.Items.Add($tekst)
    }
    # One stick: chosen already. Several (a stick and an external disk, say): you choose, so the wrong one is never
    # picked for you (2026-12 review).
    if ($lijst.Items.Count -eq 1) { $lijst.SelectedIndex = 0 } elseif ($lijst.Items.Count -gt 1) {
        $noot.Text = (T 'Kies eerst je stick.' 'Choose your stick first.')
        $noot.ForeColor = $LetOp
    } else {
        # Geen stick: de uitleg naast het lege lijstje (in het lijstje zelf viel hij er half af).
        $lijst.Visible = $false
        $noot.Text = (T 'Geen USB-stick gevonden. Steek er een in en klik op Opnieuw kijken.' 'No USB stick found. Plug one in and click Look again.')
        $noot.ForeColor = $LetOp
        $noot.Left = 0; $noot.Width = Px ($script:Breedte - 176); $noot.Top = Px ($y + 4)
        $noot.Height = Px ([math]::Max(44, (Meet-Hoogte $noot.Text $noot.Font ($script:Breedte - 176)) + 8))
        [void](Nieuw-OpnieuwKnop ($script:Breedte - 160) ($y + 2))
    }
    $y = Nieuw-Stap '3' (T 'Zet BugOS op de stick' 'Put BugOS on the stick') ($y + 92)
    $maak = Nieuw-Knop (T 'BugOS op de stick zetten' 'Put BugOS on the stick') 0 $y 260 'hoofd'
    $script:W.stickBalk = Nieuw-Balk 0 ($y + 54) ($script:Breedte - 4) $vlak
    $script:W.stickBalk.Visible = $false
    $script:W.stickStatus = Nieuw-Label (T 'Dit duurt een paar minuten.' 'This takes a few minutes.') ($y + 70) 84 $Grijs
    # Apart en onderaan, zodat je hem niet verwart met de rode knop: BugOS er weer af halen.
    $y = Nieuw-Tekst (T 'Klaar met BugOS installeren en wil je de stick weer helemaal leeg? Of is hij door een oudere versie in stukken verdeeld?' 'Done installing BugOS and want the stick completely empty again? Or did an older version split it into pieces?') ($y + 160) $Grijs -Klein
    $gewoon = Nieuw-Knop (T 'Stick leeg maken…' 'Empty the stick…') 0 ($y + 6) 220

    function script:Get-StickNodig {
        # Wat er op de stick moet: BugOS zelf (echt of geschat, zie Get-BugOSRuimte) en wat je in 'Kies wat meegaat'
        # aanvinkte (0 als dat nog niet uitgerekend is: dan rekenen we alleen met BugOS).
        return [pscustomobject]@{ Bestanden = [int64](Get-GekozenTotaal); BugOS = [double](Get-BugOSRuimte) }
    }

    function script:Zet-StickPast {
        # De regel onder het lijstje bijwerken voor de gekozen stick (ook na het kiezen van een ISO: dan is BugOS precies).
        $l = $script:W.stickPast
        if (-not $l -or $l.IsDisposed) { return }
        $i = $script:W.stick.SelectedIndex
        if ($i -lt 0 -or $i -ge @($script:W.sticks).Count) { $l.Text = ''; return }
        $s = @($script:W.sticks)[$i]
        $n = Get-StickNodig
        $samen = [int64]([double]$n.Bestanden * 1.10 + 256MB + $n.BugOS)
        if (Test-PastOpStick ([int64]$s.Size) $n.Bestanden $n.BugOS) {
            $l.ForeColor = $Goed
            $l.Text = if ($n.Bestanden -gt 0) {
                T "Past: BugOS en je bestanden (samen zo'n $(Tekst-Grootte $samen)) passen op deze stick." "Fits: BugOS and your files (together about $(Tekst-Grootte $samen)) fit on this stick."
            } else {
                T "Past: BugOS (zo'n $(Tekst-Grootte $samen)) past op deze stick." "Fits: BugOS (about $(Tekst-Grootte $samen)) fits on this stick."
            }
        } else {
            $l.ForeColor = $LetOp
            $l.Text = T "Te klein voor BugOS en je bestanden (samen zo'n $(Tekst-Grootte $samen)). Neem een stick van minstens $(Get-UsbAdvies $n.Bestanden $n.BugOS) GB, of zet in stap $(Get-StapNr 'kiezen') iets uit." "Too small for BugOS and your files (together about $(Tekst-Grootte $samen)). Use a stick of at least $(Get-UsbAdvies $n.Bestanden $n.BugOS) GB, or untick something in step $(Get-StapNr 'kiezen')."
        }
    }
    $script:W.stick.Add_SelectedIndexChanged({ Zet-StickPast })
    Zet-StickPast

    function script:Get-GekozenStick {
        # De stick uit het lijstje. (Een backup die erop staat, blokkeert niet meer: die bewaren we, zie $maak.)
        $sticks = $script:W.sticks
        if ($sticks.Count -eq 0) { Toon (T 'Steek eerst een USB-stick in en klik op Opnieuw kijken.' 'Plug in a USB stick first, then click Look again.'); return $null }
        $i = $script:W.stick.SelectedIndex
        if ($i -lt 0 -or $i -ge $sticks.Count) { Toon (T 'Kies eerst je USB-stick in het lijstje.' 'Choose your USB stick in the list first.'); return $null }
        return $sticks[$i]
    }

    $maak.Add_Click({
        if (-not $script:IsoGekozen) { Toon (T "Haal eerst BugOS binnen (bij 1): druk op 'BugOS downloaden', of kies je .iso-bestand." "Get BugOS first (at 1): press 'Download BugOS', or choose your .iso file."); return }
        $stick = Get-GekozenStick
        if (-not $stick) { return }
        # Te klein voor BugOS plus je bestanden? Dan nu zeggen, voor er iets gewist wordt. Je mag toch door (BugOS zelf
        # past wel: dat keek Get-UsbSchijven na), maar dan weet je dat je bestanden er straks niet allemaal op passen.
        $n = Get-StickNodig
        if ($n.Bestanden -gt 0 -and -not (Test-PastOpStick ([int64]$stick.Size) $n.Bestanden $n.BugOS)) {
            if (-not (Vraag (T "Deze stick ($([math]::Round($stick.Size / 1GB)) GB) is te klein voor BugOS én je bestanden ($(Tekst-Grootte $n.Bestanden)). BugOS past er wel op, maar je bestanden straks niet allemaal.`n`nNeem liever een stick van minstens $(Get-UsbAdvies $n.Bestanden $n.BugOS) GB, of zet in stap $(Get-StapNr 'kiezen') iets uit.`n`nToch BugOS op deze stick zetten?" "This stick ($([math]::Round($stick.Size / 1GB)) GB) is too small for BugOS and your files ($(Tekst-Grootte $n.Bestanden)). BugOS fits, but your files will not all fit later.`n`nBetter use a stick of at least $(Get-UsbAdvies $n.Bestanden $n.BugOS) GB, or untick something in step $(Get-StapNr 'kiezen').`n`nPut BugOS on this stick anyway?"))) { return }
        }
        # Staat er al een backup op (de map BugOS-Switch)? Kijken hoe groot die is en of hij even op deze computer past:
        # naast het venster, want bij een grote backup duurt tellen even.
        $script:W.stickStatus.ForeColor = $Grijs
        Toon-Onderaan $script:W.stickStatus
        $nodigHier = @($script:IsoGekozen, $PSCommandPath) + @($script:ExtraMappen)
        Start-Werk -Blokkeer -Balk $script:W.stickBalk -Label $script:W.stickStatus -Tekst (T 'Even kijken wat er op de stick staat…' 'Checking what is on the stick…') -Mee @{ Nummer = $stick.Number; NodigHier = $nodigHier } -Werk {
            $o = Get-StickOverzicht $Mee.Nummer $Mee.NodigHier
            $oud = @(Get-BewaardeBackups | Select-Object -First 1)
            $oudInfo = $null
            if ($oud.Count -gt 0) { $x = Get-Inhoud $oud[0].FullName; $oudInfo = [pscustomobject]@{ Pad = $oud[0].FullName; Grootte = [int64]$x.Bytes; Datum = $oud[0].LastWriteTime } }
            [pscustomobject]@{ Map = $o.Map; Grootte = $o.Grootte; Computer = $o.Computer; Andere = $o.Andere; AndereBytes = $o.AndereBytes; Botst = @($o.Botst)
                               Oud = $oudInfo; VrijC = [int64](Get-PSDrive C).Free }
        } -Klaar {
            param($staat)
            $script:W.stickBalk.Visible = $false
            $script:W.stickStatus.Text = ''
            if ($staat.Fout) { Toon $staat.Fout 'Error'; return }
            $u = @($staat.Uitkomst)[-1]
            $stick = Get-GekozenStick
            if (-not $stick) { return }
            $n = Get-StickNodig
            # Never wipe the disk that holds something we still need: the BugOS file, a folder you take along, or the
            # Switch itself.
            $botst = @($u.Botst | Where-Object { $_ })
            if ($botst.Count -gt 0) {
                Toon (T "Deze schijf wis ik niet: er staat iets op dat nog nodig is ($($botst -join ', ')). Kies een andere USB-stick, of zet dat eerst op deze computer." "I will not erase this drive: it holds something that is still needed ($($botst -join ', ')). Choose another USB stick, or put that on this computer first.") 'Warning'
                return
            }
            $wis = T "ALLES op '$($stick.FriendlyName)' ($([math]::Round($stick.Size / 1GB)) GB) wordt gewist." "EVERYTHING on '$($stick.FriendlyName)' ($([math]::Round($stick.Size / 1GB)) GB) will be erased."
            # A big disk is often an external hard disk, not a stick: ask the user to look twice.
            if ($stick.Size -gt 300GB) { $wis += ' ' + (T 'Let op: dit is een grote schijf. Weet je zeker dat het je USB-stick is, en geen externe harde schijf?' 'Note: this is a big drive. Are you sure it is your USB stick, and not an external hard disk?') }
            if ($u.Andere -gt 0) { $wis += ' ' + (T "Er staan ook $($u.Andere) andere bestanden op ($(Tekst-Grootte $u.AndereBytes)). Die gaan weg en worden NIET bewaard." "It also holds $($u.Andere) other files ($(Tekst-Grootte $u.AndereBytes)). They go away and are NOT kept.") }
            $bewaar = ''
            if ($u.Map) {
                # Een backup: bewaren als hij op deze computer past (met 2 GB over voor Windows) en straks ook weer naast
                # BugOS op de stick. Anders zeggen we eerlijk dat hij weggaat; je bestanden staan nog op deze computer.
                $opC = $u.VrijC -ge ($u.Grootte + 2GB)
                $terug = Test-PastOpStick ([int64]$stick.Size) $u.Grootte $n.BugOS
                if ($opC -and $terug) {
                    $bewaar = Get-NieuweBewaarMap
                    $wis += ' ' + (T "Je backup die erop staat (de map BugOS-Switch, $(Tekst-Grootte $u.Grootte)) bewaar ik zolang op deze computer en zet ik daarna terug." "The backup on it (the BugOS-Switch folder, $(Tekst-Grootte $u.Grootte)) I keep on this computer meanwhile and put back afterwards.")
                } else {
                    $waarom = if (-not $opC) { T 'past niet op deze computer om even te bewaren' 'does not fit on this computer to keep it meanwhile' } else { T 'past straks niet meer naast BugOS op deze stick' 'will no longer fit next to BugOS on this stick' }
                    if ($u.Computer -and $u.Computer -ne $env:COMPUTERNAME) {
                        # From ANOTHER computer: then these files are not here. Say it plainly.
                        $wis += ' ' + (T "Je backup die erop staat ($(Tekst-Grootte $u.Grootte)) komt van een andere computer ($($u.Computer)) en $waarom. Die bestanden staan NIET op deze computer: als je doorgaat, ben je ze kwijt. Zet ze eerst ergens anders neer." "The backup on it ($(Tekst-Grootte $u.Grootte)) comes from another computer ($($u.Computer)) and $waarom. Those files are NOT on this computer: if you continue, you lose them. Put them somewhere else first.")
                    } else {
                        $wis += ' ' + (T "Je backup die erop staat ($(Tekst-Grootte $u.Grootte)) $waarom, dus die gaat weg. Je bestanden staan nog gewoon op deze computer: in stap $(Get-StapNr 'bestanden') zet je ze er opnieuw op." "The backup on it ($(Tekst-Grootte $u.Grootte)) $waarom, so it goes away. Your files are still on this computer: in step $(Get-StapNr 'bestanden') you put them on again.")
                    }
                }
                if ($u.Oud) { $wis += ' ' + (T "Een oudere backup op deze computer ($($u.Oud.Pad)) laat ik staan." "An older backup on this computer ($($u.Oud.Pad)) I leave alone.") }
            } elseif ($u.Oud) {
                # No backup on the stick, but one was kept on this computer at an earlier attempt: offer to put it on.
                $wanneer = $u.Oud.Datum.ToString('g')
                if ((Test-PastOpStick ([int64]$stick.Size) $u.Oud.Grootte $n.BugOS) -and (Vraag (T "Op deze computer staat nog een backup van een eerdere poging ($wanneer, $(Tekst-Grootte $u.Oud.Grootte)), in $($u.Oud.Pad).`n`nZal ik die straks weer op de stick zetten? (Kies je Nee, dan blijft hij gewoon op deze computer staan.)" "This computer still holds a backup from an earlier attempt ($wanneer, $(Tekst-Grootte $u.Oud.Grootte)), in $($u.Oud.Pad).`n`nShall I put it back on the stick afterwards? (If you choose No, it simply stays on this computer.)"))) {
                    $bewaar = $u.Oud.Pad
                    $wis += ' ' + (T 'Je backup van de eerdere poging zet ik daarna op de stick.' 'Afterwards I put your backup from the earlier attempt on the stick.')
                }
            }
            if (-not (Vraag ($wis + "`n`n" + (T 'Daarna is het een BugOS-stick die je in Windows gewoon kunt blijven gebruiken. Doorgaan?' 'After that it is a BugOS stick you can keep using in Windows. Continue?')))) { return }
            $script:W.bewaar = $bewaar
            $script:W.stickStatus.ForeColor = $Grijs
            Toon-Onderaan $script:W.stickStatus
            $usbArgs = @('-Taak', 'Usb', '-IsoPad', "`"$($script:IsoGekozen)`"", '-SchijfNummer', [string]$stick.Number, '-SchijfId', "`"$($stick.UniqueId)`"")
            # De bewaarplek alleen meegeven als die er is (een leeg argument valt weg; dan pakt -BewaarMap het volgende woord).
            if ($bewaar) { $usbArgs += @('-BewaarMap', "`"$bewaar`"") }
            $gestart = Start-BeheerderTaak $usbArgs -Balk $script:W.stickBalk -Label $script:W.stickStatus -Tekst (T 'De USB-stick wordt gemaakt…' 'Making the USB stick…') -Klaar {
                param($r)
                $script:W.stickBalk.Visible = $false
                $bewaar = $script:W.bewaar
                if ($r.Code -ne 0) {
                    $script:W.stickStatus.Text = ''
                    $watNu = T 'Haal de stick eruit, steek hem er weer in en probeer het opnieuw. Lukt het dan nog niet, probeer een andere USB-poort of een andere stick.' 'Unplug the stick, plug it in again and try again. If it still does not work, try another USB port or another stick.'
                    # Ging het mis nadat je backup al bewaard was? Dan staat hij nog op deze computer: zeg waar.
                    if ($bewaar -and (Test-Path -LiteralPath $bewaar)) { $watNu += ' ' + (T "Je backup staat veilig op deze computer, in $bewaar." "Your backup is safe on this computer, in $bewaar.") }
                    Toon-Fout (T 'De USB-stick maken lukte niet' 'Making the USB stick did not work') $watNu $r.Fout
                    return
                }
                # De stick is klaar: nu mag je verder (Test-MagVerder).
                $script:StickKlaar = $true
                Zet-Gedaan 'stick'
                Zet-Navigatie
                $tekst = T "In Windows heet de stick nu BUGOS. Je kunt er ook je eigen bestanden op zetten; laat alleen de map LiveOS staan.`n`nVolgende stap: zet je bestanden erbij. Haal de stick er dus nog niet uit." "In Windows the stick is now called BUGOS. You can put your own files on it too; just leave the LiveOS folder alone.`n`nNext step: add your files. So do not unplug the stick yet."
                if ($bewaar) { $tekst = (T 'Je backup staat er ook weer op. ' 'Your backup is back on it too. ') + $tekst }
                Toon-Klaar (T 'De USB-stick is klaar' 'The USB stick is ready') $tekst (T 'Verder: bestanden meenemen' 'Next: take your files')
            }
            if (-not $gestart) { $script:W.stickStatus.ForeColor = $LetOp; $script:W.stickStatus.Text = (T 'Er is niets veranderd: Windows vroeg om toestemming en die is niet gegeven. Druk nog eens op de knop en kies Ja.' 'Nothing changed: Windows asked for permission, and it was not given. Press the button again and choose Yes.') }
        }
    })

    $gewoon.Add_Click({
        # Een stick die BugOS (ook op de oude manier) helemaal had ingenomen, of die je klaar bent: weer één gewone schijf.
        $stick = Get-GekozenStick
        if (-not $stick) { return }
        # Staat er een backup op, dan gaat die hier echt weg (weer leeg maken is juist de bedoeling): zeg het erbij.
        $ook = if (Test-SwitchBestanden $stick.Number) { T ' Ook je backup (de map BugOS-Switch) gaat weg.' ' Your backup (the BugOS-Switch folder) goes away too.' } else { '' }
        if (-not (Vraag (T "ALLES op '$($stick.FriendlyName)' ($([math]::Round($stick.Size / 1GB)) GB) wordt gewist, ook BugOS als dat erop staat.$ook Daarna is het weer een gewone, lege USB-stick. Doorgaan?" "EVERYTHING on '$($stick.FriendlyName)' ($([math]::Round($stick.Size / 1GB)) GB) will be erased, including BugOS if it is on it.$ook After that it is a normal, empty USB stick again. Continue?"))) { return }
        $script:W.stickStatus.ForeColor = $Grijs
        Toon-Onderaan $script:W.stickStatus
        $gestart = Start-BeheerderTaak @('-Taak', 'Herstel', '-SchijfNummer', [string]$stick.Number, '-SchijfId', "`"$($stick.UniqueId)`"") -Balk $script:W.stickBalk -Label $script:W.stickStatus -Tekst (T 'De stick wordt weer gewoon gemaakt…' 'Making the stick normal again…') -Klaar {
            param($r)
            $script:W.stickBalk.Visible = $false
            if ($r.Code -ne 0) {
                $script:W.stickStatus.Text = ''
                Toon-Fout (T 'De stick leeg maken lukte niet' 'Emptying the stick did not work') (T 'Haal de stick eruit, steek hem er weer in en probeer het opnieuw.' 'Unplug the stick, plug it in again and try again.') $r.Fout
                return
            }
            Zet-Gedaan 'stick' $false
            # Was dit je BugOS-stick? Dan is er nu misschien geen meer: opnieuw kijken, zodat 'Volgende' klopt.
            $script:StickKlaar = [bool](Get-BugOSStickVolume)
            Zet-Navigatie
            Toon-Klaar (T 'De stick is weer leeg' 'The stick is empty again') (T 'Het is weer een gewone USB-stick, zonder BugOS erop. Je kunt hem in Windows gebruiken zoals je wilt.' 'It is a normal USB stick again, without BugOS on it. You can use it in Windows however you like.')
        }
        if (-not $gestart) { $script:W.stickStatus.ForeColor = $LetOp; $script:W.stickStatus.Text = (T 'Er is niets veranderd: Windows vroeg om toestemming en die is niet gegeven. Druk nog eens op de knop en kies Ja.' 'Nothing changed: Windows asked for permission, and it was not given. Press the button again and choose Yes.') }
    })
}

# --- Pagina 7: kies wat meegaat ----------------------------------------------
# Wens van de eigenaar (2026-11): vóór het kopiëren netjes kiezen wat meegaat (mappen, bladwijzers per browser, e-mail,
# instellingen), zien hoe groot de USB-schijf moet zijn, en zelf regels maken voor wat thuisblijft: een plek, of een naam
# als *node* (alles met node erin). Met een info-scherm dat laat zien wat dat precies is.
# Bovenaan een kaart met het totaal en de maat van de USB-schijf; daaronder drie tabbladen. Het uitrekenen (alle mappen
# langs) loopt naast het venster; een vinkje aan of uit telt meteen, zonder opnieuw te rekenen.
$script:Overzicht = $null       # Get-Overzicht: alles wat mee kan, met de grootte
$script:OverzichtVoor = ''      # voor welke extra mappen en regels dat uitgerekend is
$script:OverzichtNr = 0         # het nummer van de laatste berekening (een oudere die later klaar is, telt niet)
$script:Stick = $null           # een aangesloten BugOS-stick (BUGOS): letter, wat BugOS inneemt, hoeveel er vrij is
$script:UsbSticks = @()         # de USB-sticks die erin zitten (naam en grootte), voor 'past het op je stick?'
$script:KiesTab = 'mappen'
$script:IsoRegel = $false       # BugOS-bestanden (.iso) in Downloads staan al één keer bij 'Niet mee'

function Get-OverzichtSleutel { (@($script:ExtraMappen) -join '|') + '#' + (@($script:Uitsluiten) -join '|') }

function Get-GekozenTotaal {
    # Het totaal van wat een vinkje heeft (uit het overzicht: aan of uit zetten hoeft niet opnieuw te rekenen).
    $som = 0L
    if ($null -eq $script:Overzicht) { return $som }
    foreach ($d in @($script:Overzicht)) { if ($d -and (Test-Mee $d.Sleutel)) { $som += [int64]$d.Bytes } }
    return $som
}

function Get-OverzichtDing([string] $sleutel) {
    if ($null -eq $script:Overzicht) { return $null }
    return (@($script:Overzicht | Where-Object { $_ -and $_.Sleutel -eq $sleutel }) | Select-Object -First 1)
}

function Get-RechtsTekst($d) {
    # Wat er rechts naast een vinkje staat: de grootte, 'niet mee' (de map valt onder een regel), of … (nog aan het rekenen).
    if (-not $d) { return '…' }
    if ($d.Regel) { return (T 'niet mee' 'not taken') }
    return (Tekst-Grootte ([int64]$d.Bytes))
}

function Get-SubTekst($d) {
    # De korte uitleg onder een kaartje: bij een map de plek, bij de rest wat het is.
    if (-not $d) { return '' }
    $s = [string]$d.Sleutel
    if ($s -like 'map:*' -or $s -like 'extra:*') {
        if ($d.Regel) { return (T "Gaat niet mee: regel $($d.Regel)" "Not taken: rule $($d.Regel)") }
        return [string]$d.Uitleg
    }
    if ($s -like 'bw:*') { return (T 'Bladwijzers' 'Bookmarks') }
    switch ($s) {
        'firefox' { return (T 'Zonder wachtwoorden' 'Without passwords') }
        'thunderbird' { return (T 'Zonder wachtwoorden' 'Without passwords') }
        'outlook' { return [string]$d.Uitleg }
        'lettertypen' { return (T 'Die jij installeerde' 'The ones you installed') }
        'achtergrond' { return (T 'Van je bureaublad' 'From your desktop') }
        'instellingen' { return (T 'Taal, toetsenbord, muis, thema' 'Language, keyboard, mouse, theme') }
        'wifi' { return (T 'Alleen de namen' 'Only the names') }
        'printers' { return (T 'Met een kabel: vanzelf' 'With a cable: automatic') }
        'programmas' { return (T 'BugOS stelt apps voor' 'BugOS suggests apps') }
    }
    return ''
}

function Get-StapNr([string] $blad) { [array]::IndexOf((Get-Volgorde), $blad) }

function Voeg-UitRegel([string] $tekst, [switch] $Stil) {
    # Een regel bij 'Niet mee' zetten. Klopt hij niet, dan zeggen we waarom (behalve met -Stil). Geeft of het lukte.
    try { $regel = ConvertTo-UitRegel $tekst } catch { if (-not $Stil) { Toon $_.Exception.Message 'Warning' }; return $false }
    if ($script:Uitsluiten -contains $regel.Tekst) { return $true }
    if ($regel.Soort -eq 'plek') {
        if (-not (Test-Path -LiteralPath $regel.Pad)) { if (-not $Stil) { Toon (T 'Die plek bestaat niet op deze computer.' 'That place does not exist on this computer.') 'Warning' }; return $false }
        # Alleen een plek IN een map die mee kan: daarbuiten ging hij toch al niet mee.
        $binnen = $false
        foreach ($m in @($script:Mappen | ForEach-Object { Get-BekendeMap $_.Sleutel }) + @($script:ExtraMappen)) {
            if (-not $m) { continue }
            $mv = [System.IO.Path]::GetFullPath($m).TrimEnd('\')
            if (($regel.Pad + '\').StartsWith($mv + '\', [StringComparison]::OrdinalIgnoreCase)) { $binnen = $true; break }
        }
        if (-not $binnen) { if (-not $Stil) { Toon (T 'Die plek ligt niet in een map die meegaat, dus hij ging al niet mee.' 'That place is not in a folder that goes along, so it was not going along anyway.') }; return $false }
    }
    Set-Uitsluiten (@($script:Uitsluiten) + @($regel.Tekst))
    return $true
}

function Start-Overzicht {
    # Alles opnieuw uitrekenen (na een extra map of een regel): de kaart zegt 'even rekenen', de vinkjes houden hun stand.
    $script:OverzichtNr++
    $kaart = $script:W.kaart
    $kaart.Tag.Bezig = $true; $kaart.Invalidate()
    Zet-TabNamen
    Start-Werk -Balk $script:W.kaartBalk -Mee @{ ExtraMappen = @($script:ExtraMappen); CloudMee = $true; Nr = $script:OverzichtNr; Voor = (Get-OverzichtSleutel) } -Werk {
        # Een aangesloten BugOS-stick: hoeveel BugOS zelf inneemt (alles behalve de vrije ruimte en een eerdere kopie van
        # je bestanden, plus het verborgen opstartdeel), en hoeveel er vrij is voor je bestanden.
        $stick = $null
        try {
            foreach ($v in @(Get-Volume -ErrorAction Stop | Where-Object { $_.FileSystemLabel -eq 'BUGOS' -and "$($_.DriveLetter)" -match '^[A-Za-z]$' })) {
                $kopie = Get-MapGrootte "$($v.DriveLetter):\BugOS-Switch" -ZonderRegels
                $stick = [pscustomobject]@{ Letter = "$($v.DriveLetter):"; BugOS = [int64]($v.Size - $v.SizeRemaining - $kopie + 512MB); Vrij = [int64]($v.SizeRemaining + $kopie) }
                break
            }
        } catch { $stick = $null }
        # De USB-sticks die erin zitten (nog geen BugOS-stick): dan zegt de kaart meteen of de grootste groot genoeg is
        # voor BugOS plus je bestanden (wens van de eigenaar: een 8 GB-stick in de computer, en geen waarschuwing).
        $usb = @()
        try { $usb = @(Get-UsbSchijven | ForEach-Object { [pscustomobject]@{ Naam = [string]$_.FriendlyName; Grootte = [int64]$_.Size } }) } catch { $usb = @() }
        [pscustomobject]@{ Nr = $Mee.Nr; Voor = $Mee.Voor; Lijst = @(Get-Overzicht); Stick = $stick; Usb = $usb }
    } -Klaar {
        param($staat)
        $u = @($staat.Uitkomst)[-1]
        if (-not $staat.Fout -and (-not $u -or $u.Nr -ne $script:OverzichtNr)) { return }   # een nieuwere berekening loopt al
        $script:W.kaartBalk.Visible = $false
        if ($staat.Fout) {
            $script:W.kaart.Tag.Bezig = $false; $script:W.kaart.Tag.Groot = '?'
            $script:W.kaart.Tag.Advies = '?'; $script:W.kaart.Tag.Stick = (T 'Uitrekenen lukte niet: ' 'Working it out failed: ') + $staat.Fout
            $script:W.kaart.Invalidate()
            return
        }
        $script:Overzicht = @($u.Lijst)
        $script:OverzichtVoor = $u.Voor
        $script:Stick = $u.Stick
        $script:UsbSticks = @($u.Usb | Where-Object { $_ })
        Zet-Samenvatting
        # Het tabblad 'Niet mee' niet opnieuw tekenen: daar typ je misschien net iets.
        if ($script:KiesTab -ne 'uit') { Toon-KiesTab $script:KiesTab }
    }
}

function Zet-Samenvatting {
    # De kaart bovenaan: het totaal van wat een vinkje heeft, en de USB-stick die daarvoor nodig is. Alles komt op één
    # stick (wens van de eigenaar, 2026-11-30), dus de maat is BugOS zelf PLUS je bestanden. Daaronder: past het op de
    # stick die erin zit? Een BugOS-stick die er al is (dan telt wat er vrij is), anders de grootste gewone USB-stick.
    $kaart = $script:W.kaart
    if (-not $kaart -or $kaart.IsDisposed -or $null -eq $script:Overzicht) { return }
    $totaal = Get-GekozenTotaal
    $kaart.Tag.Bezig = $false
    $kaart.Tag.Groot = if ($totaal -le 0) { '0 MB' } else { Tekst-Grootte $totaal }
    $s = $script:Stick
    # Wat BugOS inneemt: op een bestaande BugOS-stick gemeten, anders de echte ISO of de schatting (Get-BugOSRuimte).
    $bugos = if ($s) { [double]$s.BugOS } else { Get-BugOSRuimte }
    $kaart.Tag.Advies = T "$(Get-UsbAdvies $totaal $bugos) GB of groter" "$(Get-UsbAdvies $totaal $bugos) GB or larger"
    $usb = @($script:UsbSticks | Sort-Object Grootte -Descending)
    if ($s) {
        $kaart.Tag.Stick = if ($s.Vrij -ge ([double]$totaal * 1.10 + 256MB)) {
            T "Past op je BugOS-stick ($($s.Letter))." "Fits on your BugOS stick ($($s.Letter))."
        } else {
            T "Past niet op je BugOS-stick ($($s.Letter)): $(Tekst-Grootte $s.Vrij) vrij." "Does not fit on your BugOS stick ($($s.Letter)): $(Tekst-Grootte $s.Vrij) free."
        }
    } elseif ($usb.Count -gt 0) {
        # De grootste stick die erin zit: is die groot genoeg? Zo niet, dan zie je dat nu al (niet pas na het wissen).
        $g = $usb[0]
        $gb = [math]::Round($g.Grootte / 1e9)
        $kaart.Tag.Stick = if (Test-PastOpStick $g.Grootte $totaal $bugos) {
            T "Past op je stick ($gb GB)." "Fits on your stick ($gb GB)."
        } else {
            T "Je stick ($gb GB) is te klein." "Your stick ($gb GB) is too small."
        }
    } else {
        $kaart.Tag.Stick = T 'Voor BugOS en je bestanden samen.' 'For BugOS and your files together.'
    }
    $script:Tip.SetToolTip($kaart, $kaart.Tag.Stick)
    $kaart.Invalidate()
    Zet-TabNamen
}

function Zet-TabNamen {
    # Het tabblad 'Niet mee' noemt hoeveel regels er zijn.
    foreach ($k in @($script:W.tabKnoppen | Where-Object { $_ })) {
        if ($k.Tag.Tab -eq 'uit') { $k.Tag.Aantal = $script:Uitsluiten.Count; $k.Invalidate() }
    }
}

function Toon-KiesTab([string] $tab) {
    $script:KiesTab = $tab
    foreach ($k in @($script:W.tabKnoppen | Where-Object { $_ })) { $k.Tag.Actief = ($k.Tag.Tab -eq $tab); $k.Invalidate() }
    $p = $script:W.tabVlak
    $p.SuspendLayout()
    # (Niet Dispose: je klikte misschien net op een knop in dit tabblad, die is dan nog bezig.)
    $p.Controls.Clear()
    $form.AcceptButton = $verder
    $p.AutoScrollPosition = New-Object System.Drawing.Point(0, 0)
    switch ($tab) {
        'mappen' { Vul-Mappen $p }
        'meer' { Vul-Meer $p }
        default { Vul-Uit $p }
    }
    $p.ResumeLayout()
}

function Vul-Mappen($p) {
    # Bovenaan een kopje met rechts '+ Map toevoegen…' (zo staat die altijd in beeld), dan de vaste zes in twee kolommen
    # en daaronder je extra mappen (met 'weghalen').
    [void](Nieuw-Etiket $p (T 'Je mappen' 'Your folders') 2 0 300 18 $script:LetterOog $Grijs)
    $toe = New-Object System.Windows.Forms.LinkLabel
    $toe.Font = $script:LetterKnop; $toe.LinkColor = $RoodTekst; $toe.ActiveLinkColor = $RoodDruk
    $toe.LinkBehavior = 'HoverUnderline'; $toe.TextAlign = 'MiddleRight'
    $toe.Text = (T '+ Map toevoegen…' '+ Add folder…')
    Plaats $toe 308 0 220 20
    $script:Tip.SetToolTip($toe, (T 'Ook een andere map mee, bijvoorbeeld op een tweede schijf (D:). Kies de map, niet de hele schijf.' 'Another folder too, for example on a second drive (D:). Choose the folder, not the whole drive.'))
    $p.Controls.Add($toe)
    $i = 0
    foreach ($m in $script:Mappen) {
        $sleutel = "map:$($m.Naam)"
        $d = Get-OverzichtDing $sleutel
        if ($null -ne $script:Overzicht -and -not $d) { continue }   # deze map heeft Windows hier niet
        $uitleg = if ($d) { if ($d.Regel) { $d.Uitleg + "`n" + (T "Gaat niet mee door de regel $($d.Regel) (Niet mee)." "Not taken because of the rule $($d.Regel) (Not taken).") } else { $d.Uitleg } } else { '' }
        [void](Nieuw-Vinkje $p (($i % 2) * 268) (24 + [math]::Floor($i / 2) * 54) 260 (Get-MapNaam $m.Naam) (Get-RechtsTekst $d) $sleutel $uitleg (Get-SubTekst $d) -Pad)
        $i++
    }
    $y = 24 + [math]::Ceiling($i / 2) * 54
    foreach ($e in @($script:ExtraMappen)) {
        $sleutel = "extra:$e"
        $d = Get-OverzichtDing $sleutel
        $sub = if ($d) { Get-SubTekst $d } else { $e }
        [void](Nieuw-Vinkje $p 0 $y 436 (Split-Path $e -Leaf) (Get-RechtsTekst $d) $sleutel $e $sub -Pad)
        $weg = New-Object System.Windows.Forms.LinkLabel
        $weg.Font = $script:LetterKlein; $weg.LinkColor = $Grijs; $weg.ActiveLinkColor = $RoodTekst
        $weg.Text = (T 'weghalen' 'remove'); $weg.Tag = $e
        $weg.TextAlign = 'MiddleRight'
        Plaats $weg 442 ($y + 12) 86 22
        $weg.Add_LinkClicked({
            if (Test-Bezig) { return }
            [void]$script:ExtraMappen.Remove($this.Tag)
            [void]$script:NietMee.Remove("extra:$($this.Tag)")
            Start-Overzicht
            Toon-KiesTab 'mappen'
        })
        $p.Controls.Add($weg)
        $y += 54
    }
    $toe.Add_LinkClicked({
        if (Test-Bezig) { return }
        $kies = New-Object System.Windows.Forms.FolderBrowserDialog
        $kies.Description = (T 'Kies een map die ook mee moet naar BugOS' 'Choose a folder that should also go to BugOS')
        $kies.ShowNewFolderButton = $false
        if ($kies.ShowDialog() -ne 'OK') { return }
        $reden = Test-ExtraMap $kies.SelectedPath
        if ($reden) { Toon $reden 'Warning'; return }
        $script:ExtraMappen.Add([System.IO.Path]::GetFullPath($kies.SelectedPath).TrimEnd('\'))
        Start-Overzicht
        Toon-KiesTab 'mappen'
    })
}

function Vul-Meer($p) {
    # Bladwijzers per browserprofiel, dan e-mail, Firefox en meer, dan je instellingen: elk met een vinkje, in twee kolommen.
    if ($null -eq $script:Overzicht) {
        [void](Nieuw-Etiket $p (T 'Even kijken welke browsers, e-mail en instellingen er zijn…' 'Checking which browsers, e-mail and settings there are…') 0 6 528 26 $script:LetterGewoon $Grijs)
        return
    }
    $y = 0
    foreach ($groep in @(
            @('bladwijzers', (T 'Bladwijzers' 'Bookmarks'), (T 'Geen bladwijzers gevonden.' 'No bookmarks found.')),
            @('meer', (T 'E-mail, Firefox en meer' 'E-mail, Firefox and more'), (T 'Geen e-mail, Firefox, eigen lettertypen of achtergrond gevonden.' 'No e-mail, Firefox, own fonts or wallpaper found.')),
            @('instellingen', (T 'Instellingen' 'Settings'), ''))) {
        $dingen = @($script:Overzicht | Where-Object { $_ -and $_.Groep -eq $groep[0] })
        [void](Nieuw-Etiket $p $groep[1] 2 $y 524 18 $script:LetterOog $Grijs)
        $y += 22
        if ($dingen.Count -eq 0) {
            [void](Nieuw-Etiket $p $groep[2] 4 $y 524 24 $script:LetterKlein $Grijs)
            $y += 30
            continue
        }
        for ($i = 0; $i -lt $dingen.Count; $i++) {
            $d = $dingen[$i]
            $naam = if ($d.Aantal -ge 0) { "$($d.Naam) ($($d.Aantal))" } else { $d.Naam }
            $rechts = if ($d.Groep -eq 'instellingen') { '' } else { Get-RechtsTekst $d }
            [void](Nieuw-Vinkje $p (($i % 2) * 268) ($y + [math]::Floor($i / 2) * 54) 260 $naam $rechts $d.Sleutel $d.Uitleg (Get-SubTekst $d) -Pad:($d.Sleutel -eq 'outlook'))
        }
        $y += [math]::Ceiling($dingen.Count / 2) * 54 + 6
    }
    [void](Nieuw-Etiket $p (T 'Nooit wachtwoorden: niet van je wifi en niet van je browser.' 'Never passwords: not for your Wi-Fi and not for your browser.') 4 $y 524 22 $script:LetterKlein $Grijs)
}

function Vul-Uit($p) {
    # Regels voor wat thuisblijft. Typen (een naam, een naam met *, of een hele plek) of een plek kiezen; 'Vaak' zet er
    # met één klik een bekende bij. Daarnaast de knop naar het info-scherm. Onder de regels, elk met 'weghalen'.
    $uitleg = Nieuw-Etiket $p (T 'Dit blijft thuis. Typ een naam (node_modules), een naam met * (*node* = alles met node erin), of kies een plek.' 'This stays home. Type a name (node_modules), a name with * (*node* = everything with node in it), or choose a place.') 0 0 528 0 $script:LetterKlein $Grijs
    $y = 2 + [math]::Ceiling($uitleg.PreferredSize.Height / $script:Schaal)
    $script:W.regelVak = New-Object System.Windows.Forms.TextBox
    $vak = $script:W.regelVak
    $vak.Font = $script:LetterGewoon
    Plaats $vak 0 ($y + 7) 250 30
    $p.Controls.Add($vak)
    $toe = Nieuw-Knop (T 'Toevoegen' 'Add') 258 $y 116 'gewoon' $p
    $plek = Nieuw-Knop (T 'Plek kiezen…' 'Choose place…') 382 $y 146 'gewoon' $p
    # Enter in het vak = Toevoegen (niet 'Volgende'): zolang je typt, is Toevoegen de standaardknop van het venster.
    $script:W.toeKnop = $toe
    $vak.Add_Enter({ $form.AcceptButton = $script:W.toeKnop })
    $vak.Add_Leave({ $form.AcceptButton = $verder })
    $toe.Add_Click({
        if (Voeg-UitRegel $script:W.regelVak.Text) {
            $script:W.regelVak.Text = ''
            Start-Overzicht; Toon-KiesTab 'uit'
        }
    })
    $plek.Add_Click({
        # Een map of een bestand: een klein menu onder de knop.
        $menu = New-Object System.Windows.Forms.ContextMenuStrip
        $menu.Font = $script:LetterGewoon
        $map = $menu.Items.Add((T 'Een map…' 'A folder…'))
        $bestand = $menu.Items.Add((T 'Een bestand…' 'A file…'))
        $map.Add_Click({
            $kies = New-Object System.Windows.Forms.FolderBrowserDialog
            $kies.Description = (T 'Kies een map die NIET mee moet' 'Choose a folder that should NOT go along')
            $kies.ShowNewFolderButton = $false
            $kies.SelectedPath = Get-BekendeMap 'MyDocuments'
            if ($kies.ShowDialog() -eq 'OK' -and (Voeg-UitRegel $kies.SelectedPath)) { Start-Overzicht; Toon-KiesTab 'uit' }
        })
        $bestand.Add_Click({
            $kies = New-Object System.Windows.Forms.OpenFileDialog
            $kies.Title = (T 'Kies een bestand dat NIET mee moet' 'Choose a file that should NOT go along')
            $kies.InitialDirectory = Get-BekendeMap 'MyDocuments'
            if ($kies.ShowDialog() -eq 'OK' -and (Voeg-UitRegel $kies.FileName)) { Start-Overzicht; Toon-KiesTab 'uit' }
        })
        $menu.Show($this, (New-Object System.Drawing.Point(0, $this.Height)))
    })
    $y += 48
    # 'Vaak': bekende dingen die meestal niet mee hoeven (een klik zet ze erbij).
    $vaak = New-Object System.Windows.Forms.LinkLabel
    $vaak.Font = $script:LetterKlein; $vaak.ForeColor = $Grijs; $vaak.LinkColor = $Inkt; $vaak.ActiveLinkColor = $RoodTekst
    $begin = T 'Vaak: ' 'Common: '
    $voorbeelden = @('node_modules', '.git', '*.tmp', '*.iso')
    $vaak.Text = $begin + ($voorbeelden -join '   ')
    $vaak.Links.Clear()
    $plekje = $begin.Length
    foreach ($v in $voorbeelden) { [void]$vaak.Links.Add($plekje, $v.Length, $v); $plekje += $v.Length + 3 }
    Plaats $vaak 0 ($y + 10) 290 24
    $vaak.Add_LinkClicked({ param($s, $e) if (Voeg-UitRegel ([string]$e.Link.LinkData)) { Start-Overzicht; Toon-KiesTab 'uit' } })
    $p.Controls.Add($vaak)
    $info = Nieuw-Knop (T 'Wat gaat er niet mee?' 'What does not go along?') 298 $y 230 'gewoon' $p
    $info.Add_Click({ Toon-NietMeeInfo })
    $y += 48
    if ($script:Uitsluiten.Count -eq 0) {
        [void](Nieuw-Etiket $p (T 'Nog geen regels: alles in de mappen met een vinkje gaat mee.' 'No rules yet: everything in the ticked folders goes along.') 0 ($y + 4) 528 24 $script:LetterKlein $Grijs)
        return
    }
    foreach ($r in @($script:Uitsluiten)) {
        $isPlek = $r.Contains('\')
        # Een kaartje (lichtgrijs, ronde hoeken) met daarop: soort, de regel en 'weghalen'.
        $rij = New-Object System.Windows.Forms.Panel
        Plaats $rij 0 $y 528 36
        $rij.BackColor = $KaartVlak
        Zet-Dubbel $rij
        $rij.Add_Paint({
            param($s, $e)
            $e.Graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
            $e.Graphics.Clear($Achter)
            Teken-KaartVorm $e.Graphics $s.Width $s.Height 8
        })
        $p.Controls.Add($rij)
        $soort = New-Object System.Windows.Forms.Label
        $soort.Font = $script:LetterNoot; $soort.ForeColor = $Grijs; $soort.BackColor = $KnopVlak
        $soort.TextAlign = 'MiddleCenter'
        $soort.Text = if ($isPlek) { T 'plek' 'place' } else { T 'naam' 'name' }
        Plaats $soort 10 7 50 22
        $rij.Controls.Add($soort)
        $tekst = $r
        if ($script:IsoGekozen -and $isPlek -and [string]::Equals($r, [System.IO.Path]::GetFullPath($script:IsoGekozen), [StringComparison]::OrdinalIgnoreCase)) { $tekst += (T '   (BugOS zelf, hoeft niet mee)' '   (BugOS itself, no need to take it)') }
        $l = Nieuw-Etiket $rij $tekst 70 5 360 26 $script:LetterGewoon $Inkt -Afkappen
        $l.TextAlign = 'MiddleLeft'; $l.BackColor = $KaartVlak
        $script:Tip.SetToolTip($l, $r)
        $weg = New-Object System.Windows.Forms.LinkLabel
        $weg.Font = $script:LetterKlein; $weg.LinkColor = $Grijs; $weg.ActiveLinkColor = $RoodTekst
        $weg.Text = (T 'weghalen' 'remove'); $weg.Tag = $r; $weg.TextAlign = 'MiddleRight'; $weg.BackColor = $KaartVlak
        Plaats $weg 432 7 84 22
        $weg.Add_LinkClicked({
            if (Test-Bezig) { return }
            $welke = [string]$this.Tag
            Set-Uitsluiten @($script:Uitsluiten | Where-Object { $_ -ne $welke })
            Start-Overzicht; Toon-KiesTab 'uit'
        })
        $rij.Controls.Add($weg)
        $y += 42
    }
}

$Paginas += {
    $kop.Text = (T 'Wat neem je mee naar BugOS?' 'What do you take to BugOS?')
    # BugOS-bestanden zelf (een paar GB, van een eerdere download in Downloads) hoeven niet mee: één keer vanzelf bij
    # 'Niet mee'. Deze stap komt nu vóór 'USB-stick maken', dus we kijken naar wat er al in Downloads staat; een ISO die
    # je daarna kiest of downloadt, zet Kijk-Iso er zelf bij. Haal je zo'n regel weg, dan komt hij niet terug.
    if (-not $script:IsoRegel) {
        $script:IsoRegel = $true
        $downloads = Get-BekendeMap 'Downloads'
        if ($downloads) {
            foreach ($iso in @(Get-ChildItem -LiteralPath $downloads -Filter 'BugOS-*.iso' -File -ErrorAction SilentlyContinue)) {
                [void](Voeg-UitRegel $iso.FullName -Stil)
            }
        }
        if ($script:IsoGekozen) { [void](Voeg-UitRegel $script:IsoGekozen -Stil) }
    }
    $script:W.kaart = Nieuw-Kaart 0
    $script:W.kaartBalk = Nieuw-Balk 18 62 214 $script:W.kaart
    $script:W.kaartBalk.Visible = $false
    $script:W.tabKnoppen = @()
    $tabs = @(@('mappen', (T 'Mappen' 'Folders')), @('meer', (T 'Bladwijzers en meer' 'Bookmarks and more')), @('uit', (T 'Niet mee' 'Not taken')))
    $breedtes = @(183, 183, 182)
    $x = 0
    for ($i = 0; $i -lt $tabs.Count; $i++) {
        $knop = Nieuw-Tab $tabs[$i][0] $tabs[$i][1] $x 86 $breedtes[$i] $script:Breedte
        $knop.Add_Click({ Toon-KiesTab $this.Tag.Tab })
        $script:W.tabKnoppen += $knop
        $x += $breedtes[$i]
    }
    Zet-TabNamen
    $script:W.tabVlak = New-Object System.Windows.Forms.Panel
    Plaats $script:W.tabVlak 0 136 $script:Breedte 216
    $script:W.tabVlak.AutoScroll = $true
    $vlak.Controls.Add($script:W.tabVlak)
    Toon-KiesTab $script:KiesTab
    # Al uitgerekend voor deze extra mappen en regels? Dan meteen; anders opnieuw (naast het venster).
    if ($null -ne $script:Overzicht -and $script:OverzichtVoor -eq (Get-OverzichtSleutel)) { Zet-Samenvatting } else { Start-Overzicht }
}

# De pagina's op naam, en de volgorde (wens van de eigenaar, 2026-11-30: één stick voor alles):
#   1. controle  - kan je computer BugOS aan?
#   2. kiezen    - wat gaat er mee; dan weet je hoe groot de stick moet zijn (BugOS plus je bestanden);
#   3. stick     - BugOS op de stick (verplicht, zie Test-MagVerder);
#   4. bestanden - je bestanden op diezelfde stick;
#   en tot slot 'einde': hoe je installeert (daar kies je ook waar BugOS komt).
# Altijd dezelfde stappen: vroeger veranderde de keuze 'Waar komt BugOS?' het aantal stappen onderweg.
# Let op: de nummers volgen de volgorde van de '$Paginas += {' hierboven in dit bestand (de test kijkt dat na).
$script:Bladen = @{ welkom = $Paginas[0]; controle = $Paginas[1]; bestanden = $Paginas[2]; einde = $Paginas[3]
                    stick = $Paginas[4]; kiezen = $Paginas[5] }
function Get-Volgorde {
    $v = @('welkom', 'controle', 'kiezen', 'stick', 'bestanden', 'einde')
    return ,$v
}
function Get-Blad { return (Get-Volgorde)[$script:Pagina] }
function Ga-Naar([string] $blad) {
    # Naar een pagina op naam (voor de plaatjes en het klaar-scherm): de nummers verschuiven met de keuze.
    $script:Pagina = [math]::Max(0, (Get-StapNr $blad))
    Toon-Pagina
}
function Naar-Volgende {
    if ((Test-Bezig) -or -not (Test-MagVerder)) { return }
    if ($script:Pagina -ge (Get-Volgorde).Count - 1) { $form.Close() } else { $script:Pagina++; Toon-Pagina }
}

function Toon-Pagina {
    $script:PaginaTeller++   # werk van de vorige pagina (dat je mocht onderbreken) vult deze pagina niet meer
    $form.AcceptButton = $verder   # (op 'Niet mee' is dat even Toevoegen, zolang je typt)
    $vlak.SuspendLayout()
    $vlak.Controls.Clear()
    $vlak.AutoScrollPosition = New-Object System.Drawing.Point(0, 0)
    $volgorde = Get-Volgorde
    $blad = $volgorde[$script:Pagina]
    $stappen = $volgorde.Count - 2
    $stapLabel.Text = switch ($blad) {
        'welkom' { T 'Welkom' 'Welcome' }
        'einde' { T 'Klaar' 'Done' }
        default { T "Stap $($script:Pagina) van $stappen" "Step $($script:Pagina) of $stappen" }
    }
    & $script:Bladen[$blad]
    $vlak.ResumeLayout()
    Zet-Navigatie
    $laatste = $script:Pagina -eq $volgorde.Count - 1
    $verder.Text = if ($laatste) { (T 'Sluiten' 'Close') } else { (T 'Volgende' 'Next') }
    # Heeft de pagina zelf een rode knop? Dan is 'Volgende' rustig grijs.
    $verder.Tag.Soort = if ($blad -in 'stick', 'bestanden') { 'gewoon' } else { 'hoofd' }
    $terug.Invalidate(); $verder.Invalidate(); $zij.Invalidate()
}

# Het klaar-scherm: als iets af is (de stick, je bestanden), maakt de pagina plaats voor een groot vinkje,
# wat er nu is en wat je daarna doet, met een knop naar de volgende stap. 'Nog een keer' tekent de pagina opnieuw.
# Let op: de schakelaar heet niet -Fout: dan zou hij de kleur $Fout verbergen (PowerShell kent geen hoofdletters).
function Toon-Klaar([string] $titel, [string] $tekst, [string] $verderTekst = '', [switch] $Mislukt) {
    $vlak.SuspendLayout()
    $vlak.Controls.Clear()
    $vlak.AutoScrollPosition = New-Object System.Drawing.Point(0, 0)
    $icoon = New-Object System.Windows.Forms.Panel
    Plaats $icoon 0 6 64 64
    Zet-Dubbel $icoon
    $icoon.Tag = [bool]$Mislukt
    $icoon.Add_Paint({
        param($s, $e)
        $g = $e.Graphics
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $tegel = Rond-Pad (Fx 2) (Fx 2) (Fx 58) (Fx 58) (Fx 16)
        $kwast = New-Object System.Drawing.SolidBrush($(if ($s.Tag) { $FoutZacht } else { $GoedZacht }))
        $g.FillPath($kwast, $tegel)
        $kwast.Dispose(); $tegel.Dispose()
        $pen = Nieuwe-Pen $(if ($s.Tag) { $Fout } else { $Goed }) 3.6
        if ($s.Tag) {
            $g.DrawLine($pen, (Punt 21 21), (Punt 41 41)); $g.DrawLine($pen, (Punt 41 21), (Punt 21 41))
        } else {
            $g.DrawLines($pen, [System.Drawing.PointF[]]@((Punt 18 32), (Punt 27 41), (Punt 44 22)))
        }
        $pen.Dispose()
    })
    $vlak.Controls.Add($icoon)
    $kopje = New-Object System.Windows.Forms.Label
    $kopje.Font = $script:LetterTitel; $kopje.ForeColor = $Inkt; $kopje.Text = $titel
    Plaats $kopje 84 8 ($script:Breedte - 84) 30
    $vlak.Controls.Add($kopje)
    # De tekst bepaalt zelf zijn hoogte (AutoSize met een maximale breedte): uitrekenen met MeasureText viel op 150%
    # net te klein uit, dan viel de laatste regel weg.
    $uitleg = New-Object System.Windows.Forms.Label
    $uitleg.Font = $script:LetterGewoon; $uitleg.ForeColor = $Grijs
    $uitleg.Location = New-Object System.Drawing.Point((Px 84), (Px 44))
    $uitleg.MaximumSize = New-Object System.Drawing.Size((Px ($script:Breedte - 84)), 0)
    $uitleg.AutoSize = $true
    $uitleg.Text = $tekst
    $vlak.Controls.Add($uitleg)
    $y = 44 + [math]::Ceiling([double]$uitleg.PreferredSize.Height / $script:Schaal) + 16
    if ($verderTekst) {
        $verder2 = Nieuw-Knop $verderTekst 84 $y 260 'hoofd'
        $verder2.Add_Click({
            Naar-Volgende
        })
    }
    $opnieuwTekst = if ($Mislukt) { T 'Opnieuw proberen' 'Try again' } else { T 'Nog een keer' 'Again' }
    $opnieuw = Nieuw-Knop $opnieuwTekst $(if ($verderTekst) { 356 } else { 84 }) $y $(if ($Mislukt) { 220 } else { 160 }) $(if ($Mislukt -and -not $verderTekst) { 'hoofd' } else { 'gewoon' })
    $opnieuw.Add_Click({ Toon-Pagina })
    $vlak.ResumeLayout()
}

function Toon-Fout([string] $titel, [string] $watNu, [string] $reden) {
    # Wat er misging in gewone woorden, wat je kunt doen, en de reden van Windows (voor als je hulp vraagt) eronder.
    $tekst = $watNu
    if ($reden) { $tekst += "`n`n" + (T 'Wat Windows zei (handig als je om hulp vraagt): ' 'What Windows said (useful if you ask for help): ') + ($reden -replace '\s*Activity ID:\s*\{[^}]*\}', '').Trim() }
    Toon-Klaar $titel $tekst -Mislukt
}

$terug.Add_Click({ if ($script:Pagina -gt 0 -and -not (Test-Bezig)) { $script:Pagina--; Toon-Pagina } })
$verder.Add_Click({ Naar-Volgende })

if ($Taak -eq 'Foto') {
    # Alleen voor de bouwstraat op GitHub: van elke pagina een plaatje maken,
    # zodat we het ontwerp kunnen nakijken zonder Windows-computer.
    if (-not $FotoMap) { $FotoMap = Join-Path $env:TEMP 'bugos-switch-fotos' }
    New-Item -ItemType Directory -Force -Path $FotoMap | Out-Null
    $form.StartPosition = 'Manual'
    $form.Location = New-Object System.Drawing.Point(0, 0)
    $form.Show()
    # Voor 'Kies wat meegaat': een voorbeeldproject als extra map (met node_modules en een oude map), en twee regels bij
    # 'Niet mee', zodat de plaatjes laten zien hoe het eruitziet als er iets in staat. (Alleen hier; niet nagekeken
    # door Test-ExtraMap, want de map staat in TEMP.)
    $voorbeeld = Join-Path $env:TEMP 'bugos-foto\Projecten'
    foreach ($b in @(@('website\node_modules\react\index.js', 400000), @('website\node_modules\vite\vite.js', 900000), @('website\src\app.js', 12000),
                     @('website\notes-node.txt', 2000), @('Oud\archief.zip', 300000), @('rapport.docx', 80000))) {
        $pad = Join-Path $voorbeeld $b[0]
        New-Item -ItemType Directory -Force -Path (Split-Path $pad) | Out-Null
        [System.IO.File]::WriteAllBytes($pad, (New-Object byte[] $b[1]))
    }
    $voorbeeld = [System.IO.Path]::GetFullPath($voorbeeld)
    $script:ExtraMappen.Add($voorbeeld)
    Set-Uitsluiten @('*node*', (Join-Path $voorbeeld 'Oud'))
    [void]$script:NietMee.Add('map:Videos')
    # Ook het klaar-scherm en het foutscherm (die zie je anders alleen na echt werk): als extra plaatjes.
    $extra = @(
        { Ga-Naar 'stick'; Zet-Gedaan 'stick'; Toon-Klaar (T 'De USB-stick is klaar' 'The USB stick is ready') (T "In Windows heet de stick nu BUGOS. Je kunt er ook je eigen bestanden op zetten; laat alleen de map LiveOS staan.`n`nVolgende stap: zet je bestanden erbij. Haal de stick er dus nog niet uit." "In Windows the stick is now called BUGOS. You can put your own files on it too; just leave the LiveOS folder alone.`n`nNext step: add your files. So do not unplug the stick yet.") (T 'Verder: bestanden meenemen' 'Next: take your files') },
        { Ga-Naar 'stick'; Toon-Fout (T 'De USB-stick maken lukte niet' 'Making the USB stick did not work') (T 'Haal de stick eruit, steek hem er weer in en probeer het opnieuw. Lukt het dan nog niet, probeer een andere USB-poort of een andere stick.' 'Unplug the stick, plug it in again and try again. If it still does not work, try another USB port or another stick.') 'The disk has already been initialized. Activity ID: {1ba05f16-7cf6-0008-ac5f-b31bf67cdd01}' },
        # De laatste pagina als je bestanden WEL mee zijn (zonder de waarschuwing bovenaan).
        { $script:BestandenMee = $true; Ga-Naar 'einde'; $script:BestandenMee = $false },
        # De twee andere tabbladen van 'Kies wat meegaat'.
        { Ga-Naar 'kiezen'; Toon-KiesTab 'meer' },
        { Ga-Naar 'kiezen'; Toon-KiesTab 'uit' }
    )
    $aantal = (Get-Volgorde).Count   # elke stap één keer, daarna de extra plaatjes
    for ($i = 0; $i -lt $aantal + $extra.Count; $i++) {
        if ($i -lt $aantal) {
            $script:Pagina = $i
            Toon-Pagina
        } else {
            & $extra[$i - $aantal]
        }
        # Werk ernaast (de controle, de grootte) eerst laten afmaken: anders staat er op het plaatje 'even kijken'.
        $klok = [System.Diagnostics.Stopwatch]::StartNew()
        while ($script:Werken.Count -gt 0 -and $klok.ElapsedMilliseconds -lt 60000) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 20 }
        $form.ActiveControl = $null
        [System.Windows.Forms.Application]::DoEvents()
        $bmp = New-Object System.Drawing.Bitmap((Px 880), (Px 560))
        $gr = [System.Drawing.Graphics]::FromImage($bmp); $gr.Clear($Achter); $gr.Dispose()
        for ($c = $form.Controls.Count - 1; $c -ge 0; $c--) {
            $ctl = $form.Controls[$c]
            if ($ctl.Visible) { $ctl.DrawToBitmap($bmp, $ctl.Bounds) }
        }
        $bmp.Save((Join-Path $FotoMap "overstap-$i.png"), [System.Drawing.Imaging.ImageFormat]::Png)
        $bmp.Dispose()
        $script:KiesTab = 'mappen'
        try {
            $r = $form.Bounds
            $scherm = New-Object System.Drawing.Bitmap($r.Width, $r.Height)
            $gr = [System.Drawing.Graphics]::FromImage($scherm)
            $gr.CopyFromScreen($r.Location, [System.Drawing.Point]::Empty, $r.Size)
            $gr.Dispose()
            $scherm.Save((Join-Path $FotoMap "scherm-$i.png"), [System.Drawing.Imaging.ImageFormat]::Png)
            $scherm.Dispose()
        } catch { Write-Output "Schermfoto lukte niet: $($_.Exception.Message)" }
    }
    # Het info-scherm 'Wat gaat er niet mee?' (een eigen venster): wachten tot het zoeken klaar is, dan een plaatje.
    $v = Nieuw-InfoVenster
    $v.StartPosition = 'Manual'
    $v.Location = New-Object System.Drawing.Point(0, 0)
    $v.Show()
    $klok = [System.Diagnostics.Stopwatch]::StartNew()
    while ($script:Werken.Count -gt 0 -and $klok.ElapsedMilliseconds -lt 60000) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 20 }
    [System.Windows.Forms.Application]::DoEvents()
    $bmp = New-Object System.Drawing.Bitmap($v.ClientSize.Width, $v.ClientSize.Height)
    for ($c = $v.Controls.Count - 1; $c -ge 0; $c--) {
        $ctl = $v.Controls[$c]
        if ($ctl.Visible) { $ctl.DrawToBitmap($bmp, $ctl.Bounds) }
    }
    $bmp.Save((Join-Path $FotoMap 'overstap-info.png'), [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    try {
        $r = $v.Bounds
        $scherm = New-Object System.Drawing.Bitmap($r.Width, $r.Height)
        $gr = [System.Drawing.Graphics]::FromImage($scherm)
        $gr.CopyFromScreen($r.Location, [System.Drawing.Point]::Empty, $r.Size)
        $gr.Dispose()
        $scherm.Save((Join-Path $FotoMap 'scherm-info.png'), [System.Drawing.Imaging.ImageFormat]::Png)
        $scherm.Dispose()
    } catch { Write-Output "Schermfoto van het info-scherm lukte niet: $($_.Exception.Message)" }
    $v.Close(); $v.Dispose()
    Remove-Item -LiteralPath (Split-Path $voorbeeld) -Recurse -Force -ErrorAction SilentlyContinue
    $form.Close()
    exit 0
}


if ($Taak -eq 'Zelftest') {
    # Alleen voor de bouwstraat op GitHub (windows-switch.yml): wat je niet op een plaatje ziet. Het werk loopt NAAST het
    # venster (het venster blijft bewegen), fouten komen netjes terug, de ISO wordt goed gelezen, en (met -IsoPad en
    # -SchijfNummer van een nep-stick uit een bestand) de stick wordt goed gemaakt en weer gewoon gemaakt.
    $script:ZtFouten = 0
    function Klopt([bool] $ok, [string] $wat) {
        # Meteen naar buiten (Console schrijft direct door): zo zie je ook bij een vastloper hoe ver het kwam.
        if ($ok) { [Console]::WriteLine("OK    $wat") } else { [Console]::WriteLine("FOUT  $wat"); $script:ZtFouten++ }
    }
    function Stap([string] $wat) { [Console]::WriteLine("--- $wat") }
    function Wacht-Werk([int] $ms = 120000) {
        $klok = [System.Diagnostics.Stopwatch]::StartNew()
        while ($script:Werken.Count -gt 0 -and $klok.ElapsedMilliseconds -lt $ms) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 15 }
    }
    $script:Zt = @{}

    Stap 'werk naast het venster'
    # 1. Het werk loopt op een andere draad dan het venster, en het venster ziet de voortgang onderweg.
    $label = New-Object System.Windows.Forms.Label
    $balk = Nieuw-Balk 0 0 200 $vlak
    $gezien = New-Object 'System.Collections.Generic.HashSet[string]'
    Start-Werk -Balk $balk -Label $label -Werk {
        for ($i = 1; $i -le 12; $i++) { & $Voortgang ($i * 8) "stap $i"; Start-Sleep -Milliseconds 120 }
        [System.Threading.Thread]::CurrentThread.ManagedThreadId
    } -Klaar { param($staat) $script:Zt.Draad = @($staat.Uitkomst)[-1]; $script:Zt.Fout1 = $staat.Fout }
    $klok = [System.Diagnostics.Stopwatch]::StartNew()
    while ($script:Werken.Count -gt 0 -and $klok.ElapsedMilliseconds -lt 30000) {
        [System.Windows.Forms.Application]::DoEvents(); [void]$gezien.Add($label.Text); Start-Sleep -Milliseconds 15
    }
    Klopt ($script:Zt.Draad -and $script:Zt.Draad -ne [System.Threading.Thread]::CurrentThread.ManagedThreadId -and -not $script:Zt.Fout1) "het werk loopt naast het venster (draad $($script:Zt.Draad))"
    Klopt ($gezien.Count -ge 4) "het venster ziet de voortgang onderweg ($($gezien.Count) verschillende teksten)"

    Stap 'een fout in het werk'
    # 2. Een fout in het werk komt terug als gewone tekst (geen vastgelopen venster).
    Start-Werk -Werk { throw 'kapot met opzet' } -Klaar { param($staat) $script:Zt.Fout2 = $staat.Fout }
    Wacht-Werk
    Klopt ($script:Zt.Fout2 -eq 'kapot met opzet') "een fout komt netjes terug ($($script:Zt.Fout2))"

    Stap 'functies in de runspace'
    # 3. De functies van het programma werken in de runspace, met wat je meegeeft (een extra map).
    $map = Join-Path $env:TEMP ('bugos-zelftest-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path (Join-Path $map 'Extra') | Out-Null
    [System.IO.File]::WriteAllBytes((Join-Path $map 'Extra\een.bin'), (New-Object byte[] 300000))
    $zonder = 0L
    Start-Werk -Werk { Get-MeeneemGrootte } -Klaar { param($staat) $script:Zt.Zonder = [int64](@($staat.Uitkomst)[-1]) }
    Wacht-Werk
    Start-Werk -Mee @{ ExtraMappen = @((Join-Path $map 'Extra')); CloudMee = $true } -Werk { Get-MeeneemGrootte } -Klaar { param($staat) $script:Zt.Met = [int64](@($staat.Uitkomst)[-1]); $script:Zt.Fout3 = $staat.Fout }
    Wacht-Werk
    Klopt (($script:Zt.Met - $script:Zt.Zonder) -eq 300000) "Get-MeeneemGrootte in de runspace telt de extra map mee ($($script:Zt.Zonder) -> $($script:Zt.Met) $($script:Zt.Fout3))"
    Start-Werk -TerugVars @('Deels') -Mee @{ ExtraMappen = @((Join-Path $map 'Extra')); CloudMee = $true; Doel = "$map\" } -Werk {
        $null = Invoke-Meenemen $Mee.Doel $Voortgang
        Test-Path -LiteralPath (Join-Path $Mee.Doel 'BugOS-Switch\bugos-switch.json')
    } -Klaar { param($staat) $script:Zt.Json = @($staat.Uitkomst)[-1]; $script:Zt.Fout4 = $staat.Fout; $script:Zt.Deels = $staat.Terug.ContainsKey('Deels') }
    Wacht-Werk 300000
    Klopt ($script:Zt.Json -eq $true -and $script:Zt.Deels -and -not $script:Zt.Fout4) "Invoke-Meenemen in de runspace: bugos-switch.json staat er, Deels komt terug ($($script:Zt.Fout4))"
    Klopt (Test-Path -LiteralPath (Join-Path $map 'BugOS-Switch\Extra')) 'de extra map is meegekopieerd'

    Stap 'kies wat meegaat: Niet mee en vinkjes'
    # 3b. Regels: een naam met * past op mappen en bestanden; een plek alleen daar; regels die niet kunnen, worden geweigerd.
    $r = ConvertTo-UitRegel '*node*'
    Klopt ($r.Soort -eq 'naam' -and $r.Patroon.IsMatch('node_modules') -and $r.Patroon.IsMatch('MyNode.txt') -and -not $r.Patroon.IsMatch('nod')) 'regel *node*: node_modules en MyNode.txt wel, nod niet'
    Klopt ((ConvertTo-UitRegel 'a[1].txt').Patroon.IsMatch('A[1].TXT') -and -not (ConvertTo-UitRegel 'a[1].txt').Patroon.IsMatch('a1.txt')) 'regel: [ en ] zijn gewone tekens, hoofdletters tellen niet'
    Klopt ((ConvertTo-UitRegel 'C:/Users/iemand/Oud/').Tekst -eq 'C:\Users\iemand\Oud') 'regel: een plek met / en een \ aan het eind wordt netjes'
    # (Niet $fout als naam: zo heet ook de rode kleur.)
    foreach ($slecht in @('*', '*.*', '', 'C:\Users\*', 'Documents\Oud', 'D:\', 'a|b')) {
        $reden = ''
        try { [void](ConvertTo-UitRegel $slecht) } catch { $reden = $_.Exception.Message }
        Klopt ($reden -ne '') "regel '$slecht' wordt geweigerd ($reden)"
    }
    Klopt ((Get-UsbAdvies 0L) -eq 8 -and (Get-UsbAdvies 20GB) -eq 32 -and (Get-UsbAdvies 100GB) -eq 128 -and (Get-UsbAdvies 0L 6.5e9) -eq 8 -and (Get-UsbAdvies 20GB 6.5e9) -eq 64) "USB-maat: 0 -> 8 GB, 20 GB -> 32 GB, 100 GB -> 128 GB; met BugOS erbij 20 GB -> 64 GB"
    # Past het op een stick? Een stick van '8 GB' is echt zo'n 7,45 miljard bytes (zoals Windows hem meet).
    $acht = [int64](8e9 * 0.93); $vier64 = [int64](64e9 * 0.93)
    Klopt ((Test-PastOpStick $acht 0L 6.5e9) -and -not (Test-PastOpStick $acht 20GB 6.5e9) -and (Test-PastOpStick $vier64 20GB 6.5e9) -and -not (Test-PastOpStick $vier64 60GB 6.5e9)) 'past op de stick: BugOS alleen op 8 GB wel, met 20 GB bestanden niet; op 64 GB met 20 GB wel, met 60 GB niet'
    # Elke stap één keer, altijd dezelfde (geen keuze die er stappen bij doet), en 'Kies wat meegaat' vóór de stick.
    Klopt (((Get-Volgorde) -join ',') -eq 'welkom,controle,kiezen,stick,bestanden,einde') "de stappen: $((Get-Volgorde) -join ', ')"
    # Een project met node_modules en een oude map, als extra map. De vaste zes zonder vinkje (van de bouwcomputer zelf).
    $proj = Join-Path $map 'Projecten'
    foreach ($b in @(@('app\node_modules\pakket\index.js', 50000), @('app\src\main.js', 7000), @('app\node-notities.txt', 3000), @('Oud\oud.bin', 11000))) {
        $pad = Join-Path $proj $b[0]
        New-Item -ItemType Directory -Force -Path (Split-Path $pad) | Out-Null
        [System.IO.File]::WriteAllBytes($pad, (New-Object byte[] $b[1]))
    }
    $zesUit = @($script:Mappen | ForEach-Object { "map:$($_.Naam)" })
    $regels = @('*node*', (Join-Path $proj 'Oud'))
    Start-Werk -Mee @{ ExtraMappen = @($proj); CloudMee = $true; NietMee = $zesUit; Uitsluiten = $regels } -Werk {
        [pscustomobject]@{ Namen = @((Get-Bestanden $Mee.ExtraMappen[0]) | ForEach-Object { $_.Name }); Grootte = (Get-MeeneemGrootte)
                           Uit = @(Get-Uitgesloten); Lijst = @(Get-Overzicht) }
    } -Klaar { param($staat) $script:Zt.Kies = @($staat.Uitkomst)[-1]; $script:Zt.Fout5 = $staat.Fout }
    Wacht-Werk
    $k = $script:Zt.Kies
    $namen = if ($k) { @($k.Namen) -join ',' } else { '(niets terug)' }
    Klopt ($k -and $namen -eq 'main.js' -and -not $script:Zt.Fout5) "Niet mee in de runspace: van het project telt alleen main.js ($namen $($script:Zt.Fout5))"
    # Een plek staat er voluit in (GetFullPath maakt van een korte naam als RUNNER~1 de lange).
    $oudRegel = [System.IO.Path]::GetFullPath($regels[1]).TrimEnd('\')
    $node = @($k.Uit | Where-Object { $_.Regel -eq '*node*' }) | Select-Object -First 1
    $oud = @($k.Uit | Where-Object { $_.Regel -eq $oudRegel }) | Select-Object -First 1
    $wat = (@($k.Uit | Where-Object { $_ }) | ForEach-Object { "$($_.Regel): $($_.Mappen) $($_.Bestanden) $($_.Bytes)" }) -join '; '
    Klopt ($node -and $node.Mappen -eq 1 -and $node.Bestanden -eq 1 -and $node.Bytes -eq 53000 -and $oud -and $oud.Mappen -eq 1 -and $oud.Bytes -eq 11000) "info-scherm: *node* = 1 map en 1 bestand (53000 bytes), de plek Oud = 1 map (11000) ($wat)"
    $projDing = @($k.Lijst | Where-Object { $_.Sleutel -eq "extra:$proj" }) | Select-Object -First 1
    $projBytes = if ($projDing) { $projDing.Bytes } else { '(niet in het overzicht)' }
    Klopt ($projDing -and $projDing.Bytes -eq 7000) "overzicht: het project telt 7000 bytes ($projBytes)"

    Stap 'kopiëren met Niet mee, en oude resten opruimen'
    # Eerst zonder regels (alles van het project gaat mee), dan met: wat nu niet meer mee moet, gaat van de schijf.
    $doel2 = Join-Path $env:TEMP ('bugos-zelftest-doel-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $doel2 | Out-Null
    Start-Werk -TerugVars @('Deels') -Mee @{ ExtraMappen = @($proj); CloudMee = $true; Doel = "$doel2\"; NietMee = $zesUit; Uitsluiten = @() } -Werk {
        $null = Invoke-Meenemen $Mee.Doel $Voortgang
        'klaar'
    } -Klaar { param($staat) $script:Zt.Fout6 = $staat.Fout }
    Wacht-Werk 300000
    $kopie = Join-Path $doel2 'BugOS-Switch\Extra\Projecten'
    Klopt ((Test-Path -LiteralPath (Join-Path $kopie 'app\node_modules\pakket\index.js')) -and -not $script:Zt.Fout6) "zonder regels gaat node_modules mee ($($script:Zt.Fout6))"
    Start-Werk -TerugVars @('Deels') -Mee @{ ExtraMappen = @($proj); CloudMee = $true; Doel = "$doel2\"; NietMee = ($zesUit + @('wifi', 'printers', 'programmas')); Uitsluiten = $regels } -Werk {
        $resten = @(Get-OudeResten (Join-Path $Mee.Doel 'BugOS-Switch'))
        $null = Invoke-Meenemen $Mee.Doel $Voortgang
        [pscustomobject]@{ Resten = $resten.Count }
    } -Klaar { param($staat) $script:Zt.Resten = @($staat.Uitkomst)[-1]; $script:Zt.Fout7 = $staat.Fout }
    Wacht-Werk 300000
    $resten = if ($script:Zt.Resten) { $script:Zt.Resten.Resten } else { '(niets terug)' }
    Klopt ($script:Zt.Resten -and $script:Zt.Resten.Resten -eq 3 -and -not $script:Zt.Fout7) "oude resten: de oude node_modules, node-notities.txt en Oud ($resten $($script:Zt.Fout7))"
    $nogDaar = @(@('app\node_modules', 'app\node-notities.txt', 'Oud') | Where-Object { Test-Path -LiteralPath (Join-Path $kopie $_) })
    Klopt ($nogDaar.Count -eq 0 -and (Test-Path -LiteralPath (Join-Path $kopie 'app\src\main.js'))) "met *node* en de plek Oud: weg van de schijf, main.js blijft (nog daar: $($nogDaar -join ', '))"
    $json = [System.IO.File]::ReadAllText((Join-Path $doel2 'BugOS-Switch\bugos-switch.json'), [System.Text.Encoding]::UTF8) | ConvertFrom-Json
    $velden = @($json.PSObject.Properties | ForEach-Object { $_.Name })
    Klopt (($velden -notcontains 'wifi') -and ($velden -notcontains 'printers') -and (@($json.uitgesloten) -contains '*node*') -and (@($json.niet_mee) -contains 'wifi') -and @($json.mappen).Count -eq 0 -and @($json.extra).Count -eq 1) "bugos-switch.json: zonder wifi en printers, met uitgesloten en niet_mee, geen vaste mappen, 1 extra map ($($velden -join ','))"
    Remove-Item -LiteralPath $doel2 -Recurse -Force -ErrorAction SilentlyContinue

    Stap 'checking the copy afterwards'
    # Test-Kopie: a file robocopy left out is copied once more; a file that cannot be read is reported, with its name
    # in copy-log.txt (2026-12 review: files must never stay behind silently).
    $kb = Join-Path $map 'Controle\bron'; $kk = Join-Path $map 'Controle\kopie'
    New-Item -ItemType Directory -Force -Path (Join-Path $kb 'sub'), $kk | Out-Null
    foreach ($n in @('a.bin', 'sub\b.bin', 'slot.bin')) { [System.IO.File]::WriteAllBytes((Join-Path $kb $n), (New-Object byte[] 1000)) }
    Copy-Item -LiteralPath (Join-Path $kb 'a.bin') -Destination $kk
    $script:CopyLog = Join-Path $map 'Controle\copy-log.txt'
    $script:CloudMee = $true
    $slot = [System.IO.File]::Open((Join-Path $kb 'slot.bin'), 'Open', 'Read', 'None')
    try { $mist = Test-Kopie $kb $kk 'Controle' } finally { $slot.Dispose() }
    $logTekst = if (Test-Path -LiteralPath $script:CopyLog) { [System.IO.File]::ReadAllText($script:CopyLog) } else { '' }
    Klopt ($mist -eq 1 -and (Test-Path -LiteralPath (Join-Path $kk 'sub\b.bin')) -and $logTekst -match 'slot\.bin') "Test-Kopie: a missed file is copied after all, a locked one is reported in copy-log.txt ($mist)"
    Klopt ((Test-Kopie $kb $kk 'Controle') -eq 0) 'Test-Kopie: once everything is there, nothing is missing'
    $script:CopyLog = $null
    # A chosen folder that is gone (a USB disk that is not connected) is reported, never skipped silently.
    $weg = Join-Path $map 'NietAangesloten'
    $doel3 = Join-Path $env:TEMP ('bugos-zelftest-doel3-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $doel3 | Out-Null
    Start-Werk -TerugVars @('Deels') -Mee @{ ExtraMappen = @($proj, $weg); CloudMee = $true; Doel = "$doel3\"; NietMee = ($zesUit + @('wifi', 'printers', 'programmas')); Uitsluiten = @() } -Werk {
        $null = Invoke-Meenemen $Mee.Doel $Voortgang
        'klaar'
    } -Klaar { param($staat) $script:Zt.Deels3 = @($staat.Terug['Deels']); $script:Zt.Fout8 = $staat.Fout }
    Wacht-Werk 300000
    $json3 = [System.IO.File]::ReadAllText((Join-Path $doel3 'BugOS-Switch\bugos-switch.json'), [System.Text.Encoding]::UTF8) | ConvertFrom-Json
    Klopt ((@($script:Zt.Deels3) -contains 'NietAangesloten') -and (@($json3.deels) -contains 'NietAangesloten') -and $json3.log -eq 'copy-log.txt' -and -not $script:Zt.Fout8) "a missing extra folder: in Deels and in bugos-switch.json, with copy-log.txt ($(@($script:Zt.Deels3) -join ',') $($script:Zt.Fout8))"
    Remove-Item -LiteralPath $doel3 -Recurse -Force -ErrorAction SilentlyContinue

    Stap 'de pagina Kies wat meegaat'
    # De pagina zelf: hij opent, rekent (naast het venster) en de kaart zegt daarna een maat. Een vinkje uit telt meteen.
    Set-NietMee @(); Set-Uitsluiten @()
    $script:ExtraMappen.Clear(); $script:ExtraMappen.Add($proj)
    Ga-Naar 'kiezen'
    Wacht-Werk
    Klopt ($null -ne $script:Overzicht -and -not $script:W.kaart.Tag.Bezig -and $script:W.kaart.Tag.Advies -match '\d+ GB') "de kaart: $($script:W.kaart.Tag.Groot), $($script:W.kaart.Tag.Advies), $($script:W.kaart.Tag.Stick)"
    $voor = Get-GekozenTotaal
    $vinkje = @($script:W.tabVlak.Controls | Where-Object { $_ -is [System.Windows.Forms.CheckBox] -and $_.Tag.Sleutel -eq "extra:$proj" }) | Select-Object -First 1
    if ($vinkje) { $vinkje.Checked = $false }
    Klopt ($vinkje -and $script:NietMee.Contains("extra:$proj") -and ($voor - (Get-GekozenTotaal)) -eq 71000) "een vinkje uit: het project gaat niet mee, het totaal is meteen 71000 bytes kleiner ($voor -> $(Get-GekozenTotaal))"
    foreach ($tab in @('meer', 'uit', 'mappen')) { Toon-KiesTab $tab }
    Klopt ($script:KiesTab -eq 'mappen' -and $script:W.tabVlak.Controls.Count -gt 0) 'de drie tabbladen openen'
    Klopt ($script:W.kaart.Tag.Stick -ne '') "de kaart zegt iets over je stick ($($script:W.kaart.Tag.Stick))"
    Set-NietMee @(); $script:ExtraMappen.Clear()

    Stap 'de stap USB-stick maken is verplicht'
    # Zonder BugOS-stick geen 'Volgende' (wens van de eigenaar, 2026-11-30); met een BugOS-stick wel.
    Ga-Naar 'stick'
    Klopt ($verder.Enabled -eq $script:StickKlaar) "Volgende staat $(if ($verder.Enabled) { 'aan' } else { 'uit' }), BugOS-stick gevonden: $($script:StickKlaar)"
    $script:StickKlaar = $false; Zet-Navigatie
    Klopt (-not $verder.Enabled) 'zonder BugOS-stick kun je niet verder'
    $script:StickKlaar = $true; Zet-Navigatie
    Klopt ($verder.Enabled) 'met een BugOS-stick wel'
    $script:StickKlaar = $false

    Stap 'de ISO lezen'
    # 4. De ISO zelf lezen (gemaakt met pycdlib zoals xorriso -R: alleen Rock Ridge-namen, geen Joliet).
    if ($IsoPad) {
        $info = Get-IsoStickInfo $IsoPad
        Klopt ($info.Bruikbaar) "de test-ISO kan op een bruikbare stick (merkteken gevonden; mist: $($info.Mist -join ', '))"
        Klopt ((Get-IsoGrootte $info.Kaart 'LiveOS/squashfs.img') -eq 3000000) 'de grootte van LiveOS/squashfs.img klopt'
        Klopt ($info.Kaart.Bestanden.ContainsKey('liveos/SQUASHFS.IMG')) 'namen: hoofdletters tellen niet'
        $grub = [System.Text.Encoding]::UTF8.GetString((Read-IsoBytes $info.Kaart 'EFI/BOOT/grub.cfg'))
        $om = ConvertTo-StickGrub $grub
        Klopt ($om -match 'root=live:LABEL=BUGOS ' -and $om -match "-l 'BUGOS START'" -and $om -notmatch 'CDLABEL') 'grub.cfg voor de stick: BugOS op BUGOS, de kernel op BUGOS START'
        $oud = Join-Path $env:TEMP 'bugos-zelftest-oud.iso'
        $b = [System.IO.File]::ReadAllBytes($IsoPad)
        $tekst = [System.Text.Encoding]::ASCII.GetString($b)
        # Het merkteken uit élke grub.cfg halen (er zijn er twee: EFI/BOOT en EFI/fedora).
        $plek = $tekst.IndexOf('bugos.stick=2')
        while ($plek -ge 0) {
            foreach ($k in 0..12) { $b[$plek + $k] = [byte][char]'x' }
            $plek = $tekst.IndexOf('bugos.stick=2', $plek + 13)
        }
        [System.IO.File]::WriteAllBytes($oud, $b)
        Klopt (-not (Get-IsoStickInfo $oud).Bruikbaar) 'een ISO zonder merkteken: de oude manier'
        $nep = Join-Path $env:TEMP 'bugos-zelftest-nep.iso'
        [System.IO.File]::WriteAllBytes($nep, (New-Object byte[] 100000))
        $fout = ''
        try { [void](Read-IsoMap $nep) } catch { $fout = $_.Exception.Message }
        Klopt ($fout -ne '') "geen ISO: een gewone foutmelding ($fout)"
    }

    Stap 'de stick op een nep-stick'
    # 5. De stick op een nep-stick (VHD): bruikbaar maken, nakijken, en weer gewoon maken (als beheerder-taak).
    if ($IsoPad -and $SchijfNummer -ge 0) {
        $teksten = New-Object 'System.Collections.Generic.List[string]'
        # Eerst een 'backup van een eerdere keer' op de nep-stick (zoals na 'Bestanden meenemen'), zodat we zien dat die
        # het maken van de stick overleeft (-Bewaar: zolang op de computer, daarna terug).
        Clear-Stick $SchijfNummer -Test
        $oudDeel = New-Partition -DiskNumber $SchijfNummer -UseMaximumSize
        Format-Volume -Partition $oudDeel -FileSystem exFAT -NewFileSystemLabel 'USB-STICK' -Confirm:$false | Out-Null
        $oudLetter = Get-Letter $SchijfNummer $oudDeel.PartitionNumber
        New-Item -ItemType Directory -Force -Path (Join-Path $oudLetter 'BugOS-Switch\Documenten') | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $oudLetter 'BugOS-Switch\bugos-switch.json'), '{"formaat":2}')
        [System.IO.File]::WriteAllBytes((Join-Path $oudLetter 'BugOS-Switch\Documenten\brief.bin'), (New-Object byte[] 12345))
        $bewaar = Join-Path $env:TEMP ('bugos-zelftest-bewaard-' + [guid]::NewGuid().ToString('N'))
        $letter = Write-BugOSStick $IsoPad $SchijfNummer { param($p, $t) $teksten.Add("$p $t") } '' -Test -Bewaar $bewaar
        $delen = @(Get-Partition -DiskNumber $SchijfNummer | Sort-Object PartitionNumber)
        Klopt ($delen.Count -eq 2) "twee delen op de stick ($($delen.Count))"
        Klopt ([int]$delen[0].MbrType -eq 0xEF -and $delen[0].IsActive -and -not ("$($delen[0].DriveLetter)" -match '[A-Z]')) "deel 1: opstartdeel van type EF, actief, zonder letter ($($delen[0].MbrType) $($delen[0].IsActive))"
        $vol2 = $delen[1] | Get-Volume
        Klopt ($vol2.FileSystem -eq 'exFAT' -and $vol2.FileSystemLabel -eq 'BUGOS') "deel 2: exFAT met de naam BUGOS ($($vol2.FileSystem) $($vol2.FileSystemLabel))"
        Klopt (@(Get-Volume | Where-Object { $_.FileSystemLabel -like 'BUGOS*' -and "$($_.DriveLetter)" -match '[A-Z]' -and (Get-Partition -DriveLetter $_.DriveLetter -ErrorAction SilentlyContinue).DiskNumber -eq $SchijfNummer }).Count -eq 1) 'Windows ziet maar één schijf van de stick: BUGOS'
        $squash = Join-Path $letter 'LiveOS\squashfs.img'
        Klopt ((Test-Path -LiteralPath $squash) -and (Get-Item -LiteralPath $squash).Length -eq 3000000) 'LiveOS\squashfs.img staat op BUGOS, heel'
        Klopt (Test-Path -LiteralPath (Join-Path $letter 'Over deze BugOS-stick.txt')) 'een uitleg op de stick'
        $brief = Join-Path $letter 'BugOS-Switch\Documenten\brief.bin'
        Klopt ((Test-Path -LiteralPath (Join-Path $letter 'BugOS-Switch\bugos-switch.json')) -and (Test-Path -LiteralPath $brief) -and (Get-Item -LiteralPath $brief).Length -eq 12345) 'de backup van een eerdere keer staat na het maken weer op de stick'
        Klopt (-not (Test-Path -LiteralPath $bewaar)) 'de tijdelijke kopie van de backup op de computer is weer opgeruimd'
        Klopt (-not (Test-Path -LiteralPath (Join-Path $letter 'BugOS-keuze.json'))) 'geen BugOS-keuze.json meer (de keuze maak je in het installatieprogramma)'
        $gevonden = Get-BugOSStickVolume -Test
        Klopt ($gevonden -and $gevonden.Letter -eq $letter.TrimEnd('\')) "Get-BugOSStickVolume vindt de nieuwe BugOS-stick ($(if ($gevonden) { $gevonden.Letter } else { 'niets' }))"
        Klopt (@($teksten | Where-Object { $_ -match '^\d+ BugOS op de stick' }).Count -ge 1) 'voortgang in procenten tijdens het kopiëren'
        # Het opstartdeel even zichtbaar maken om na te kijken.
        Set-Partition -DiskNumber $SchijfNummer -PartitionNumber 1 -MbrType 0x0C
        Add-PartitionAccessPath -DiskNumber $SchijfNummer -PartitionNumber 1 -AssignDriveLetter
        Start-Sleep -Seconds 1
        $efi = "$((Get-Partition -DiskNumber $SchijfNummer -PartitionNumber 1).DriveLetter):\"
        $cfg = [System.IO.File]::ReadAllText((Join-Path $efi 'EFI\BOOT\grub.cfg'))
        Klopt ((Test-Path (Join-Path $efi 'EFI\BOOT\BOOTX64.EFI')) -and (Test-Path (Join-Path $efi 'images\pxeboot\vmlinuz')) -and (Test-Path (Join-Path $efi 'images\pxeboot\initrd.img'))) 'opstartdeel: shim, kernel en initrd'
        Klopt ($cfg -match 'root=live:LABEL=BUGOS ' -and $cfg -match "'BUGOS START'" -and [int][char]$cfg[0] -ne 0xFEFF) 'opstartdeel: grub.cfg voor de stick, zonder BOM'
        Klopt ((Get-Volume -DriveLetter $efi.Substring(0, 1)).FileSystemLabel -eq 'BUGOS START') 'opstartdeel heet BUGOS START'
        Remove-PartitionAccessPath -DiskNumber $SchijfNummer -PartitionNumber 1 -AccessPath $efi

        Stap 'the backup is never lost'
        # What would be lost is listed before the wipe: your own files, and what is still needed on that disk.
        [System.IO.File]::WriteAllText((Join-Path $letter 'eigen.txt'), 'mine')
        $o = Get-StickOverzicht $SchijfNummer @((Join-Path $letter 'eigen.txt'), 'C:\Windows')
        Klopt ($o.Map -and $o.Andere -eq 1 -and @($o.Botst).Count -eq 1) "Get-StickOverzicht: the backup, 1 other file, and 1 needed place on the stick ($($o.Andere) $(@($o.Botst) -join ','))"
        # An existing keep folder is never written over: safety stop, and nothing is erased.
        $bestaat = Join-Path $env:TEMP ('bugos-zelftest-bestaat-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Force -Path $bestaat | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $bestaat 'heel.txt'), 'the full copy')
        $stop = ''
        try { [void](Write-BugOSStick $IsoPad $SchijfNummer { param($p, $t) } '' -Test -Bewaar $bestaat) } catch { $stop = $_.Exception.Message }
        Klopt ($stop -ne '' -and (Test-Path -LiteralPath (Join-Path $letter 'eigen.txt')) -and (Test-Path -LiteralPath (Join-Path $bestaat 'heel.txt'))) "an existing keep folder: safety stop, the stick and the folder stay as they were ($stop)"
        Remove-Item -LiteralPath $bestaat -Recurse -Force -ErrorAction SilentlyContinue
        # A backup kept on this computer at an earlier attempt goes onto the new stick, and only then away here.
        Remove-Item -LiteralPath (Join-Path $letter 'BugOS-Switch') -Recurse -Force
        $eerder = Join-Path $env:TEMP ('bugos-zelftest-eerder-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Force -Path (Join-Path $eerder 'Documents') | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $eerder 'bugos-switch.json'), '{"versie":2}')
        [System.IO.File]::WriteAllBytes((Join-Path $eerder 'Documents\eerder.bin'), (New-Object byte[] 4321))
        $letter = Write-BugOSStick $IsoPad $SchijfNummer { param($p, $t) } '' -Test -Bewaar $eerder
        # (Not $terug: that is the Back button.)
        $terugPad = Join-Path $letter 'BugOS-Switch\Documents\eerder.bin'
        Klopt ((Test-Path -LiteralPath $terugPad) -and (Get-Item -LiteralPath $terugPad).Length -eq 4321 -and -not (Test-Path -LiteralPath $eerder)) 'a backup kept at an earlier attempt is on the new stick, and only then gone from the computer'
        Stap 'weer gewoon maken (beheerder-taak)'
        # Weer gewoon maken, als beheerder-taak zoals in het venster (voortgang via het bestand, het venster blijft bewegen).
        $disk = Get-Disk -Number $SchijfNummer
        $gestart = Start-BeheerderTaak @('-Taak', 'Herstel', '-SchijfNummer', [string]$SchijfNummer, '-SchijfId', "`"$($disk.UniqueId)`"", '-TestSchijf') -Klaar { param($r) $script:Zt.Herstel = $r }
        Wacht-Werk 180000
        Klopt ($gestart -and $script:Zt.Herstel -and $script:Zt.Herstel.Code -eq 0) "stick weer gewoon maken als beheerder-taak ($($script:Zt.Herstel.Code) $($script:Zt.Herstel.Fout))"
        $na = @(Get-Partition -DiskNumber $SchijfNummer)
        Klopt ($na.Count -eq 1 -and ($na[0] | Get-Volume).FileSystemLabel -eq 'USB-STICK') "daarna: één gewone schijf USB-STICK ($($na.Count))"
        $fout = ''
        try { Test-StickSchijf (Get-Disk -Number $SchijfNummer) } catch { $fout = $_.Exception.Message }
        Klopt ($fout -ne '') 'zonder -Test weigert de Switch een schijf die geen USB-stick is'
        $fout = ''
        $c = Get-Disk | Where-Object { $_.IsBoot } | Select-Object -First 1
        try { Test-StickSchijf $c -Test } catch { $fout = $_.Exception.Message }
        Klopt ($fout -ne '') 'nooit de schijf van Windows, ook niet in de zelftest'
    }
    Remove-Item -LiteralPath $map -Recurse -Force -ErrorAction SilentlyContinue
    [Console]::WriteLine('')
    [Console]::WriteLine("$($script:ZtFouten) fout(en).")
    exit ([int]($script:ZtFouten -gt 0))
}

Toon-Pagina
[void]$form.ShowDialog()
