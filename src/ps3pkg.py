"""PS3-Debug-pkg (wie PSL1GHT pkg.py, Revision 1061) lesen und schreiben – reines Python, ohne pkgcrypt/WSL.

Debug-pkgs sind nur mit einem SHA1-Schluesselstrom verschluesselt: Block i (16 Byte) = SHA1(Kontext mit Zaehler i)[:16],
Kontext = QA-Digest[0:8]*2 + QA-Digest[8:16]*2 + 0x18 Nullbytes + Zaehler (8 Byte, big endian).

  python tools/ps3pkg.py list    <pkg>
  python tools/ps3pkg.py extract <pkg> <zielordner>
  python tools/ps3pkg.py pack    <ordner> <content-id> <pkg>
"""
import hashlib
import os
import struct
import sys

TYPE_NPDRMSELF = 0x1
TYPE_RAW = 0x3
TYPE_DIRECTORY = 0x4
OVERWRITE = 0x80000000
CHUNK = 1 << 20  # 1 MiB je Schritt (Vielfaches von 16)


def _context(key16):
    return key16[0:8] * 2 + key16[8:16] * 2 + b"\0" * 0x18


def keystream(key16, start_block, nblocks):
    """nblocks*16 Byte Schluesselstrom ab Block start_block."""
    base = hashlib.sha1(_context(key16))  # 56 Byte vorab, nur der Zaehler aendert sich
    pack = struct.Struct(">Q").pack
    out = bytearray(nblocks * 16)
    for j in range(nblocks):
        h = base.copy()
        h.update(pack((start_block + j) & 0xFFFFFFFFFFFFFFFF))
        out[j * 16:j * 16 + 16] = h.digest()[:16]
    return bytes(out)


def xor(data, key16, offset):
    """data ab Byte offset im verschluesselten Bereich ver-/entschluesseln (offset Vielfaches von 16)."""
    assert offset % 16 == 0
    n = (len(data) + 15) // 16
    ks = keystream(key16, offset // 16, n)[:len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(ks, "big")).to_bytes(len(data), "big")


class Pkg:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        h = self.f.read(0xC0)
        (magic, typ, self.info_off, _u, self.head_size, self.count, self.size, self.data_off,
         self.data_size) = struct.unpack(">IIIIIIQQQ", h[:0x30])
        if magic != 0x7F504B47:
            raise ValueError("keine PS3-pkg")
        if typ >> 16 != 0:
            raise ValueError("Retail-pkg (verschluesselt mit Sony-Schluessel) – bitte eine Debug-pkg verwenden")
        if typ & 0xFFFF != 1:
            raise ValueError("keine PS3-pkg (Typ %x)" % typ)
        self.content_id = h[0x30:0x60].split(b"\0")[0].decode()
        self.qa = h[0x60:0x70]
        self.entries = []
        head = self.read_dec(0, 0x20 * self.count)
        for i in range(self.count):
            no, nl, fo, fs, fl, _p = struct.unpack(">IIQQII", head[0x20 * i:0x20 * i + 0x20])
            self.entries.append([no, nl, fo, fs, fl])
        for e in self.entries:
            e.append(self.read_dec(e[0], e[1]).split(b"\0")[0].decode("utf-8"))

    def read_dec(self, off, length):
        a = off & ~15
        self.f.seek(self.data_off + a)
        raw = self.f.read(off + length - a)
        return xor(raw, self.qa, a)[off - a:]

    def files(self):
        """(name, flags, size) aller Eintraege."""
        return [(e[5], e[4], e[3]) for e in self.entries]

    def read_file(self, name):
        for e in self.entries:
            if e[5] == name:
                return self.read_dec(e[2], e[3])
        raise KeyError(name)

    def iter_file(self, name):
        for e in self.entries:
            if e[5] == name:
                off, size = e[2], e[3]
                pos = 0
                while pos < size:
                    n = min(CHUNK, size - pos)
                    yield self.read_dec(off + pos, n)
                    pos += n
                return
        raise KeyError(name)

    def extract(self, dest, progress=None):
        for name, fl, size in self.files():
            p = os.path.join(dest, *name.split("/"))
            if fl & 0xFF == TYPE_DIRECTORY:
                os.makedirs(p, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as o:
                for chunk in self.iter_file(name):
                    o.write(chunk)
                    if progress:
                        progress(len(chunk))

    def close(self):
        self.f.close()


def _self_meta(data, content_id):
    """NPDRM-SELF (EBOOT.BIN): NPD-Block wie pkg.py einsetzen (drmType 3 = frei). Sonst None."""
    if data[0:9] != b"SCE\0\0\0\0\x02\x80":
        return None
    # SelfHeader (fself.py): magic,u32 ver,u16 flags,u16 type,u32 metaoff,u64 hdrlen,u64 encsize,u64 unk,
    # u64 appinfo,u64 elf,u64 phdr,u64 shdr,u64 phdroff,u64 sceversion,u64 digest,u64 digestsize
    hdr = struct.unpack(">IIHHIQQQQQQQQQQQ", data[:0x70])
    app_off, digest_off = hdr[8], hdr[14]
    app_type = struct.unpack(">I", data[app_off + 0x0C:app_off + 0x10])[0]
    found = False
    off = digest_off
    while True:
        typ, size, nxt = struct.unpack(">IIQ", data[off:off + 16])
        if typ == 3:
            found = True
            break
        off += size
        if nxt != 1:
            break
    off += 16
    if app_type != 8 or not found:
        return None
    sha = hashlib.sha1(data).digest()[:16]
    notsha = bytes((~b) & 0xFF for b in sha)
    nx = bytes((notsha[i] ^ 0xAA ^ (1 if i == 15 else 0)) & 0xFF for i in range(16))
    cid = content_id.encode()[:0x30].ljust(0x30, b"\0")
    meta = struct.pack(">IIII", 0x4E504400, 1, 3, 1) + cid + sha + notsha + nx + b"\0" * 16
    return data[:off] + meta + data[off + 0x80:]


def _collect(folder):
    """Reihenfolge wie pkg_ss.py: je Ordner erst Dateien, dann Unterordner (sortiert, auch Punkt-Dateien)."""
    out = []

    def walk(rel):
        full = os.path.join(folder, rel) if rel else folder
        names = sorted(os.listdir(full), key=str.lower)   # wie glob unter Windows (NTFS)
        for n in names:
            if not os.path.isdir(os.path.join(full, n)):
                out.append((rel + n, False))
        for n in names:
            if os.path.isdir(os.path.join(full, n)):
                out.append((rel + n, True))
                walk(rel + n + "/")
    walk("")
    return out


def pack(folder, content_id, outname, progress=None):
    """Ordner -> Debug-pkg (drmType frei, Spiel). Grosse Dateien werden in Stuecken geschrieben."""
    items = _collect(folder)
    ents = []
    for name, isdir in items:
        nb = name.encode("utf-8")
        if isdir:
            ents.append([nb, 0, OVERWRITE | TYPE_DIRECTORY, None])
            continue
        path = os.path.join(folder, *name.split("/"))
        size = os.path.getsize(path)
        fl = OVERWRITE | TYPE_RAW
        if name == "USRDIR/EBOOT.BIN":
            size = ((size - 0x30 + 63) & ~63) + 0x30
            fl = OVERWRITE | TYPE_NPDRMSELF
        ents.append([nb, size, fl, path])
    n = len(ents)
    off = 0x20 * n
    name_offs = []
    for e in ents:
        name_offs.append(off)
        off += (len(e[0]) + 15) & ~15
    file_offs = []
    for e in ents:
        file_offs.append(off)
        off += (e[1] + 15) & ~15
    data_size = off
    desc = b"".join(struct.pack(">IIQQII", name_offs[i], len(e[0]), file_offs[i], e[1], e[2], 0)
                    for i, e in enumerate(ents))
    desc += b"".join(e[0] + b"\0" * (((len(e[0]) + 15) & ~15) - len(e[0])) for e in ents)

    def file_chunks(e):
        if e[0] == b"USRDIR/EBOOT.BIN":
            d = open(e[3], "rb").read()
            m = _self_meta(d, content_id)
            d = m if m is not None else d
            yield d + b"\0" * (((e[1] + 15) & ~15) - len(d))
            return
        with open(e[3], "rb") as fp:
            while True:
                c = fp.read(CHUNK)
                if not c:
                    break
                yield c
        pad = ((e[1] + 15) & ~15) - e[1]
        if pad:
            yield b"\0" * pad

    # QA-Digest: SHA1 ueber die Rohdaten aller Dateien, dann Kopf (mit Nullen), dann Beschreibungsteil
    qa = hashlib.sha1()
    for e in ents:
        if e[3]:
            with open(e[3], "rb") as fp:
                while True:
                    c = fp.read(CHUNK)
                    if not c:
                        break
                    qa.update(c)

    def header(qa16, kl, with_cid=True):
        h = struct.pack(">IIIIIIQQQ", 0x7F504B47, 1, 0xC0, 5, 0x80, n, data_size + 0x1A0, 0x140, data_size)
        cid = content_id.encode()[:0x30].ljust(0x30, b"\0") if with_cid else b"\0" * 0x30
        return h + cid + qa16 + kl

    qa.update(header(b"\0" * 16, b"\0" * 16, with_cid=False))   # pkg.py setzt die Content-ID erst danach
    qa.update(desc)
    qa16 = qa.digest()[:16]
    ctx = _context(qa16)
    kl_ks = hashlib.sha1(ctx[:0x38] + b"\xff" * 8).digest()[:16]
    kl = bytes(kl_ks[i] if i < min(len(content_id), 16) else 0 for i in range(16))
    head = header(qa16, kl)
    head_sha = hashlib.sha1(head).digest()[3:19]
    meta = struct.pack(">IIIIIIIIIIIHHIIIHH", 1, 4, 3, 2, 4, 5, 3, 4, 0xE, 4, 8, 0, 0,
                       data_size, 5, 4, 0x1061, 0)
    meta_sha = hashlib.sha1(meta).digest()[3:19]
    pad_enc = xor(b"\0" * 0x30, meta_sha, 0)
    pad_enc2 = xor(pad_enc, head_sha, 0)
    with open(outname, "wb") as o:
        o.write(head + head_sha + pad_enc2 + meta + meta_sha + pad_enc)
        pos = 0
        buf = desc
        for e in ents:
            if e[3] is None:
                continue
            for c in file_chunks(e):
                buf += c
                if len(buf) >= CHUNK:
                    k = len(buf) & ~15
                    o.write(xor(buf[:k], qa16, pos))
                    pos += k
                    buf = buf[k:]
                    if progress:
                        progress(k)
        if buf:
            o.write(xor(buf, qa16, pos))
            pos += len(buf)
        assert pos == data_size, (pos, data_size)
        o.write(b"\0" * 0x60)


def main(argv):
    if len(argv) >= 2 and argv[0] == "list":
        p = Pkg(argv[1])
        print(p.content_id, "QA", p.qa.hex(), p.count, "Eintraege")
        for name, fl, size in p.files():
            print("%08x %11d %s" % (fl, size, name))
    elif len(argv) == 3 and argv[0] == "extract":
        Pkg(argv[1]).extract(argv[2])
    elif len(argv) == 4 and argv[0] == "pack":
        pack(argv[1], argv[2], argv[3])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
