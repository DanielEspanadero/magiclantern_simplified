#!/usr/bin/env python3
"""
Prepare an EOS 250D / 200D Mark II (200D2.103, DIGIC 8) SD card to boot
Magic Lantern. macOS only.

Steps:
  1. copy script.req + extend.m to the card root (CBasic bootflag script);
  2. extract magiclantern.zip (autoexec.bin + ML/) to the card root;
  3. write EOS_DEVELOP (0x47), BOOTDISK (0x5C), SCRIPT (0x1F0) to the
     FAT32 partition boot sector;
  4. verify flags and files.

Run as root (the raw boot-sector write needs sudo):
  sudo python3 prepare_card.py [volume] [zip]
  e.g.
  sudo python3 prepare_card.py /Volumes/EOS_DIGITAL \
      platform/200D2.103/build/magiclantern.zip

Then: insert the card, power on (photo mode), press SET (gallery),
power cycle -> Magic Lantern boots.
"""
import os
import sys
import shutil
import zipfile
import tempfile
import subprocess

FLAGS = {
    0x47: b"EOS_DEVELOP",   # volume-label field (FAT32)
    0x5C: b"BOOTDISK",
    0x1F0: b"SCRIPT",
}


def mount_device_for(volume):
    """Return the /dev/disk* device mounted exactly at `volume`, else None.
    Parses `mount` output in Python (no shell): lines look like
    '<device> on <mount point> (<options>)', and the mount point may contain
    spaces."""
    r = subprocess.run(["mount"], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if " on " not in line or not line.endswith(")"):
            continue
        dev, rest = line.split(" on ", 1)
        mountpoint = rest.rsplit(" (", 1)[0]
        if mountpoint == volume:
            return dev
    return None


def remove_appledouble(volume):
    """Delete macOS AppleDouble sidecars (._*) under `volume` without a shell."""
    for root, _dirs, files in os.walk(volume):
        for name in files:
            if name.startswith("._"):
                try:
                    os.remove(os.path.join(root, name))
                except OSError as e:
                    fail("could not remove %s: %s" % (name, e))


def fail(msg):
    print("ERROR: %s" % msg, file=sys.stderr)
    sys.exit(1)


def main():
    volume = sys.argv[1] if len(sys.argv) > 1 else "/Volumes/EOS_DIGITAL"
    zip_path = sys.argv[2] if len(sys.argv) > 2 else "platform/200D2.103/build/magiclantern.zip"
    here = os.path.dirname(os.path.abspath(__file__))

    if not os.path.isdir(volume):
        fail("volume %s not mounted (is the SD card inserted?)" % volume)
    if not os.path.isfile(zip_path):
        fail("zip %s not found" % zip_path)

    # --- locate the raw device from the mount point ---
    dev = mount_device_for(volume)
    if not dev or not dev.startswith("/dev/disk"):
        fail("could not determine device for %s (device: %r)" % (volume, dev))
    raw = dev.replace("/dev/disk", "/dev/rdisk")
    print("volume: %s" % volume)
    print("device: %s   raw: %s" % (dev, raw))

    # --- open the card first and validate FAT32 BEFORE changing anything ---
    fd = os.open(raw, os.O_RDWR)
    try:
        sector = bytearray(os.pread(fd, 512, 0))
        sig = bytes(sector[82:90])
        if sig != b"FAT32   ":
            fail("not FAT32 (sig=%r); use a camera-formatted FAT32 card" % sig)

        # --- 1. copy CBasic files ---
        for name in ("script.req", "extend.m"):
            src = os.path.join(here, name)
            dst = os.path.join(volume, name)
            if not os.path.isfile(src):
                fail("missing %s" % src)
            data = open(src, "rb").read()
            try:
                fd_dst = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
            except OSError as e:
                fail("cannot write %s: %s" % (dst, e))
            try:
                os.write(fd_dst, data)
            finally:
                os.close(fd_dst)
            print("copied %s -> %s" % (name, dst))

        # --- 2. stage magiclantern.zip, then swap the payload in ---
        aeb = os.path.join(volume, "autoexec.bin")
        ml = os.path.join(volume, "ML")
        if os.path.islink(aeb) or os.path.islink(ml):
            fail("symlink in card root; refusing to replace the payload")
        # use fresh unique dirs, never predictable names in the volume
        stage = tempfile.mkdtemp(prefix=".ml_stage-", dir=volume)
        backup = tempfile.mkdtemp(prefix=".ml_old-", dir=volume)
        try:
            with zipfile.ZipFile(zip_path) as z:
                need = sum(i.file_size for i in z.infolist())
                free = shutil.disk_usage(volume).free
                if need > free:
                    fail("not enough space: need %d, %d free" % (need, free))
                z.extractall(stage)
            if not (os.path.isfile(os.path.join(stage, "autoexec.bin"))
                    and os.path.isdir(os.path.join(stage, "ML"))):
                fail("incomplete zip; card left untouched")
            if os.path.isfile(aeb):
                os.replace(aeb, os.path.join(backup, "autoexec.bin"))
            if os.path.isdir(ml):
                os.replace(ml, os.path.join(backup, "ML"))
            os.replace(os.path.join(stage, "autoexec.bin"), aeb)
            os.replace(os.path.join(stage, "ML"), ml)
            shutil.rmtree(backup, ignore_errors=True)
        except BaseException:
            # put the previous payload back if the swap failed half way
            if os.path.isfile(os.path.join(backup, "autoexec.bin")):
                os.replace(os.path.join(backup, "autoexec.bin"), aeb)
            if os.path.isdir(os.path.join(backup, "ML")):
                shutil.rmtree(ml, ignore_errors=True)
                os.replace(os.path.join(backup, "ML"), ml)
            shutil.rmtree(backup, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        print("extracted %s -> %s" % (zip_path, volume))

        # remove macOS AppleDouble sidecars
        remove_appledouble(volume)

        # --- 3. verify the payload is complete BEFORE marking the card bootable ---
        aeb = os.path.join(volume, "autoexec.bin")
        if not os.path.isfile(aeb):
            fail("autoexec.bin missing after extract; boot flags NOT written")
        if not os.path.isdir(os.path.join(volume, "ML")):
            fail("ML/ missing after extract; boot flags NOT written")
        for name in ("script.req", "extend.m"):
            if not os.path.isfile(os.path.join(volume, name)):
                fail("%s missing; boot flags NOT written" % name)
        print("autoexec.bin: %d bytes" % os.path.getsize(aeb))
        print("ML/: present")

        # --- 4. only now write the boot-sector flags ---
        # flush the payload writes first, otherwise the card can be pulled
        # with the flags on media and the payload still in the cache
        os.sync()
        for off, val in FLAGS.items():
            sector[off:off + len(val)] = val
        os.pwrite(fd, bytes(sector), 0)
        os.fsync(fd)
    finally:
        os.close(fd)

    # --- 5. read the flags back and verify them ---
    fd = os.open(raw, os.O_RDONLY)
    try:
        v = os.pread(fd, 512, 0)
    finally:
        os.close(fd)
    for off, val in FLAGS.items():
        got = bytes(v[off:off + len(val)])
        if got != val:
            fail("flag @0x%x mismatch: got %r" % (off, got))
        print("flag @0x%x: %r OK" % (off, got))

    print("DONE. Insert card -> power on (photo mode) -> press SET (gallery) -> power cycle.")


if __name__ == "__main__":
    main()
