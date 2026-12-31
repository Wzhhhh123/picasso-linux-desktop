# Linux desktop on the Redmi K30 5G (picasso)

[中文首页](../README.md) · [Download](https://github.com/Wzhhhh123/picasso-linux-desktop/releases) · [Validation notes](validation.md) · [Recovery](recovery.md)

**Experimental. Full system freezes have occurred.** Only the standard Redmi K30 5G, Snapdragon 765G / SM7250, 8 GB RAM and 128 GB storage with the original partition layout is in scope. Other storage sizes and related K30 versions are unsupported. Use a spare phone with an unlocked bootloader and a working traditional fastboot interface. Keep complete off-device backups and know how to restore stock firmware. Never relock the bootloader on this build.

The reference device boots Alpine Linux 3.25.1 aarch64 directly from internal storage with GNOME 51.2 on Wayland. It has run Codex Desktop, Codex CLI and CC Switch for ARM64 as a regular user. The optional graphical applications use a separate Ubuntu 24.04 ARM64 userspace. See the [screenshots](../README.md) taken on the phone in private, offline sessions with virtual displays.

## Limits

- **Installing formats all of userdata**, including photos and apps. A second step overwrites boot. No dual boot. The boot backup alone cannot recover your data.
- The reference device runs an earlier per-device build. The public provisioning workflow has been exercised on isolated test disks, including a real ARM64 kernel under QEMU. It has not gone through a clean install on a second phone.
- USB SSH is key-only. Wi-Fi works but may reconnect. The GPU passed offscreen Freedreno FD620 rendering checks. Touch and rotation work with the reference FW01 panel. Bluetooth input, GPU power transitions and intermittent freezes need further testing.
- Automatic login, unencrypted ext4 and no secure screen lock. The power key toggles the backlight. Deep suspend, cellular service, voice calls, cameras, fingerprint, NFC and audio are outside this release's verified features.
- Retain stock super/vendor/odm, persist, modem, dsp, bluetooth and calibration partitions. No firmware blobs, universal images, personal client keys or third-party app packages are bundled.

## Step by step

Use a Windows 11 or Linux computer, Python 3.10+, OpenSSH client with ssh-keygen, curl and current [Android platform tools](https://developer.android.com/tools/releases/platform-tools). Keep 8 GB free on the PC. Use a direct data cable, only one phone and at least 70% charge. Keep USB NCM, ACM and IPv6 link-local networking available. On Linux give your regular account the necessary fastboot and ttyACM permissions. Run in a private local directory outside cloud sync. Substitute `python3` as needed.

Run `python picasso.py plan` for the offline outline. **Run one step at a time. Stop on any error.** The commands below omit the common `python picasso.py` prefix.

| Step | What to expect |
| --- | --- |
| `prepare --ram-only` | Download pinned boot inputs and create a private SSH keypair and RAM image in `.local/`. Protect this folder like a root credential |
| `trial` | With one unlocked phone in bootloader fastboot, start a temporary RAM shell. A blank display is possible |
| `inspect` | Pair over USB serial, verify the hardware and read back the original 128 MiB boot image. Back it up elsewhere. `ssh --ram` opens a terminal |
| `prepare` | Download the remaining pinned inputs and Alpine indexes |
| `stage` | Build the native helpers and desktop in RAM. Use `stage --stock-boot "stock-boot.img"` with your own matching firmware if necessary. No disk writes yet |
| **`install`** | **Erases userdata** after an interactive device-specific confirmation. Set separate passwords for picasso and root. Do not unplug or reboot. If USB drops, reconnect and use `status`. Never resubmit the write |
| `to-fastboot` | Request bootloader mode only after the phone reports completion. Wait for fastboot |
| `test-boot` | Temporarily boot from the new internal root, leaving boot untouched |
| `verify` | Confirm identity, ext4, GNOME, GPU and input device checks. Test touch, rotation, radio, stability and `ssh` yourself. Stop here if anything fails |
| `health --samples 60` | Optional. Observe numeric GNOME and kernel counters over USB, ten seconds apart. A failed sample is a reason to stop and investigate |
| `to-fastboot` | Save work first. This requires confirmation and a recent verification |
| **`flash-boot`** | **Overwrites boot** after separate confirmation, then reboots |
| `verify` | Verify the image bytes on boot and the running system again |
| `apps` | Optional, both ARM64 applications. Requires network access and about 10 GiB free. Exact hashes only. See [versions](apps.md) |

Start recovery only when no installation is running. From bootloader fastboot use `python picasso.py rescue` with the original pairing and `python picasso.py ssh --ram --pair` to pin the newly generated RAM server key via USB. Do not manually change state, format partitions, force a flash or disable signature checks. Never post raw logs, device IDs, network details, application secrets or `.local/` to issues.

An independent [ARM64 kernel experiment](kernel.md) builds from pinned Linux sources for testing in a diskless QEMU VM. It has not been booted on the reference phone. The installer continues to use boot223.

Based on [minhtritt1996/picasso-linux boot223](https://github.com/minhtritt1996/picasso-linux/releases/tag/v2026.11.21-boot223). [Source credits](sources.md) and [license](../LICENSE).
