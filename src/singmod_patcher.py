"""SingMod-Patcher: macht aus der gepatchten SingStar-pkg (PS3, EU, NPEA00374) die aktuelle SingMod-pkg.

Bedienung: die SingStar-pkg (und wenn noetig die Enabler-ISO und rpcs3.exe) auf SingMod-Patcher.exe ziehen – oder
die exe doppelklicken und die Datei(en) auswaehlen. Ergebnis: SingMod_v<ver>.pkg neben der Eingabe-pkg.

Der Patcher enthaelt keine Sony-Dateien und keine Schluessel: alles Originale kommt aus der pkg/ISO des Nutzers, das
EBOOT entschluesselt das RPCS3 des Nutzers (rpcs3 --no-gui --decrypt, ohne Firmware moeglich). Mitgeliefert werden
nur die SingMod-Aenderungen (Patchdaten, erzeugt mit tools/patcher_make.py).
"""
import glob
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import ps3pkg  # noqa: E402
import ps3_self  # noqa: E402

BLOCK = 65536


# ------------------------------------------------------------------ Texte (de/en)

def _lang():
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "de" if lid & 0x3FF == 0x07 else "en"
    except Exception:
        return "de" if os.environ.get("LANG", "").startswith("de") else "en"


LANG = _lang()
TXT = {
    "title": ("SingMod-Patcher {v}", "SingMod Patcher {v}"),
    "pick_pkg": ("SingStar-pkg (NPEA00374) auswaehlen", "Select the SingStar pkg (NPEA00374)"),
    "pick_iso": ("SingStar Digital Enabler (ISO) auswaehlen", "Select the SingStar Digital Enabler (ISO)"),
    "no_pkg": ("Keine pkg angegeben.", "No pkg given."),
    "read": ("Lese {f} ...", "Reading {f} ..."),
    "wrong_region": ("Diese pkg ist {cid}.\nUnterstuetzt wird nur die EU-Fassung EP9000-NPEA00374 (gepatcht, Version 04.00).",
                     "This pkg is {cid}.\nOnly the EU version EP9000-NPEA00374 (patched, version 04.00) is supported."),
    "is_singmod": ("Das ist bereits eine SingMod-pkg. Bitte die SingStar-pkg (NPEA00374) verwenden.",
                   "This is already a SingMod pkg. Please use the SingStar pkg (NPEA00374)."),
    "bad_file": ("Unerwarteter Inhalt: {f}\nDie pkg passt nicht zu diesem Patcher (andere Fassung oder beschaedigt).",
                 "Unexpected content: {f}\nThe pkg does not match this patcher (other version or damaged)."),
    "no_iso": ("Enabler-ISO nicht gefunden. Bitte die Datei \"SingStar Digital Enabler [SSENABLER].iso\" mit auf den "
               "Patcher ziehen oder in denselben Ordner wie die pkg legen.",
               "Enabler ISO not found. Drop \"SingStar Digital Enabler [SSENABLER].iso\" onto the patcher together "
               "with the pkg, or put it in the same folder as the pkg."),
    "bad_iso": ("{f} ist nicht der passende SingStar Digital Enabler.", "{f} is not the matching SingStar Digital Enabler."),
    "pick_rpcs3": ("rpcs3.exe auswaehlen (PS3-Emulator RPCS3, entschluesselt das EBOOT)",
                   "Select rpcs3.exe (PS3 emulator RPCS3, decrypts the EBOOT)"),
    "no_rpcs3": ("RPCS3 nicht gefunden. Der Patcher braucht den kostenlosen PS3-Emulator RPCS3 (rpcs3.net), um das "
                 "EBOOT zu entschluesseln (keine Firmware noetig). RPCS3 in einen normalen Ordner entpacken (z. B. "
                 "C:\\RPCS3) und rpcs3.exe zusammen mit der pkg auf den Patcher ziehen.",
                 "RPCS3 not found. The patcher needs the free PS3 emulator RPCS3 (rpcs3.net) to decrypt the EBOOT "
                 "(no firmware needed). Unpack RPCS3 to a normal folder (e.g. C:\\RPCS3) and drop rpcs3.exe onto "
                 "the patcher together with the pkg."),
    "rpcs3_temp": ("RPCS3 liegt in einem Temp-Ordner ({f}) und startet von dort nicht. Bitte RPCS3 in einen normalen "
                   "Ordner entpacken (z. B. C:\\RPCS3), nicht direkt aus dem Archiv starten.",
                   "RPCS3 is in a temp folder ({f}) and does not start from there. Unpack RPCS3 to a normal folder "
                   "(e.g. C:\\RPCS3) instead of running it from the archive."),
    "rpcs3_fail": ("RPCS3 konnte das EBOOT nicht entschluesseln (Rueckgabe {c}). Bitte ein aktuelles RPCS3 verwenden.",
                   "RPCS3 could not decrypt the EBOOT (exit code {c}). Please use a current RPCS3."),
    "step_rpcs3": ("Entschluessele EBOOT mit RPCS3 ({f}) ...", "Decrypting EBOOT with RPCS3 ({f}) ..."),
    "step_unpack": ("Entpacke die SingStar-pkg ...", "Unpacking the SingStar pkg ..."),
    "step_eboot": ("Baue EBOOT.BIN ...", "Building EBOOT.BIN ..."),
    "step_psarc": ("Baue main.psarc ...", "Building main.psarc ..."),
    "step_files": ("Lege SingMod-Dateien an ...", "Adding SingMod files ..."),
    "step_pack": ("Packe {f} ...", "Packing {f} ..."),
    "done": ("Fertig: {f}\nPruefsumme stimmt (identisch mit der getesteten SingMod {v}).",
             "Done: {f}\nChecksum OK (identical to the tested SingMod {v})."),
    "sha_warn": ("Fertig: {f}\nACHTUNG: Pruefsumme weicht ab – bitte nicht installieren und dem Autor melden.",
                 "Done: {f}\nWARNING: checksum differs – please do not install it, report it to the author."),
    "install": ("Installation: pkg auf USB-Stick kopieren, auf der PS3 mit dem Paket-Installer (Debug-pkg) installieren.\n"
                "Im XMB erscheint danach \"SingStar SingMod {v}\".",
                "Install: copy the pkg to a USB stick and install it on the PS3 with the package installer (debug pkg).\n"
                "\"SingStar SingMod {v}\" then appears in the XMB."),
    "error": ("Fehler: {e}", "Error: {e}"),
    "enter": ("Eingabetaste zum Beenden ...", "Press Enter to exit ..."),
}


def T(key, **kw):
    de, en = TXT[key]
    return (de if LANG == "de" else en).format(**kw)


class PatchError(Exception):
    pass


# ------------------------------------------------------------------ PSARC (nur roh gespeicherte Eintraege schreiben)

def psarc_read(path):
    """-> (namen, lesefunktion(name) -> bytes)"""
    f = open(path, "rb")
    head = f.read(32)
    magic, _maj, _min, _comp, toclen, tes, cnt, bs, _fl = struct.unpack(">4sHH4sIIIII", head)
    if magic != b"PSAR":
        raise PatchError("main.psarc: kein PSARC")
    raw = f.read(toclen - 32)
    ents = []
    for i in range(cnt):
        e = raw[i * tes:(i + 1) * tes]
        ents.append((struct.unpack(">I", e[16:20])[0], int.from_bytes(e[20:25], "big"), int.from_bytes(e[25:30], "big")))
    nb = {65536: 2, 16777216: 3}.get(bs, 4)
    tab = raw[cnt * tes:]
    table = [int.from_bytes(tab[i:i + nb], "big") for i in range(0, len(tab) - nb + 1, nb)]

    def entry(e):
        import zlib
        bi, left, pos = e
        out = bytearray()
        while left > 0:
            stored = table[bi] or bs
            f.seek(pos)
            d = f.read(stored)
            want = min(bs, left)
            out += d if stored == want else zlib.decompress(d)
            left -= want
            pos += stored
            bi += 1
        return bytes(out)

    names = entry(ents[0]).decode("utf-8").split("\n")
    idx = {n: ents[i + 1] for i, n in enumerate(names)}
    return names, (lambda n: entry(idx[n])), f


def psarc_write(path, items):
    """items: [(name, bytes)] – wie StarDex psarc.create(flags=1, compress=False)."""
    names = [n for n, _ in items]
    manifest = "\n".join(names).encode("utf-8")
    datas = [manifest] + [d for _, d in items]
    nblocks = [max(1, -(-len(d) // BLOCK)) for d in datas]
    toclen = 32 + len(datas) * 30 + sum(nblocks) * 2
    table, toc = [], bytearray()
    pos = toclen
    for i, d in enumerate(datas):
        md5 = b"\0" * 16 if i == 0 else hashlib.md5(names[i - 1].upper().encode("utf-8")).digest()
        toc += md5 + struct.pack(">I", len(table)) + len(d).to_bytes(5, "big") + pos.to_bytes(5, "big")
        if not d:
            table.append(0)
        for k in range(0, len(d), BLOCK):
            c = len(d[k:k + BLOCK])
            table.append(0 if c == BLOCK else c)
        pos += len(d)
    head = struct.pack(">4sHH4sIIIII", b"PSAR", 1, 4, b"zlib", toclen, 30, len(datas), BLOCK, 1)
    with open(path, "wb") as o:
        o.write(head + toc + b"".join(v.to_bytes(2, "big") for v in table))
        for d in datas:
            o.write(d)


# ------------------------------------------------------------------ ISO9660 (Enabler)

def iso_read_file(path, want=("PS3_GAME", "USRDIR", "PACK0.PKD")):
    with open(path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        if pvd[1:6] != b"CD001":
            return None
        root = pvd[156:190]
        lba, size = struct.unpack("<I", root[2:6])[0], struct.unpack("<I", root[10:14])[0]
        for part in want:
            f.seek(lba * 2048)
            d = f.read(size)
            i, found = 0, None
            while i < len(d):
                L = d[i]
                if L == 0:
                    i = (i // 2048 + 1) * 2048
                    continue
                r = d[i:i + L]
                nm = r[33:33 + r[32]].decode("latin1").split(";")[0].upper()
                if nm == part:
                    found = (struct.unpack("<I", r[2:6])[0], struct.unpack("<I", r[10:14])[0])
                    break
                i += L
            if not found:
                return None
            lba, size = found
        f.seek(lba * 2048)
        return f.read(size)


# ------------------------------------------------------------------ Patch anwenden

def load_patch():
    z = zipfile.ZipFile(os.path.join(HERE, "singmod_patch.zip"))
    return json.loads(z.read("manifest.json")), z


def apply_ranges(data, ranges):
    data = bytearray(data)
    for off, hexs in ranges:
        b = bytes.fromhex(hexs)
        data[off:off + len(b)] = b
    return bytes(data)


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def apply_diff(src, patch):
    """Unterschied anwenden: b"SMD1" + Satzfolge  b"C" off len (aus src kopieren) | b"I" len bytes (einfuegen)."""
    if patch[:4] != b"SMD1":
        raise PatchError("Diff: falsches Format")
    out, i = bytearray(), 4
    while i < len(patch):
        op = patch[i:i + 1]
        if op == b"C":
            off, ln = struct.unpack_from(">II", patch, i + 1)
            out += src[off:off + ln]
            i += 9
        elif op == b"I":
            (ln,) = struct.unpack_from(">I", patch, i + 1)
            out += patch[i + 5:i + 5 + ln]
            i += 5 + ln
        else:
            raise PatchError("Diff: unbekannter Satz")
    return bytes(out)


def find_enabler(candidates, want_sha1):
    for p in candidates:
        try:
            d = iso_read_file(p)
        except OSError:
            d = None
        if d is not None and sha1(d) == want_sha1:
            return d
    return None


# ------------------------------------------------------------------ RPCS3 (entschluesselt das EBOOT)

def _cfg_file():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "SingMod-Patcher", "rpcs3.txt")


def _is_temp(path):
    p = os.path.normcase(os.path.abspath(path))
    tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    return p.startswith(tmp + os.sep) or (os.sep + "temp" + os.sep) in p


def _rpcs3_candidates(given, pkg_dir):
    out = list(given)
    try:
        out.append(open(_cfg_file(), encoding="utf-8").read().strip())
    except OSError:
        pass
    home = os.path.expanduser("~")
    bases = [os.path.dirname(os.path.abspath(sys.argv[0])), pkg_dir, home,
             os.path.join(home, "Desktop"), os.path.join(home, "Downloads"), os.path.join(home, "Documents"),
             os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")]
    bases += [d + ":\\" for d in "CDEFGH"] + [d + ":\\Tools" for d in "CDEFGH"] + [d + ":\\Games" for d in "CDEFGH"]
    for b in bases:
        if not b or not os.path.isdir(b):
            continue
        out.append(os.path.join(b, "rpcs3.exe"))
        try:
            for n in os.listdir(b):
                if "rpcs3" in n.lower() and os.path.isdir(os.path.join(b, n)):
                    out.append(os.path.join(b, n, "rpcs3.exe"))
        except OSError:
            pass
    seen, res = set(), []
    for c in out:
        if c and os.path.isfile(c) and os.path.normcase(c) not in seen:
            seen.add(os.path.normcase(c))
            res.append(c)
    return res


def rpcs3_decrypt(rpcs3, eboot, want_sha1, workdir):
    """EBOOT.BIN mit dem RPCS3 des Nutzers entschluesseln -> ELF-Bytes (oder PatchError)."""
    if _is_temp(rpcs3):
        raise PatchError(T("rpcs3_temp", f=os.path.dirname(rpcs3)))
    d = os.path.join(workdir, "eboot")
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "EBOOT.BIN")
    with open(src, "wb") as fh:
        fh.write(eboot)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # Die exe (PyInstaller) setzt ihren Entpack-Ordner _MEI... als DLL-Suchpfad; den erbt RPCS3 sonst und laedt
    # unsere vcruntime140.dll -> "Fatal Error: vcruntime140.dll incorrectly installed". Fuer den Aufruf zuruecksetzen.
    env = dict(os.environ)
    mei = getattr(sys, "_MEIPASS", None)
    k32 = None
    if mei:
        m = os.path.normcase(os.path.abspath(mei))
        env["PATH"] = os.pathsep.join(x for x in env.get("PATH", "").split(os.pathsep)
                                      if x and not os.path.normcase(os.path.abspath(x)).startswith(m))
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetDllDirectoryW(None)
        except Exception:
            k32 = None
    try:
        r = subprocess.run([rpcs3, "--no-gui", "--decrypt", src], cwd=os.path.dirname(rpcs3), timeout=120, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        code = r.returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        code = e
    finally:
        if k32 is not None:
            k32.SetDllDirectoryW(mei)
    elf_path = os.path.join(d, "EBOOT.elf")
    if not os.path.isfile(elf_path):
        raise PatchError(T("rpcs3_fail", c=code))
    elf = open(elf_path, "rb").read()
    if sha1(elf) != want_sha1:
        raise PatchError(T("rpcs3_fail", c="SHA1"))
    return elf


def run(pkg_path, extra_paths, log, ask_iso=None, ask_rpcs3=None):
    """extra_paths: mitgezogene Dateien (*.iso, rpcs3.exe, EBOOT.elf)."""
    iso_paths = [p for p in extra_paths if p.lower().endswith(".iso")]
    rpcs3_given = [p for p in extra_paths if os.path.basename(p).lower() == "rpcs3.exe"]
    elf_given = [p for p in extra_paths if p.lower().endswith(".elf")]
    man, z = load_patch()
    log(T("read", f=os.path.basename(pkg_path)))
    try:
        pkg = ps3pkg.Pkg(pkg_path)
    except ValueError as e:
        raise PatchError(str(e))
    if pkg.content_id == man["output"]["content_id"]:
        raise PatchError(T("is_singmod"))
    if pkg.content_id != man["input"]["content_id"]:
        raise PatchError(T("wrong_region", cid=pkg.content_id))

    # Enabler: mitgegebene ISOs, sonst *.iso im Ordner der pkg, sonst nachfragen
    cands = list(iso_paths) + sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(pkg_path)), "*.iso")))
    enabler = find_enabler(cands, man["enabler"]["sha1"])
    if enabler is None and ask_iso:
        p = ask_iso()
        if p:
            enabler = find_enabler([p], man["enabler"]["sha1"])
            if enabler is None:
                raise PatchError(T("bad_iso", f=os.path.basename(p)))
    if enabler is None:
        raise PatchError(T("no_iso"))

    # EBOOT: mitgegebenes EBOOT.elf (passende Pruefsumme) oder RPCS3 des Nutzers – vor der langen Arbeit klaeren
    eb = man["eboot"]
    elf_in = None
    for p in elf_given:
        d = open(p, "rb").read()
        if sha1(d) == eb["elf_in_sha1"]:
            elf_in = d
    rpcs3 = None
    if elf_in is None:
        found = _rpcs3_candidates(rpcs3_given, os.path.dirname(os.path.abspath(pkg_path)))
        found = [f for f in found if not _is_temp(f)] or found
        rpcs3 = found[0] if found else None
        if rpcs3 is None and ask_rpcs3:
            rpcs3 = ask_rpcs3() or None
        if rpcs3 is None:
            raise PatchError(T("no_rpcs3"))
        if _is_temp(rpcs3):
            raise PatchError(T("rpcs3_temp", f=os.path.dirname(rpcs3)))

    out_name = man["output"]["name"]
    out_path = os.path.join(os.path.dirname(os.path.abspath(pkg_path)), out_name)
    tmp = tempfile.mkdtemp(prefix="singmod_")
    try:
        src = os.path.join(tmp, "in")
        dst = os.path.join(tmp, "out", "SINGMOD01")
        log(T("step_unpack"))
        pkg.extract(src)
        pkg.close()
        for path, want in man["input"]["sha1"].items():
            p = os.path.join(src, *path.split("/"))
            if not os.path.isfile(p) or sha1(open(p, "rb").read()) != want:
                raise PatchError(T("bad_file", f=path))

        def inp(path):
            with open(os.path.join(src, *path.split("/")), "rb") as fh:
                return fh.read()

        def put(path, data):
            p = os.path.join(dst, *path.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)

        for d in man["dirs"]:
            os.makedirs(os.path.join(dst, *d.split("/")), exist_ok=True)
        log(T("step_files"))
        for e in man["files"]:
            k, path = e["kind"], e["path"]
            if k == "copy":
                put(path, inp(e["from"]))
            elif k == "new":
                put(path, z.read("blobs/" + e["blob"]))
            elif k == "ranges":
                put(path, apply_ranges(inp(e["from"]), e["ranges"]))
            elif k == "enabler":
                put(path, enabler)
            elif k == "eboot":
                elf = elf_in
                if elf is None:
                    log(T("step_rpcs3", f=rpcs3))
                    elf = rpcs3_decrypt(rpcs3, inp(e["from"]), eb["elf_in_sha1"], tmp)
                    try:   # Ort merken
                        os.makedirs(os.path.dirname(_cfg_file()), exist_ok=True)
                        with open(_cfg_file(), "w", encoding="utf-8") as fh2:
                            fh2.write(os.path.abspath(rpcs3))
                    except OSError:
                        pass
                log(T("step_eboot"))
                elf = apply_ranges(elf, eb["ranges"])
                if sha1(elf) != eb["elf_out_sha1"]:
                    raise PatchError("EBOOT.elf: SHA1")
                rnd = io.BytesIO(bytes.fromhex(eb["rand"]))
                put(path, ps3_self.sign(elf, man["output"]["content_id"], "EBOOT.BIN", rand=rnd.read))
            elif k == "psarc":
                log(T("step_psarc"))
                ps = man["psarc"]
                names, read, fh = psarc_read(os.path.join(src, *e["from"].split("/")))
                items = []
                for name, how in ps["entries"]:
                    if how == "in":
                        items.append((name, read(name)))
                    elif isinstance(how, dict):          # Unterschied zu einem Original-Eintrag
                        d = apply_diff(read(how["base"]), z.read("blobs/" + how["diff"]))
                        if sha1(d) != how["sha1"]:
                            raise PatchError(T("bad_file", f="main.psarc/" + how["base"]))
                        items.append((name, d))
                    else:
                        items.append((name, z.read("blobs/" + how)))
                fh.close()
                put(path, b"")
                psarc_write(os.path.join(dst, *path.split("/")), items)
            else:
                raise PatchError("unbekannte Art " + k)
        log(T("step_pack", f=out_name))
        ps3pkg.pack(dst, man["output"]["content_id"], out_path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    h = hashlib.sha1()
    with open(out_path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    ok = h.hexdigest() == man["output"]["sha1"]
    return out_path, ok, man["version"]


def main(argv):
    man, _ = load_patch()
    print(T("title", v=man["version"]))
    print("=" * 40)
    pkgs = [a for a in argv if a.lower().endswith(".pkg")]
    extra = [a for a in argv if not a.startswith("--") and not a.lower().endswith(".pkg")]
    ask_iso = ask_rpcs3 = None
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()

        def ask_iso():
            return filedialog.askopenfilename(title=T("pick_iso"), filetypes=[("ISO", "*.iso"), ("*", "*.*")])

        def ask_rpcs3():
            return filedialog.askopenfilename(title=T("pick_rpcs3"), filetypes=[("rpcs3.exe", "rpcs3.exe"), ("*", "*.*")])
        if not pkgs:
            p = filedialog.askopenfilename(title=T("pick_pkg"), filetypes=[("PS3 pkg", "*.pkg"), ("*", "*.*")])
            if p:
                pkgs = [p]
    except Exception:
        pass
    rc = 0
    try:
        if not pkgs:
            raise PatchError(T("no_pkg"))
        out, ok, ver = run(pkgs[0], extra, print, ask_iso, ask_rpcs3)
        print()
        print(T("done" if ok else "sha_warn", f=out, v=ver))
        print()
        print(T("install", v=ver))
        rc = 0 if ok else 2
    except PatchError as e:
        print()
        print(T("error", e=e))
        rc = 1
    except Exception as e:  # unerwartet: Meldung zeigen, nicht einfach schliessen
        import traceback
        traceback.print_exc()
        print(T("error", e=e))
        rc = 1
    if sys.stdin and sys.stdin.isatty() and "--no-wait" not in argv:
        print()
        try:
            input(T("enter"))
        except EOFError:
            pass
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
