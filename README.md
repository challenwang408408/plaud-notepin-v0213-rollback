# Plaud NotePin (Gen 1 / Model 880) Firmware Rollback: V2.2.2 to Official V0213

English | [简体中文](./README.zh-CN.md) | [AI Agent Runbook](./AGENTS.md)

Fix for **1st-generation Plaud NotePin (hardware model `880`)** devices that start **buzzing/beeping continuously when recording and stop recording automatically after ~10+ seconds** after upgrading to firmware **`V2.2.2` (`V131586`)**.

This repository documents the official Plaud OTA upgrade chain discovered on **2026-12-06**, the binary & ARM Thumb-2 safety verification performed before flashing, and a local `mitmproxy` rollback tool that safely flashes the official **`V0213`** full firmware package (`MFOTA_V0213_20260130131147.bin`).

> **No proprietary firmware binaries are hosted in this repository.**  
> The helper script downloads the official `V0213` package directly from Plaud's CDN (`https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin`) and verifies both its MD5 and SHA-256 checksums before use.
>
> **If the official Plaud CDN link ever becomes unavailable**, feel free to email **`wangchallen@gmail.com`** (subject: `Plaud NotePin V0213 Firmware`) and I can send you my archived copy of `MFOTA_V0213_20260130131147.bin`. You can drop it into `firmware/MFOTA_V0213_20260130131147.bin` and verify it against `firmware/CHECKSUMS.txt`.

---

## 1. Symptoms & Scope

- **Affected device**: 1st-generation Plaud NotePin, hardware model **`880`** (Realtek RTL8711 / AmebaD).
  - **Do NOT use this on other Plaud models** (Plaud Note, NotePin 2, or any model other than `880`).
- **Observed bug on `V2.2.2` (`V131586`)**:
  - Starting a recording (either from the device button or from the Plaud iOS App) triggers continuous buzzing/vibration, and recording stops automatically after roughly 10 to 15 seconds while Bluetooth remains connected.
  - Performing the 12-second dock reset suggested by support did not fix the issue.
- **Verified result**:
  - Rolling back `V2.2.2` (`V131586`) to official **`V0213`** (`MFOTA_V0213_20260130131147.bin`) completely resolved the continuous buzzing and premature recording stop on real hardware (tested on 2026-12-06 with international Plaud iOS App `4.6.0`).

---

## 2. Official Plaud OTA Upgrade Chain (Observed 2026-12-06)

### Version Number Encoding
- Early `0.x` firmware uses zero-padded decimal version codes: `V0192` (`192`), `V0213` (`213`).
- `2.x.y` firmware encodes `(major << 16) | (minor << 8) | patch`:
  - `V2.0.10` = `0x02000A` = `131082` (`V131082`)
  - `V2.1.7` = `0x020107` = `131335` (`V131335`)
  - `V2.2.2` = `0x020202` = `131586` (`V131586`)

### Endpoint & Required Headers
- Endpoint: `GET https://api.plaud.ai/device-app/device/version/880?version_code=<CODE>`
- Auth: International web session cookie (`pld_ut` from `https://web.plaud.ai`; workspace token `WT` returns `status: -3901`).
- Required header: `app-versionNumber` (for example `4.6.0`; omitting it returns `{"msg":"app version not found","status":-1}`).

### Upgrade Graph
```text
V0119 / V0126 / V0130 / V0133 / V0137 / V0139 / V0179 /
V0183 / V0190 / V0192 / V0195 / V0198 / V0207
    |
    v  (id=1429, package_type="full", 2026-01-30)
  V0213  ->  https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin
    |        Size:   1,128,440 bytes
    |        MD5:    0e0aa905dda32556f79422ea2b2a6e8c
    |        SHA256: 00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4
    |
    v  (id=1537, 2026-07-29; V2.0.10 and V2.1.7 also jump directly to V2.2.2)
  V2.2.2 (V131586) -> https://ota.plaud.ai/bins/MFOTA_V2.2.2_20260729114606.bin
                      Size:   1,152,936 bytes
                      MD5:    c408a8e78313b07ffb458573e682fac4
                      SHA256: baf7046497584223d5765cd2f6b2562f3a863177f663fb5684e9f9b33bbb8ccf
```

`V2.1` (`V2.1.7`) was no longer served by the API as of 2026-12-06, while all `V0xxx` versions still receive the official **`V0213` full package** (the last official release before the `V2.x` branch).

---

## 3. Pre-Flash Binary & Disassembly Safety Verification

Before flashing `V0213` onto a `V2.2.2` device, both firmware images were inspected structurally and disassembled (`ARM Thumb-2`):

1. **Identical hardware & packaging layout**: Realtek RTL8711 / AmebaD (`KM0 + KM4`, dual-slot `OTA1/OTA2`, magic `81958711`), packaged as `[16-byte dual-image header] + [host OTA1 image] + [BLE slave image] + [512-byte PLAUD.AI RSA-2048 trailer]`.
2. **RSA-2048 signature verified**: Extracting the PEM public key embedded inside `V2.2.2` and verifying the last 256 bytes of `MFOTA_V0213_20260130131147.bin` against `payload[:-512]` (`PKCS#1 v1.5 + SHA-256`) returns **`Verified OK`**. You can reproduce this automatically using `scripts/verify_firmware_compat.py`.
3. **No device-side anti-rollback check in `V2.2.2`**: Disassembling `mmi_ble_handle_fota_push_ind` and `tnt_fota_fw_verify` confirmed the device validates source version, `< 2 MiB` size limit, and RSA signature, without rejecting a lower target version.
4. **Compatible NVRAM & BLE slave metadata**: Both `V2.2.2` and `V0213` use the exact same `NVRAM_APP_VERSION` struct size (`0x274` bytes at `0x003f9000`), `host_to_ver = 0xffffffff` (flash host A/B slot), and `slave_to_ver = 0x1` (unchanged, skips BLE slave DFU).

> **Warning for newer firmware (`> V2.2.2`)**: Only `V2.2.2 -> V0213` has been verified on real hardware. If your device is on a newer version (such as `V2.3.x` or `V3.x`), run `scripts/verify_firmware_compat.py` against that newer firmware and follow the 5 safety gates in [`AGENTS.md`](./AGENTS.md) before attempting any rollback.

---

## 4. How to Roll Back to `V0213`

### Prerequisites
- macOS or Linux computer on the **same Wi-Fi network** as your phone.
- Either [`mitmproxy`](https://mitmproxy.org/) (`mitmdump`) or [`uv`](https://docs.astral.sh/uv/) (`uvx`) installed.
- NotePin placed on its **charging dock** with medium or full battery.

### Step 1: Start the local rollback proxy
```bash
git clone https://github.com/challenwang408408/plaud-notepin-v0213-rollback.git
cd plaud-notepin-v0213-rollback
./scripts/start_rollback_proxy.sh
```

What the script does automatically:
- If `firmware/MFOTA_V0213_20260130131147.bin` is not present locally, it downloads the official package from `https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin`.
- Verifies **both MD5 and SHA-256** against the known official hashes and refuses to start on any mismatch.
- Launches `mitmdump` on port `8888` (override with `PORT=8899 ./scripts/start_rollback_proxy.sh`), intercepting only `api.plaud.ai`, `ota.plaud.ai`, and `mitm.it`.
- When the Plaud App checks for updates from `V131586` (or any version `> 213`), it responds with a spoofed target version `V<current+1>` pointing to the verified local `V0213` package. Once the device is on `V0213`, it returns `version not found` to prevent accidental re-upgrade.

### Step 2: Configure temporary Wi-Fi proxy & CA certificate on iPhone
1. Go to **Settings -> Wi-Fi -> `(i)` next to your Wi-Fi -> Configure Proxy -> Manual**:
   - **Server**: LAN IP printed by the script
   - **Port**: `8888`
   - Tap **Save**.
2. Open Safari and visit **`http://mitm.it`**, tap **Apple** to download the profile, and tap **Allow**.
3. Go to **Settings -> General -> VPN & Device Management -> `mitmproxy` -> Install**.
4. Go to **Settings -> General -> About -> Certificate Trust Settings** and enable full trust for **`mitmproxy`**.

### Step 3: Trigger the firmware update in the Plaud App
1. Open the international Plaud App, connect your NotePin, and open **Firmware Update**.
2. Confirm the release description shows `V0213 for Pin (local verified rollback package)`, then tap **Update Now -> Start Update**.
3. Wait for firmware download and Bluetooth transfer to reach `100%`.
4. **Expected behavior**: After transfer completes, NotePin writes to flash and reboots into `V0213`. Because the App expects the spoofed higher version number (`V2.2.3`) while the device now reports `V0213`, the App UI may remain stuck on **"Restarting..."**. Wait **1 to 2 minutes** without interrupting power, then exit the update screen and reconnect the device.
5. Verify the firmware version is `V0213` and test a 30+ second recording to confirm the buzzing is gone.

### Step 4: Clean up (Required!)
1. Press `Ctrl + C` in the terminal to stop `start_rollback_proxy.sh`.
2. On iPhone: **Settings -> Wi-Fi -> `(i)` -> Configure Proxy -> Off -> Save** (leaving proxy on after stopping the script will break internet access).
3. On iPhone: **Settings -> General -> VPN & Device Management -> `mitmproxy` -> Remove Profile**.
4. Avoid tapping **Firmware Update** for NotePin in the Plaud App unless you confirm Plaud has released a fixed version.

---

## 5. Repository Layout

```text
plaud-notepin-v0213-rollback/
├── README.md                          # English documentation (this file)
├── README.zh-CN.md                    # Chinese documentation
├── AGENTS.md                          # AI Agent runbook (decision tree, 5 safety gates, troubleshooting)
├── LICENSE                            # MIT License (scripts & docs only)
├── firmware/
│   └── CHECKSUMS.txt                  # Official MD5 & SHA-256 checksums for V0213 and V2.2.2
└── scripts/
    ├── rollback_v0213.py              # mitmproxy addon (serves verified local V0213 image)
    ├── start_rollback_proxy.sh        # One-click downloader, verifier, and proxy launcher
    └── verify_firmware_compat.py      # Standalone MFOTA header & RSA-2048 cross-verification tool
```

---

## 6. If the Official Download Link Goes Down

Plaud may eventually remove `MFOTA_V0213_20260130131147.bin` from `ota.plaud.ai`. To respect copyright and avoid distributing proprietary binaries publicly, the `.bin` file is intentionally excluded from this repository.

If `start_rollback_proxy.sh` fails to download the file from Plaud's CDN, email **`wangchallen@gmail.com`** and I will share the archived `MFOTA_V0213_20260130131147.bin` via email. Place it at `firmware/MFOTA_V0213_20260130131147.bin` and re-run `./scripts/start_rollback_proxy.sh` (the script will automatically verify both MD5 and SHA-256).

---

## Disclaimer

This project is shared solely for personal device recovery and technical research. It is not affiliated with or endorsed by Plaud.ai. Flashing firmware carries inherent risk of bricking hardware; use at your own risk and verify your device model is **Gen 1 NotePin (`880`)** before proceeding.
