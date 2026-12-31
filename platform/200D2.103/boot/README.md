# EOS 250D / 200D Mark II — boot setup (DIGIC 8)

This platform (`200D2.103`) targets the Canon EOS 250D / 200D Mark II
(model id `0x80000436`, firmware `1.0.3`).

DIGIC 8 changed Canon's `.FIR` update cryptography (ECDSA + AES-128-CTR,
"FIR v5"), so the classic `ML-SETUP.FIR` installer route is not available
for this camera. Instead, the camera's persistent **BOOTDISK flag** is set
with a **Canon Basic (CBasic) script** that calls the firmware's own
`EnableBootDisk()`. DIGIC 8 introduced the CBasic scripting engine, which
needs no signed/encrypted payload.

## How booting works

Magic Lantern runs from `autoexec.bin` on the SD card. DryOS only loads it
when two conditions are met:

1. The camera's **BOOTDISK flag** is enabled in NVRAM (persistent).
2. The card is **bootable**: the strings `EOS_DEVELOP` and `BOOTDISK` are
   present at the FAT32 boot-sector offsets listed below.

On DIGIC 8, `(1)` is done via CBasic instead of a `.FIR` file. The card
must also carry the `SCRIPT` magic string so the camera will run the
script on `SET`.

## Files

- `script.req` — marker that enables CBasic (content: `for DC_scriptdisk`).
- `extend.m` — the CBasic script; runs `EnableBootDisk()` on `SET`.
  (Uncomment `DisableBootDisk()` to revert.)
- `prepare_card.py` — writes the three magic strings, copies these files,
  and extracts `magiclantern.zip` (autoexec.bin + ML/) to the card.

## Procedure (single card, one camera)

1. Use a FAT32 SD card (≤ 32 GB recommended), low-level formatted **in the
   camera**.
2. Run `prepare_card.py` (macOS, as root), or do the manual steps below.
3. Insert the card and power the camera on normally (photo mode). The
   camera still boots normally here — the BOOTDISK flag is not set yet.
4. Press `SET` (in gallery/playback, or `Q/SET`). The script runs and calls
   `EnableBootDisk()`, setting the NVRAM flag. There is no visible
   confirmation (the script is a single call).
5. Power the camera off and back on. DryOS now finds the BOOTDISK flag +
   a bootable card + `autoexec.bin`, and boots Magic Lantern.

### Revert

Run `extend.m` with `DisableBootDisk()` uncommented (and `EnableBootDisk()`
commented out), then press `SET` again. Formatting the card removes the
boot magic; the camera flag stays but is inert without a bootable card.

## Card flags (FAT32, partition boot sector)

| string       | offset (hex) | offset (dec) |
|--------------|--------------|--------------|
| EOS_DEVELOP  | 0x47         | 71           |
| BOOTDISK     | 0x5C         | 92           |
| SCRIPT       | 0x1F0        | 496          |

`EOS_DEVELOP` overwrites the FAT32 volume-label field; this is expected.

## Manual steps (without `prepare_card.py`)

The three flag strings from the table above have to be written into the
partition boot sector of the FAT32 card (the raw device is the
`/dev/rdisk*s1` that backs the mounted volume). Then copy the files:

```sh
# 1. copy files to the card root
unzip -o platform/200D2.103/build/magiclantern.zip -d /Volumes/EOS_DIGITAL
cp platform/200D2.103/boot/script.req /Volumes/EOS_DIGITAL/
cp platform/200D2.103/boot/extend.m   /Volumes/EOS_DIGITAL/
# remove macOS AppleDouble sidecars (they confuse the camera's FAT reader)
find /Volumes/EOS_DIGITAL -name '._*' -delete

# 2. write the flags with the repository's own tool (needs sudo);
#    this tool is the one supported on a Linux host:
sudo python3 tools/card-flags/edit_card_flags.py /dev/sdX1 \
     --eos-develop --bootdisk --script

# 3. verify
ls -l /Volumes/EOS_DIGITAL/autoexec.bin /Volumes/EOS_DIGITAL/script.req \
      /Volumes/EOS_DIGITAL/extend.m
```

On macOS `tools/card-flags/edit_card_flags.py` fails on raw devices (its
`mmap` call is rejected), so use `prepare_card.py`, which writes the same
three flags with plain `pread`/`pwrite`. Do not run helper scripts from a
world-writable directory such as `/tmp` as root.

## Caveats

- If the card is bootable but `autoexec.bin` is missing, the camera appears
  dead (hangs) until the battery is removed. Format the card to recover.
- The camera firmware must be `1.0.3` (platform `200D2.103`).
- CBasic scripts run only from the first FAT32 partition; avoid exFAT or
  cards > 32 GB for the first boot.

## References

- Magic Lantern wiki, "firmware:bootable_cards".
- Magic Lantern forum, "Canon Basic scripting (DIGIC 8, DIGIC X models)"
  (topic 25305.0) — srsa.
- lclevy/cbasic_examples — `Universal/extend_bootdisk.m`.
