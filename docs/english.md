# Ubuntu 24.04 LTS on the Redmi K30 5G

[中文首页](../README.md) · [Download v0.2.0-alpha.1](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1) · [Screenshots](apps.md) · [Measurements](validation.md) · [Recovery](recovery.md)

The reference phone boots Ubuntu 24.04.5 ARM64 with systemd and GNOME 46 on Wayland. The desktop lives on internal UFS storage. The boot chain uses [picasso-linux boot223](https://github.com/minhtritt1996/picasso-linux/releases/tag/v2026.11.21-boot223), a custom Linux `7.3.5-picasso-r3` kernel and a small Alpine-based initial RAM disk. Alpine also provides a temporary rescue shell. No Android installation or host VM is needed for normal use.

> [!CAUTION]
> **Spare phones only. Installing erases all userdata. A separate step overwrites boot.** This is experimental. Previous kernels have frozen or reset unexpectedly. The reference handset was migrated in place. The clean installer was tested on an isolated ARM64 virtual machine. A fresh install on a second phone is still unverified. There is no dual boot, disk encryption or secure screen lock. The desktop logs in automatically. Keep off-device backups, including your recovery codes, and know how to restore stock firmware. Do not relock the bootloader.

## Requirements

Only the standard Redmi K30 5G, product `picasso`, Snapdragon 765G / SM7250, **8 GB RAM and 128 GB storage**, original GPT, unlocked bootloader and a working traditional fastboot with `fastboot boot`. Keep the original super, vendor, odm, persist, modem, DSP, Bluetooth and calibration partitions intact. The installer requires a matching Novatek FW01 touch image from your own stock boot file. Stop for other panels, capacities and related models.

Use Windows 11 or Linux with Python 3.10+, OpenSSH including ssh-keygen, curl and current [Android platform tools](https://developer.android.com/tools/releases/platform-tools). Windows serial rescue also needs PowerShell 7. Keep 8 GB free on the computer, disable host sleep and start above 70% charge. Use a direct USB data cable with just one phone. Prevent VM USB capture. USB NCM with IPv6 link-local addresses and CDC ACM must work. On Linux grant your normal account fastboot and ACM permissions.

## Install one step at a time

Keep the phone ventilated and use a reliable computer USB data port. The PM7250B driver returns a fixed `Good` value and does not expose cell temperature. Neither the estimated percentage nor the chip temperature can establish battery health. The kernel may request higher charging currents on some power sources. Dedicated and fast chargers have not been validated. Avoid unattended charging.

Run a single installer or health command per pairing directory. If a command is still running, wait for it to close. The file `.local/operation.lock` may remain after the OS releases its lock. A previously paired USB or serial shell remains available. An interrupted trial health check also clears the previous verification.

Download **`picasso-linux-desktop-v0.2.0-alpha.1.zip` and its `.sha256` file** from the release above. Compare the SHA‑256 with the GitHub asset digest and check the ZIP using `Get-FileHash` on Windows or `sha256sum -c` on Linux. Extract to a private local directory outside cloud sync. Never flash the ZIP, `Image` or `root.tar.zst` directly.

Run `python picasso.py plan` in the extracted directory. Use `python3` where appropriate. The table omits the common `python picasso.py` prefix. **Pass `--ubuntu` during preparation. Without it, the installer selects legacy Alpine.** Read the [illustrated project overview](../README.md) and [detailed instructions](install.md). Stop on errors.

| Command | Expected outcome |
| --- | --- |
| `prepare --ubuntu --ram-only` | Download pinned rescue inputs, generate a private USB key pair and build the RAM image locally. The entire `.local/` directory now contains sensitive material, including a passwordless root key |
| `trial` | Temporarily boot the RAM shell from fastboot. The screen may stay blank |
| `inspect` | Pair via USB serial, validate the board, partition layout and USB SSH. Copy the full 128 MiB `.local/original-boot.img` and its checksum to safe storage. It only backs up boot |
| `prepare --ubuntu` | Fetch and check the Ubuntu root, extraction tools and r3 kernel. Keep the RAM session running |
| `stage --ubuntu` | Build a phone-specific boot file and stage Ubuntu entirely in RAM. If necessary, supply your own matching stock boot with `--stock-boot "stock-boot.img"`. Stop unless the installer reports success |
| **`install`** | **Permanently erase userdata** after device-specific confirmation, set distinct passwords for picasso and root, copy, verify and unmount. Do not interrupt. If USB drops, reconnect and use `status`. Do not repeat the write |
| `to-fastboot` | Only after successful installation, request bootloader mode and wait for fastboot |
| `test-boot` | Temporarily boot r3 against the new UFS root. The boot partition is still unchanged |
| `verify` | After GNOME loads, check the system, storage, touch scan state, SSH, GPU and desktop. Allow up to two minutes for initial panel recovery. Test actual touch, orientation, Bluetooth peripherals, Wi‑Fi and `ssh` yourself |
| `health --samples 60` | Optional USB checks of GNOME and kernel counters at roughly four-second intervals. A detected reboot or a desktop, filesystem or kernel warning invalidates the previous trial verification. Investigate any problems before verifying again. Wait for sampling to finish before proceeding |
| `to-fastboot` | Request bootloader mode again after verification and confirmation |
| **`flash-boot`** | **Overwrite only boot** after separate confirmation, then reboot |
| `verify` | Repeat the system checks, check the new boot ID and read back the image-length prefix of boot. After a flash attempt, `apps` and `camera` require a successful read-back. A failed or interrupted recheck invalidates the old result |
| `apps` or `camera` | Optional commands after final verification. The first installs pinned ARM64 Codex and CC Switch packages. The second installs a single-shot camera app. See [apps](apps.md) |

## What to expect

- Two separate tests on the same handset ran for three hours after a temporary boot and four hours after a persistent boot. The second test recorded 3,601 successful health checks. The first GNOME probe ran at 6.15 seconds, before the desktop was ready. The next 720 succeeded. During this test the kernel logged 77 Wi-Fi deauthentications followed by reassociation. There was no sustained physical Bluetooth keyboard and mouse workload.
- The battery gauge reached 100% on computer USB power. About two hours later the last connected sample still showed a net 47 mA flowing into the battery. About five minutes after disconnection the gauge read 88%. This voltage-based estimate can jump substantially. It cannot establish actual capacity loss or charge termination. See the [charging measurements](validation.md).
- The 1080 × 2400, 120 Hz panel uses 150% scaling by default. One brief screen-off/on cycle during the first 105 seconds may be a guarded recovery of the G7A panel and FW01 touch controller. Check `journalctl -b -u picasso-touch-start`. The r3 driver counted 177 contacts in 135 frames, confirming multi-contact reports. GNOME switched from portrait to landscape. Physical two-finger motion and release, correct orientation in all four positions and sustained simultaneous Bluetooth mouse and keyboard use still need confirmation.
- Freedreno FD620 rendering, H.264 hardware decoding, local development, speaker and microphone loopback, net battery charging and three RAW10 camera paths have been exercised on the reference unit. Camera quality is preliminary. The official ARM64 Codex desktop app and CC Switch have opened in isolated offline sessions as a normal user. Online login and model access are up to the owner.
- Wi‑Fi can drop and reconnect while idle. A fresh install confines OpenSSH to loopback until you explicitly trust a LAN profile and client IP for key access. Use `python picasso.py ssh` over USB or `python picasso.py ssh --serial` with the original pairing if the USB network is down. Neither works through every kernel hang.
- The USB serial fallback supports one client at a time. Its loopback SSH server requires the paired key, disables port forwarding and checks idle connections every eight seconds. A paced relay limits bursts to the PC and times out after 28 seconds without data in either direction. After an abrupt client exit, allow about a minute for the relay to clear. It was free after about 23 seconds in one test. All 192 rounds of a separate 256 KiB test matched in both directions. Use serial for short commands and small logs.
- On the original USB network setup, large transfers sometimes paused or timed out even with a responsive desktop. Ubuntu now tries to pace each outgoing USB SSH stream at 12 MiB/s. The IPv6 test completed 32 round trips of 4 MiB each way, all under 0.6 seconds. This change only applies to the installed system. If you lose the installer connection during a write, keep the phone powered and check `status` before doing anything else.
- Reduced CPU/GPU clocks and disabled deep sleep trade performance and battery life for stability. A hardware watchdog and a service monitor attempt recovery from specific classes of stalls. A frozen window or touch screen alone will not trigger a restart.
- The retained mouse and keyboard pairings use classic BR/EDR HID. Real Bluetooth LE peripherals, cellular calls, SMS, mobile data, GPS, fingerprint, the fourth camera, NFC card transactions and Android containers are unverified.

For RAM rescue only after all writes have stopped, use `python picasso.py rescue` from fastboot, then `python picasso.py ssh --ram --pair` to verify the new ephemeral host key via USB. Never delete local pairing state to bypass an error. Never publish your phone-specific images, logs, network details, account data or keys.

[Kernel build](kernel.md) · [Source packages and credits](sources.md) · [License](../LICENSE)
