"""PS3-SELF (EBOOT.BIN) <-> ELF, reines Python + `cryptography` (AES).

entschluesseln: braucht den entschluesselten 0x40-Byte-Metadaten-Kopf (Schluessel + IV) genau dieses EBOOTs; den
                hat der Patcher fest eingebaut (je bekannter EBOOT-SHA1), allgemeine Sony-Schluessel sind NICHT dabei.
signieren:      Nachbau von make_self_npdrm (PSL1GHT, geohot) in der SingMod-Fassung (tools/ps3_sign.sh): Steuer-Flags 0,
                SHA1 des ELF im Digest-Block, Systemversion 0x84d0. Schluessel = oeffentliches PSL1GHT-Paar (keys.h).

  python tools/ps3_self.py decrypt <EBOOT.BIN> <metainfo-hex> <EBOOT.elf>
  python tools/ps3_self.py sign    <EBOOT.elf> <EBOOT.BIN> <content-id>
"""
import hashlib
import hmac as _hmac
import os
import struct
import sys
import zlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def aes_ctr(key, iv, data):
    c = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
    return c.update(data) + c.finalize()


def aes_ecb_enc(key, data):
    c = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return c.update(data) + c.finalize()


def u16(b, o): return struct.unpack_from(">H", b, o)[0]
def u32(b, o): return struct.unpack_from(">I", b, o)[0]
def u64(b, o): return struct.unpack_from(">Q", b, o)[0]


# ---------------------------------------------------------------- entschluesseln

def decrypt(self_data, metainfo):
    """SELF + entschluesselter Metadaten-Kopf (0x40: key, 0*16, iv, 0*16) -> ELF-Bytes."""
    esize = u32(self_data, 0x0C)
    shsize = u64(self_data, 0x10)
    exsize = u64(self_data, 0x18)
    ehoff, phoff, shoff = u64(self_data, 0x30), u64(self_data, 0x38), u64(self_data, 0x40)
    md = 0x20 + esize
    key, iv = metainfo[0:16], metainfo[32:48]
    meta = aes_ctr(key, iv, self_data[md + 0x40:shsize])
    _sigoff, _ver, nseg, crypt_len, _u = struct.unpack_from(">QIIII", meta, 0)
    segs = []
    for i in range(nseg):
        segs.append(struct.unpack_from(">QQIIIIIIII", meta, 0x20 + 0x30 * i))
    keys = meta[0x20 + 0x30 * nseg:0x20 + 0x30 * nseg + crypt_len * 0x10]
    ehdr = self_data[ehoff:ehoff + 0x40]
    e_phoff, e_shoff = u64(ehdr, 0x20), u64(ehdr, 0x28)
    e_phnum, e_shnum, e_shentsize = u16(ehdr, 0x38), u16(ehdr, 0x3C), u16(ehdr, 0x3A)
    phdrs = self_data[phoff:phoff + 0x38 * e_phnum]
    size = e_shoff + e_shnum * e_shentsize
    for i in range(e_phnum):
        size = max(size, u64(phdrs, 0x38 * i + 0x08) + u64(phdrs, 0x38 * i + 0x20))
    elf = bytearray(size)   # Feld 0x18 (exsize) ist NICHT die ELF-Groesse
    elf[0:0x40] = ehdr
    elf[e_phoff:e_phoff + len(phdrs)] = phdrs
    for (off, size, typ, num, hashed, sha_i, enc, erk_i, riv_i, comp) in segs:
        if typ != 2:
            continue
        d = self_data[off:off + size]
        if enc == 3:
            d = aes_ctr(keys[erk_i * 16:erk_i * 16 + 16], keys[riv_i * 16:riv_i * 16 + 16], d)
        if comp == 2:
            d = zlib.decompress(d)
        p_off = u64(phdrs, 0x38 * num + 0x08)
        elf[p_off:p_off + len(d)] = d
    if e_shnum:
        sh = self_data[shoff:shoff + e_shnum * e_shentsize]
        elf[e_shoff:e_shoff + len(sh)] = sh
    return bytes(elf)


# ---------------------------------------------------------------- signieren (make_self_npdrm_ss)

NPDRM_KEYPAIR_E = bytes.fromhex(
    "A1C013ABCE98A7E3DC69923B07C0285F7554C512B0B0A96F245240F2FD433AF2"
    "3F4EFEC6C183EA378D1BECB09D88DB328F2C8637B7AC72059B1556B0D95B5BE0")
NPDRM_KEYPAIR_D = bytes.fromhex(
    "87C74FFE66930BAAA16F864091C566FB00000000000000000000000000000000"
    "0828B58FACF9DEC8D70DFEF0F37663AE00000000000000000000000000000000")
NPDRM_R = bytes.fromhex("A38BCB3E4E7309904AEFDFC5047D0FDF06E35C0D")
NPDRM_N = int("B0E7CAFFC8DEEE8A55A3050D809ADFE38FA01DAB", 16)
NPDRM_K = int("974E906279705E58D9DAB4BFDA8BDA93135117E2", 16)
NPDRM_DA = int("040AB47509BED04BD96521AD1B365B86BF620A98", 16)
OMAC1 = bytes.fromhex("72F990788F9CFF745725F08E4C128387")
OMAC2 = bytes.fromhex("6BA52976EFDA16EF3C339FB2971E256B")
OMAC3 = bytes.fromhex("9B515FEACF75064981AA604D91A54E97")

NUBPADDING = bytes.fromhex("00000001000000300000000000000000" + "00" * 16 + "000000000000003B0000000100002000")
SDKVERSION = bytes.fromhex("00000001000000000000001000000000")


def cflags_static():
    # Self_Cflags (0x70) wie in make_self_ss.c (NPDRM): Systemversion 0x84D0, SHA1 des ELF bei +0x54
    return (bytes.fromhex("00000001000000300000000000000001") + b"\0" * 16 + b"\0" * 16 +
            bytes.fromhex("00000002000000400000000000000001") +
            bytes.fromhex("627CB1808AB938E32C8C091708726A57") +
            bytes.fromhex("9E2586E4000000000000000000000000") +
            bytes.fromhex("000000000000000000000000000084D0"))


def _omac(key, msg):
    """AES-CMAC (OMAC1) – wie aes_omac.h."""
    def dbl(b):
        n = int.from_bytes(b, "big") << 1
        if b[0] & 0x80:
            n ^= 0x87
        return (n & ((1 << 128) - 1)).to_bytes(16, "big")
    L = aes_ecb_enc(key, b"\0" * 16)
    K1 = dbl(L)
    K2 = dbl(K1)
    n = max(1, (len(msg) + 15) // 16)
    last = msg[(n - 1) * 16:]
    if len(last) == 16:
        last = bytes(a ^ b for a, b in zip(last, K1))
    else:
        last = last + b"\x80" + b"\0" * (15 - len(last))
        last = bytes(a ^ b for a, b in zip(last, K2))
    c = Cipher(algorithms.AES(key), modes.CBC(b"\0" * 16)).encryptor()
    out = c.update(msg[:(n - 1) * 16] + last) + c.finalize()
    return out[-16:]


def _sha1_ghetto(hmac_key, data):
    """SHA1_ghetto_* aus sha1_hmac.h = HMAC-SHA1 mit 0x40-Byte-Schluessel."""
    return _hmac.new(hmac_key, data, hashlib.sha1).digest()


def sign(elf, content_id, out_name="EBOOT.BIN", rand=os.urandom):
    """ELF -> NPDRM-SELF (Gratis-Lizenz) wie make_self_npdrm_ss."""
    e_phoff, e_shoff = u64(elf, 0x20), u64(elf, 0x28)
    e_phnum, e_shnum = u16(elf, 0x38), u16(elf, 0x3C)
    segs = []
    for i in range(e_phnum):
        p_off = u64(elf, e_phoff + 0x38 * i + 0x08)
        p_filesz = u64(elf, e_phoff + 0x38 * i + 0x20)
        hm = rand(0x40)
        erk, riv = rand(16), rand(16)
        comp = p_filesz != 0
        raw = elf[p_off:p_off + p_filesz]
        data = zlib.compress(raw, 9) if comp else raw
        sha = _sha1_ghetto(hm, data) + b"\0" * 12
        data = aes_ctr(erk, riv, data)
        segs.append(dict(num=i, hmac=hm, erk=erk, riv=riv, comp=comp, data=data, sha=sha,
                         pad=(0x10 - (len(data) & 0xF)) & 0xF))
    # Krypto-Daten: je Segment sha1(0x20) hmac(0x40) erk riv
    crypt = b""
    for s in segs:
        s["sha_i"] = len(crypt) // 16
        crypt += s["sha"] + s["hmac"]
        s["erk_i"] = len(crypt) // 16
        crypt += s["erk"]
        s["riv_i"] = len(crypt) // 16
        crypt += s["riv"]
    # NPDRM-Block
    cid = content_id.encode()[:0x30].ljust(0x30, b"\0")
    fname = out_name.replace("\\", "/").split("/")[-1].encode()
    hash1 = _omac(OMAC3, cid + fname)
    okey = bytes(a ^ b for a, b in zip(OMAC1, OMAC2))
    npd_core = struct.pack(">IIII", 0x4E504400, 1, 3, 1) + cid + b"\0" * 16 + hash1
    hash2 = _omac(okey, npd_core)
    npdrm = struct.pack(">IIII", 3, 0x90, 0, 0) + npd_core + hash2 + b"\0" * 16
    cfl = bytearray(cflags_static())
    cfl[0x54:0x68] = hashlib.sha1(elf).digest()

    # Aufbau mit Platzhaltern, dann Offsets eintragen
    pos = 0
    layout = {}
    parts = []

    def add(name, b):
        nonlocal pos
        layout[name] = pos
        parts.append([name, bytearray(b)])
        pos += len(b)

    add("shdr", b"\0" * 0x20)
    add("ehdr", b"\0" * 0x50)
    add("ihdr", struct.pack(">QIIQQ", 0x1010000001000003, 0x01000002, 8, 0x0001000000000000, 0))
    elfhead = elf[:e_phoff + e_phnum * 0x38]
    add("elf", elfhead)
    add("pad0", b"\0" * ((0x10 - (pos & 0xF)) & 0xF))
    add("pm", b"\0" * (0x20 * len(segs)))
    add("sdk", SDKVERSION)
    add("cf", bytes(cfl))
    add("npd", npdrm)
    esize = pos - 0x20
    add("md", NPDRM_KEYPAIR_D)
    add("seghdr", b"\0" * 0x20)
    add("segs", b"\0" * (0x30 * len(segs)))
    add("crypt", crypt)
    add("nub", NUBPADDING)
    sig_off = pos
    add("sig", b"\0" + NPDRM_R + b"\0" * (1 + 0x14 + 6))
    if pos % 0x80:
        add("pad1", b"\0" * (0x80 - pos % 0x80))
    shsize = pos
    for s in segs:
        s["off"] = pos
        add("d%d" % s["num"], s["data"] + b"\0" * s["pad"])
    shoff_self = pos
    add("sht", elf[e_shoff:e_shoff + e_shnum * 0x40])

    P = {n: b for n, b in parts}
    struct.pack_into(">IIHHIQQ", P["shdr"], 0, 0x53434500, 2, 1, 1, esize, shsize, len(elf))
    struct.pack_into(">QQQQQQQQQQ", P["ehdr"], 0, 3, layout["ihdr"], layout["elf"], layout["elf"] + e_phoff,
                     shoff_self, layout["pm"], layout["sdk"], layout["cf"], 0x70 + 0x90, 0)
    for k, s in enumerate(segs):
        dl = len(s["data"])
        struct.pack_into(">QQIIII", P["pm"], 0x20 * k, s["off"], dl, 1 + s["comp"], 0, 0, 1)
        struct.pack_into(">QQIIIIIIII", P["segs"], 0x30 * k, s["off"], dl, 2, s["num"], 2, s["sha_i"], 3,
                         s["erk_i"], s["riv_i"], 1 + s["comp"])
    struct.pack_into(">QIIII", P["seghdr"], 0, sig_off, 1, len(segs), len(crypt) // 16, 0x30)
    out = bytearray(b"".join(b for _, b in parts))
    # "Signatur" wie make_self (fester r, k): CFW prueft sie nicht
    z = int.from_bytes(hashlib.sha1(out[:sig_off]).digest(), "big")
    r = int.from_bytes(NPDRM_R, "big")
    s_ = ((r * NPDRM_DA + z) % NPDRM_N) * pow(NPDRM_K, -1, NPDRM_N) % NPDRM_N
    out[sig_off + 0x16:sig_off + 0x16 + 0x14] = s_.to_bytes(0x14, "big")
    md = esize + 0x20
    out[md + 0x40:shsize] = aes_ctr(out[md:md + 16], bytes(out[md + 0x20:md + 0x30]), bytes(out[md + 0x40:shsize]))
    out[md:md + 0x40] = NPDRM_KEYPAIR_E
    return bytes(out)


def main(argv):
    if len(argv) == 4 and argv[0] == "decrypt":
        elf = decrypt(open(argv[1], "rb").read(), bytes.fromhex(argv[2]))
        open(argv[3], "wb").write(elf)
        print(argv[3], len(elf), hashlib.sha1(elf).hexdigest())
    elif len(argv) == 4 and argv[0] == "sign":
        out = sign(open(argv[1], "rb").read(), argv[3], argv[2])
        open(argv[2], "wb").write(out)
        print(argv[2], len(out), hashlib.sha1(out).hexdigest())
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
