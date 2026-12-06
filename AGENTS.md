# AGENTS.md: AI Agent Runbook for Plaud NotePin (Gen 1 / Model 880) Firmware Rollback

This runbook is designed for an AI coding agent taking over months or years later when a user asks to diagnose or roll back a 1st-gen Plaud NotePin (`model 880`) firmware regression. Do **not** blindly start the proxy and flash a device without walking through the decision tree and safety gates below.

## 1. Hard Boundaries (Stop Conditions)

1. **Hardware model allowlist**: Only for **1st-generation Plaud NotePin (`model 880`, Realtek RTL8711 / AmebaD)**. If the device is any other model (Plaud Note, NotePin 2, etc.), STOP immediately.
2. **Never blind-flash from untested newer firmware**: Only **`V2.2.2` (`V131586`) -> `V0213`** has been verified by disassembly and real-hardware flashing (2026-12-06). For any installed version newer than `V2.2.2`, all 5 Go/No-Go gates in Section 4 MUST pass before flashing.
3. **Explicit user confirmation before flashing**: Verify hardware model, battery/dock status, current firmware version, and checksum/compatibility outputs before instructing the user to tap "Start Update".
4. **Mandatory cleanup**: After stopping the proxy, verify the listen port is released and explicitly remind the user to disable the iPhone Wi-Fi proxy and remove the `mitmproxy` profile (leaving the proxy enabled breaks phone internet).

---

## 2. Decision Tree

Confirm two facts first: **hardware model == `880`** and **current firmware version**.

| Device State | Action |
|---|---|
| Model `880`, current `V2.2.2` (`V131586`) | Verified path. Skip reverse engineering and go directly to Section 5 (Rollback SOP). |
| Model `880`, current `> V2.2.2` (e.g. `V2.3.x`, `V3.x`) | Untested path. Fetch the installed firmware image (Section 3) and pass all 5 safety gates (Section 4) before flashing. |
| Model `880`, already on `V0213` (`213`) and still buzzing/failing | Not caused by the `V2.2.2` upgrade regression. Do not re-flash; troubleshoot hardware or new variables. |
| Non-`880` or unknown model | STOP immediately. |

---

## 3. Official OTA API Lookup Recipe

- **Endpoint**: `GET https://api.plaud.ai/device-app/device/version/880?version_code=<CODE>`
- **Version encoding**:
  - `0.x`: zero-padded decimal (`V0192`, `V0213`).
  - `2.x.y+`: `(major << 16) | (minor << 8) | patch` (`V2.2.2` -> `V131586`, `V2.1.7` -> `V131335`, `V2.0.10` -> `V131082`).
- **Required auth & headers**:
  - Session cookie `pld_ut` from international `https://web.plaud.ai` (do NOT use workspace token `WT`, which returns `status: -3901`).
  - Header `app-versionNumber` (e.g. `4.6.0` or current Plaud iOS App version; missing header returns `app version not found`, too-old version returns `version not found`).
- **How to fetch a newer installed firmware `.bin` for safety analysis**:
  - Query with an older `version_code` (such as `V0213` or `V131586`) and download `data_version.download_url`.
  - If the endpoint or headers have changed, run a read-only proxy capture while tapping "Firmware Update" (without installing) to observe the live request.

---

## 4. Five Go/No-Go Safety Gates (Required When Current Firmware > `V2.2.2`)

If any gate fails, **STOP (NO-GO)** and report findings to the user.

### Gates 1 & 2: Binary Structure, BLE Slave Version & RSA-2048 Signature (Automated)
Run:
```bash
python3 scripts/verify_firmware_compat.py \
  firmware/MFOTA_V0213_20260130131147.bin \
  <path/to/current_installed_fw.bin>
```
All 6 checks must print `[PASS]`:
- Layout `16 + host_len + slave_len + 512 == total_size` and total size `< 2 MiB`
- `OTA1` tag and Realtek AmebaD magic `81958711`
- `PLAUD.AI` 512-byte trailer magic
- Matching `slave_to_ver` (`0x1`) and `host_to_ver == 0xffffffff`
- RSA-2048 signature verification of `V0213` (`payload[:-512]` vs last 256 bytes) passes using the PEM public key embedded inside `<current_installed_fw.bin>`

### Gate 3: Disassembly Check for Anti-Rollback Logic
Inspect the host image slice (`raw[16 : 16 + host_len]`) using ARM Thumb-2 disassembly (`llvm-objdump` / Ghidra / radare2):
- Locate strings/functions: `mmi_ble_handle_fota_push_ind`, `tnt_fota_fw_verify`, `split_fota`, `plaud_verify_signature_data`.
- Confirm no new `target_version > current_version` or anti-rollback floor check was added. If added, **NO-GO**.

### Gate 4: NVRAM Schema Compatibility
Locate `tnt_config_load_app_db` and `NVRAM_APP_VERSION` in `<current_installed_fw.bin>`:
- Both `V0213` and `V2.2.2` use struct size `0x274` bytes at base address `0x003f9000`.
- If changed, warn the user about possible settings corruption or factory-reset requirements before proceeding.

### Gate 5: App-Side Protocol & SSL Pinning Probe
Before tapping "Update Now", start the proxy and open the Firmware Update screen once, then inspect `logs/proxy.log`:
- Seeing `[VER-REQ]` and `[VER-INJECT]` confirms HTTPS interception works.
- Seeing `[TLS-FAIL-CLIENT]` after confirming iOS Certificate Trust Settings are enabled indicates the newer App added SSL Pinning: STOP and inform the user.

---

## 5. Rollback Execution SOP

1. **Check firmware & port**:
   - Run `./scripts/start_rollback_proxy.sh` (automatically downloads official `MFOTA_V0213_20260130131147.bin` if missing and verifies MD5 `0e0aa905dda32556f79422ea2b2a6e8c` + SHA-256 `00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4`).
   - If the official CDN link is no longer reachable, inform the user they can request the archived file by emailing `wangchallen@gmail.com` and place it at `firmware/MFOTA_V0213_20260130131147.bin`.
   - Ensure port `8888` is free (or override with `PORT=8899`).
2. **Run local self-test before touching the phone**:
   ```bash
   curl -sk --proxy http://127.0.0.1:8888 "https://api.plaud.ai/device-app/device/version/880?version_code=V131586"
   curl -sk --proxy http://127.0.0.1:8888 -o /tmp/fw_check.bin "https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin" \
     && shasum -a 256 /tmp/fw_check.bin && rm -f /tmp/fw_check.bin
   ```
   Confirm spoofed `"version_code":"V131587"` and matching SHA-256 `00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4`.
3. **Guide flash & monitor `logs/proxy.log`**:
   - Confirm `[VER-INJECT]` and `[OTA-LOCAL-SERVE] ... -> local 1128440 bytes`.
   - Warn the user in advance that the App may stay on `"Restarting..."` after `100%` because the device reboots reporting `V0213` instead of the spoofed `V<cur+1>`. Wait 1 to 2 minutes without cutting power, then exit and reconnect.
4. **Verify & clean up**:
   - Confirm firmware shows `V0213` and a 30+ second recording succeeds without buzzing.
   - Stop the proxy, verify port `8888` is closed, remind the user to disable iPhone Wi-Fi proxy and delete the `mitmproxy` profile, and clean up `logs/proxy.log`.

---

## 6. Troubleshooting Matrix

| Symptom | Likely Cause | Fix |
|---|---|---|
| `http://mitm.it` does not load on iPhone | Firewall blocking port, Wi-Fi client isolation, wrong LAN IP/port | Verify LAN IP, check firewall rules, or test over a direct hotspot |
| `[TLS-FAIL-CLIENT]` in `logs/proxy.log` | Certificate full trust not enabled, or App added SSL Pinning | Recheck Settings -> General -> About -> Certificate Trust Settings; if enabled and other HTTPS works, App uses SSL Pinning |
| App says "Up to date" with no `[VER-REQ]` | Cached response or changed API domain | Force-quit and reopen Plaud App; if still silent, capture without `--allow-hosts` to inspect live hosts |
| `[VER-REQ]` logged without `[VER-INJECT]` | `version_code` format changed (`parsed=None`) | Update `parse_version_number()` in `scripts/rollback_v0213.py` |
| Transfer fails mid-way after download | Low battery, Bluetooth drop, or iPhone screen lock | Dock NotePin until charged and keep App in foreground with screen awake |
