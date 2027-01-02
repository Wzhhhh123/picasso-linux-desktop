"""Repack the boot223 Android v1 / XNUP container. No external mkbootimg."""
from __future__ import annotations
import base64
import gzip
import hashlib
import io
import lzma
from pathlib import Path
import re
import struct
import tarfile
import zlib
from .artifacts import BASE, BOOT_INPUTS, CACHE, Stop, atomic, pinned, require, sha

HEADER, XOFF, MAX_XNUP, RAM_BASE = 2048, 2097328, 0x3F00000, 0xF0000000
OBJECTS = ("loader.efi", "Image", "initrd", "dtb", "kernel.ver")
FWDIR = "lib/firmware/novatek/"
TOUCH = "novatek_nt36672c_g7a_fw03.bin"
FW01 = "a428d4f87b90d6990396975c82773078fc43fde40a981507b63998513fe27912"
FW03 = "ba2101484a3632f366a1a94e029b246ed12394c9f51ab59c75042ac286816ba8"
CONFIG = "7054fc24b589d69e402d67f67b2e2af015fbab7eb1add36306ccb38834e1f287"
FW_LEN = 139264
FW_SIG = bytes.fromhex("0001000000000000773a010000810100")
PAYLOAD = BASE / "installer"
BOOT223_RELEASE = "7.3.5-00001-gfdb38e3cdc12-dirty"
R3_RELEASE = "7.3.5-picasso-r3"
R3_SHA256 = "f51ea78b70778cf8ce2f66778f262b88c86aaff2ab9297265ef794544f30cb10"

def pad(buf, step):
    return buf + bytes(-len(buf) % step)

def le(n):
    return struct.pack("<I", n)

def u32(b, p):
    return struct.unpack_from("<I", b, p)[0]

def key_line(value):
    parts = value.strip().split()
    require(len(parts) >= 2 and parts[0] == "ssh-ed25519" and
            re.fullmatch(r"[A-Za-z0-9+/]{68}", parts[1]) and "\n" not in value.strip(),
            "Expected a single Ed25519 public key")
    raw = base64.b64decode(parts[1], validate=True)
    require(len(raw) == 51 and raw.startswith(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"),
            "Invalid Ed25519 SSH public key")
    return " ".join(parts[:2])

def find_touch(data):
    """Accept one known firmware by content, never by offset or phone ID."""
    pos = data.find(FW_SIG)
    while pos != -1:
        fw = data[pos:pos+FW_LEN]
        if len(fw) == FW_LEN and sha(fw) == FW01:
            return fw
        pos = data.find(FW_SIG, pos+1)
    raise Stop("No verified FW01 in that file. Supply a matching original boot.img or raw FW01. "
               "No Android image or touch firmware is bundled.")

def parse_cpio(data):
    files, p = {}, 0
    while True:
        require(data[p:p+6] == b"070701", "Invalid newc archive")
        fields = [int(data[p+i:p+i+8], 16) for i in range(6, 110, 8)]
        size, n = fields[6], fields[11]
        require(0 < n < 1024 and data[p+109+n] == 0, "Bad cpio filename")
        name = data[p+110:p+109+n].decode()
        p = (p+110+n+3) & ~3
        require(p+size <= len(data), "Incomplete cpio entry")
        if name == "TRAILER!!!":
            return files
        require(name not in files, "Duplicate cpio entry")
        files[name] = data[p:p+size]
        p = (p+size+3) & ~3

def unpack(img):
    require(img[:8] == b"ANDROID!" and u32(img,36) == HEADER and u32(img,40) == 1
            and u32(img,16) == 5 and u32(img,24) == 0, "Unexpected Android boot header")
    kernel = img[HEADER:HEADER+u32(img,8)]
    decomp = zlib.decompressobj(31)
    inner = decomp.decompress(kernel)
    outer = decomp.unused_data
    require(decomp.eof and outer[:4] == b"\xd0\x0d\xfe\xed", "Missing outer DTB")
    payload = inner[XOFF:]
    require(payload[:4] == b"XNUP", "Unexpected XNUP offset")
    p = 8
    offsets, parts = {}, {}
    for name in OBJECTS:
        require(payload[p:p+16].split(b"\0", 1)[0] == name.encode(), "Unexpected XNUP object")
        length = u32(payload, p+16)
        offsets[name] = p+24
        parts[name] = payload[p+24:p+24+length]
        require(length == len(parts[name]) > 0, "Truncated XNUP object")
        p += 24 + (length+15)//16*16
    require(p+24 == u32(payload,4)+8 <= MAX_XNUP and payload[p:p+24] == bytes(24),
            "Invalid XNUP terminator or size")
    return inner[:XOFF], parts, offsets, outer

def chosen(dtb):
    """Return byte offsets of the 64-bit /chosen initrd properties."""
    magic, total, p, strings = struct.unpack_from(">4I", dtb)
    require(magic == 0xD00DFEED and total <= len(dtb), "Invalid inner DTB")
    stack, props = [], {}
    while p < total:
        t, = struct.unpack_from(">I", dtb, p)
        p += 4
        if t == 1:
            end = dtb.index(0, p)
            stack.append(dtb[p:end].decode())
            p = (end+4)&~3
        elif t == 2:
            stack.pop()
        elif t == 3:
            size, offs = struct.unpack_from(">II", dtb, p)
            p += 8
            if stack == ["", "chosen"]:
                name = dtb[strings+offs:dtb.index(0, strings+offs)].decode()
                require(name not in props and p+size <= total, "Invalid /chosen")
                props[name] = (p,size)
            p += (size+3)&~3
        elif t == 9:
            break
        else:
            require(t == 4, "Bad FDT token")
    p, n = props["bootargs"]
    require(b"rdinit=/init" in dtb[p:p+n], "Unknown early init program")
    start, end = (props["linux,initrd-"+v] for v in ("start","end"))
    require(start[1] == end[1] == 8, "Expected 64-bit initrd properties")
    return start[0], end[0]

def check_dtb(parts, offsets):
    dtb = parts["dtb"]
    first, last = chosen(dtb)
    address = RAM_BASE + offsets["initrd"]
    for p,v in ((first,address), (last,address+len(parts["initrd"]))):
        require(struct.unpack_from(">Q", dtb, p)[0] == v, "Incorrect initrd address")
    return last, address

def upstream_files(cache=CACHE):
    _, parts, offsets, _ = unpack(pinned("boot223.img",cache).read_bytes())
    check_dtb(parts, offsets)
    files = parse_cpio(lzma.decompress(parts["initrd"]))
    require(sha(files[FWDIR+TOUCH]) == FW03, "Unexpected upstream touch firmware")
    return files

def script(name):
    return (PAYLOAD / name).read_text(encoding="utf8").replace("\r\n","\n").encode()

def storage_check(system, release, binding):
    """One exact release per ramdisk, including in the failure shell."""
    data = script("storage.sh")
    line = b'test "$(uname -r)" = ' + BOOT223_RELEASE.encode() + b"\n"
    require(data.count(line) == 1, "Unexpected installer release check")
    if release == BOOT223_RELEASE:
        return data
    require(release == R3_RELEASE and system == "ubuntu" and binding,
            "The alternative kernel requires a paired Ubuntu volume")
    return data.replace(line, line.replace(BOOT223_RELEASE.encode(), R3_RELEASE.encode()))

def ramdisk(pub, install_id, fw=None, binding=None, cache=CACHE, *, system="alpine", release=BOOT223_RELEASE):
    require(system in ("alpine", "ubuntu") and (binding or system == "alpine"),
            "Choose Alpine, or Ubuntu with a verified UFS binding")
    require(re.fullmatch("[0-9a-f]{32}", install_id), "Bad install ID")
    table = {}
    def put(name, data=b"", mode=0o100644, major=0, minor=0):
        require(name not in table, f"Duplicate file {name}")
        table[name] = (data, mode, major, minor)
    for d in "dev proc sys bin sbin usr usr/bin usr/sbin usr/lib lib etc etc/dropbear run var var/log mnt".split():
        put(d, mode=0o40755)
    for d in ("root", "root/.ssh"):
        put(d, mode=0o40700)
    put("tmp", mode=0o41777)
    put("dev/console", mode=0o20600, major=5, minor=1)
    put("dev/null", mode=0o20666, major=1, minor=3)
    put("var/run", b"/run", 0o120777)
    put("etc/mtab", b"/proc/mounts", 0o120777)
    for package in BOOT_INPUTS[1:]:
        raw = gzip.decompress(pinned(package,cache).read_bytes())
        # apk v2 uses separate gzip streams for its signature, control and data.
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:", ignore_zeros=True) as arc:
            for m in arc:
                n = m.name.removeprefix("./")
                if m.issym() and (m.linkname in ("busybox","/bin/busybox") or
                                  re.match(r"^(usr/)?lib/lib(z|c\.musl|skarnet|utmps)", n)):
                    put(n,m.linkname.encode(),0o120777)
                elif m.isfile() and re.fullmatch(r"bin/busybox|lib/ld-musl-aarch64\.so\.1|usr/(sbin/dropbear|bin/dropbearkey|lib/lib(z|utmps|skarnet)\.so\.[0-9.]+)", n):
                    b = arc.extractfile(m).read()
                    require(b[:4] == b"\x7fELF" and b[18:20] == b"\xb7\0", "Expected arm64 ELF")
                    put(n,b,0o100755)
                elif m.isfile() and n in ("etc/alpine-release","etc/os-release"):
                    put(n,arc.extractfile(m).read())
    for n in ("bin/busybox bin/sh sbin/init sbin/ip sbin/blockdev sbin/switch_root sbin/blkid "
              "lib/ld-musl-aarch64.so.1 lib/libc.musl-aarch64.so.1 usr/lib/libz.so.1 "
              "usr/lib/libutmps.so.0.1 usr/lib/libskarnet.so.2.16 usr/sbin/dropbear usr/bin/dropbearkey").split():
        require(n in table, f"Missing {n}")
    put("etc/passwd",b"root:x:0:0:root:/root:/bin/sh\n")
    put("etc/shadow",b"root:x:19000:0:99999:7:::\n",0o100600)
    put("etc/group",b"root:x:0:\ntty:x:5:\n")
    put("etc/hosts",b"127.0.0.1 localhost picasso\n")
    put("etc/shells",b"/bin/sh\n/bin/ash\n")
    put("etc/inittab",b"::respawn:/sshd.sh\n::respawn:/serial.sh\n")
    put("etc/profile",b"export PATH=/bin:/sbin:/usr/bin:/usr/sbin\n")
    put("etc/motd",b"Picasso Linux installer | temporary RAM shell | no automatic disk writes\n")
    put("root/.ssh/authorized_keys",(key_line(pub)+"\n").encode(),0o100600)
    put("etc/picasso-install",(install_id+"\n").encode(),0o100600)
    put("init",script("init"),0o100755)
    put("usb.sh",script("usb.sh"),0o100755)
    put("sshd.sh",script("ram-sshd.sh"),0o100755)
    put("serial.sh",script("ram-serial.sh"),0o100755)
    put("storage.sh",storage_check(system, release, binding),0o100755)
    if binding:
        require(fw and sha(fw) in (FW01,FW03), "Verify touch firmware before building UFS image")
        require(re.fullmatch(r"[a-f0-9-]{36} [a-f0-9-]{36}",binding), "Bad UFS binding")
        put("etc/ufs-binding",(binding+"\n").encode(),0o100600)
        mount = (BASE / "ubuntu" / "mount-system.sh").read_bytes().replace(b"\r\n", b"\n") \
            if system == "ubuntu" else script("mount-system.sh")
        put("mount-system",mount,0o100755)
    if fw:
        require(len(fw) == FW_LEN and sha(fw) in (FW01, FW03), "Unknown firmware")
        put("lib/firmware",mode=0o40755)
        put("lib/firmware/novatek",mode=0o40755)
        put(FWDIR+(TOUCH.replace("fw03","fw01") if sha(fw)==FW01 else TOUCH),fw)
    put("TRAILER!!!",mode=0)
    chunks = []
    for i,(name,(content,mode,major,minor)) in enumerate(table.items(),1):
        fields = [i, mode, 0, 0, 1, 0, len(content), 0, 0, major, minor, len(name)+1, 0]
        header = "070701"+"".join(f"{v:08x}" for v in fields)+name+"\0"
        chunks.extend((pad(header.encode(),4),pad(content,4)))
    return pad(b"".join(chunks),512)

def initrd_offset(obj):
    # Eight bytes for XNUP+length. Each object starts with its own
    # 24-byte header. Padding applies to payload lengths, not offsets.
    require(tuple(obj) == OBJECTS, "Wrong XNUP object order")
    pos = 8
    for name, data in obj.items():
        pos += 24
        if name == "initrd":
            return pos
        pos += (len(data)+15) & ~15
    raise Stop("Missing initrd")

def check_r3(image):
    require(isinstance(image, bytes) and 20*1024**2 < len(image) < MAX_XNUP
            and sha(image) == R3_SHA256, "Expected the verified picasso r3 Image")
    require(image[:2] == b"MZ" and image[56:60] == b"ARM\x64"
            and image[64:68] == b"PE\0\0"
            and (b"Linux version " + R3_RELEASE.encode() + b" ") in image,
            "Expected ARM64 EFI-stub Linux for picasso r3")

def build(dest: Path, pub, install_id, fw=None, binding=None, cache=CACHE, *, system="alpine", r3_image=None):
    release = BOOT223_RELEASE
    if r3_image is not None:
        require(system == "ubuntu" and binding and fw, "Expected paired Ubuntu with panel firmware")
        check_r3(r3_image)
        release = R3_RELEASE
    original = pinned("boot223.img",cache).read_bytes()
    prefix, obj, offsets, outer = unpack(original)
    check_dtb(obj, offsets)
    require(initrd_offset(obj) == offsets["initrd"], "Invalid original initrd offset")
    cpio = ramdisk(pub, install_id, fw, binding, cache, system=system, release=release)
    ram = gzip.compress(cpio,compresslevel=9,mtime=0)
    if r3_image is not None:
        obj["Image"] = r3_image
    address = RAM_BASE + initrd_offset(obj)
    dtb = bytearray(obj["dtb"])
    first, last = chosen(dtb)
    struct.pack_into(">Q",dtb,first,address)
    struct.pack_into(">Q",dtb,last,address+len(ram))
    if fw and sha(fw) == FW01:
        ref = ("novatek/"+TOUCH).encode()
        require(dtb.count(ref) == 1, "Ambiguous Novatek DT property")
        dtb = dtb.replace(ref,ref.replace(b"fw03",b"fw01"))
    obj["dtb"], obj["initrd"] = bytes(dtb), ram
    body = b"".join(struct.pack("<16sI4x",key.encode(),len(value))+pad(value,16)
                    for key,value in obj.items()) + bytes(24)
    x = b"XNUP"+le(len(body))+body
    require(len(x) <= MAX_XNUP, "XNUP would overlap the panic buffer")
    kernel = gzip.compress(pad(prefix+x,16),compresslevel=6,mtime=0)+outer
    header = bytearray(original[:HEADER])
    struct.pack_into("<I",header,8,len(kernel))
    # The Android v1 image ID is a format field. Use SHA-256 for file verification.
    stub = bytes(5)
    header[576:596] = hashlib.sha1(kernel+le(len(kernel))+stub+le(5)+le(0)+le(0)).digest()
    image = bytes(header)+pad(kernel,HEADER)+pad(stub,HEADER)
    newprefix, newobj, newoffsets, newouter = unpack(image)
    require((newprefix, newobj, newouter)==(prefix,obj,outer)
            and newoffsets["initrd"] == address-RAM_BASE and gzip.decompress(newobj["initrd"])==cpio,
            "Boot image round-trip verification failed")
    check_dtb(newobj, newoffsets)
    require(len(image)<134217728 and len(image)%HEADER==0, "Bad Android image size")
    atomic(dest,image)
    atomic(dest.with_suffix(".img.sha256"),f"{sha(image)}  {dest.name}\n".encode())
    return sha(image)
