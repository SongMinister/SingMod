# SingMod-Patcher (PS3)

*English below.*

SingMod erweitert **SingStar für PS3** um eine Warteschlange, Songwünsche und Gast-Fotos vom Handy. Es läuft als
eigenes Spiel „SingStar SingMod“ im XMB, die Original-SingStar bleibt unverändert.

Der Patcher macht aus deiner SingStar-pkg die SingMod-pkg. Er enthält **keine Dateien von Sony und keine
Schlüssel**: Alle Originaldaten kommen aus deinen eigenen Dateien, mitgeliefert werden nur die SingMod-Änderungen.

## Bilder

| Hauptmenü | Mitmachen |
|---|---|
| ![Hauptmenü mit Mitmachen und Warteschlange](screenshots/hauptmenue.png) | ![Mitmachen-Seite mit QR-Code](screenshots/mitmachen.png) |
| **Warteschlange** | **Auf dem Handy** |
| ![Warteschlange mit Songwünschen](screenshots/warteschlange.png) | <img src="screenshots/handy.jpg" alt="Wunschseite auf dem Handy" width="260"> |

- **Mitmachen:** Gäste scannen den QR-Code und landen auf der Wunschseite – ohne App, direkt vom Spiel ausgeliefert.
- **Warteschlange:** Wünsche erscheinen sofort, lassen sich umsortieren, löschen und direkt starten.
- **Auf dem Handy:** Songs suchen und wünschen, jubeln (Klatschen bis Riesenjubel) und ein Foto fürs Party-Profil schicken.

*Bilder: Menüs der PS4-Fassung, auf der PS3 gleich. QR-Code und Adresse unkenntlich gemacht.*

## Voraussetzungen

1. SingStar für PS3 (EU) als gepatchte pkg: Content-ID `EP9000-NPEA00374_00-SINGSTARPS3V0100`, Version 04.00
2. der SingStar Digital Enabler als ISO (`SSENABLER`)
3. [RPCS3](https://rpcs3.net) (kostenloser PS3-Emulator) – entschlüsselt das EBOOT, keine Firmware nötig.
   In einen normalen Ordner entpacken (z. B. `C:\RPCS3`), nicht direkt aus dem Archiv starten.
4. eine PS3 mit CFW und Paket-Installer

Andere Fassungen (z. B. US `NPUA80756`) werden nicht unterstützt.

## Benutzung

1. pkg und ISO in einen Ordner legen.
2. Die pkg auf `SingMod-Patcher-v*.exe` ziehen (oder die exe doppelklicken und die pkg auswählen).
3. RPCS3 sucht der Patcher selbst; findet er es nicht, fragt er nach `rpcs3.exe`.
4. Nach etwa 30 Sekunden liegt `SingMod_v*.pkg` daneben. Der Patcher prüft am Ende die Prüfsumme.
5. pkg auf einen USB-Stick kopieren und auf der PS3 installieren.

## Wie es funktioniert

- Die pkg wird entpackt (Debug-pkg, `src/ps3pkg.py`).
- Das EBOOT entschlüsselt dein RPCS3 (`rpcs3 --no-gui --decrypt`); der Patcher setzt die SingMod-Änderungen ein
  und signiert es neu wie `make_self_npdrm` aus PSL1GHT (`src/ps3_self.py`).
- `main.psarc` wird neu gepackt: unveränderte Einträge aus deiner Datei, geänderte als Unterschied dazu.
- Der Enabler (`PACK0.PKD`) kommt aus deiner ISO.
- Daraus entsteht die neue pkg; ihre Prüfsumme muss mit der getesteten SingMod-Version übereinstimmen.

## Selbst bauen

Python 3.12 mit `cryptography` und `pyinstaller`, dann:

```powershell
powershell -File build.ps1
```

Ergebnis: `dist/SingMod-Patcher-v<Version>.exe`.

## Rechtliches

Inoffizielles Fanprojekt, nicht mit Sony Interactive Entertainment verbunden. SingStar und PlayStation sind Marken
von Sony Interactive Entertainment. Benutzung auf eigene Gefahr.

Lizenz: GPLv3 (siehe `LICENSE`). `src/ps3_self.py` baut `make_self_npdrm` von geohot (PSL1GHT, GPLv3) nach,
`src/ps3pkg.py` das pkg-Format von PSL1GHTs `pkg.py`.

---

# SingMod Patcher (PS3)

SingMod adds a queue, song requests and guest photos from phones to **SingStar for PS3**. It runs as its own game
"SingStar SingMod" in the XMB; the original SingStar stays untouched.

The patcher turns your SingStar pkg into the SingMod pkg. It contains **no Sony files and no keys**: all original
data comes from your own files, only the SingMod changes are included.

Screenshots: see above (main menu, "Mitmachen" page with QR code, queue, request page on the phone).

## Requirements

1. SingStar for PS3 (EU) as a patched pkg: content ID `EP9000-NPEA00374_00-SINGSTARPS3V0100`, version 04.00
2. the SingStar Digital Enabler as an ISO (`SSENABLER`)
3. [RPCS3](https://rpcs3.net) (free PS3 emulator) – decrypts the EBOOT, no firmware needed.
   Unpack it to a normal folder (e.g. `C:\RPCS3`), do not run it straight from the archive.
4. a PS3 with CFW and a package installer

Other versions (e.g. US `NPUA80756`) are not supported.

## Usage

1. Put the pkg and the ISO in one folder.
2. Drop the pkg onto `SingMod-Patcher-v*.exe` (or double-click the exe and pick the pkg).
3. The patcher looks for RPCS3 itself; if it cannot find it, it asks for `rpcs3.exe`.
4. After about 30 seconds `SingMod_v*.pkg` appears next to it. The patcher verifies its checksum.
5. Copy the pkg to a USB stick and install it on the PS3.

## Build

Python 3.12 with `cryptography` and `pyinstaller`, then `powershell -File build.ps1`.

## Legal

Unofficial fan project, not affiliated with Sony Interactive Entertainment. SingStar and PlayStation are trademarks
of Sony Interactive Entertainment. Use at your own risk. License: GPLv3 (see `LICENSE`).
