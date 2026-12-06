#!/usr/bin/env python3
"""Inspect and cross-verify Plaud NotePin Gen 1 (Model 880) MFOTA firmware images.

Usage:
  # Inspect a single firmware image
  python3 scripts/verify_firmware_compat.py firmware/MFOTA_V0213_20260130131147.bin

  # Cross-verify rollback target (e.g. V0213) against a currently installed firmware (e.g. V2.2.2 or V2.3.x)
  python3 scripts/verify_firmware_compat.py \
      firmware/MFOTA_V0213_20260130131147.bin \
      firmware/MFOTA_V2.2.2_20260729114606.bin
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

HEADER_SIZE = 16
TRAILER_SIZE = 512
SIG_SIZE = 256
MAX_FOTA_SIZE = 2 * 1024 * 1024  # 2 MiB limit checked in device FOTA handler
AMEBAD_MAGIC = b"81958711"
TRAILER_MAGIC = b"PLAUD.AI"
PEM_PUBKEY_RE = re.compile(
    rb"-----BEGIN PUBLIC KEY-----\r?\n[A-Za-z0-9+/=\r\n]+-----END PUBLIC KEY-----"
)


@dataclass
class FirmwareInfo:
    path: Path
    size: int
    md5: str
    sha256: str
    host_len: int
    slave_len: int
    host_to_ver: int
    slave_to_ver: int
    size_matches_layout: bool
    ota_tag: bytes
    has_amebad_magic: bool
    trailer_magic: bytes
    trailer_version: int
    build_timestamp: int
    pubkeys: list[bytes]
    raw: bytes

    @property
    def build_time_utc(self) -> str:
        try:
            return dt.datetime.fromtimestamp(self.build_timestamp, tz=dt.timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
        except (OverflowError, OSError, ValueError):
            return f"invalid ({self.build_timestamp})"

    @property
    def pubkey_fingerprints(self) -> list[str]:
        return [hashlib.sha256(k).hexdigest()[:16] for k in self.pubkeys]


def parse_firmware(path: Path) -> FirmwareInfo:
    raw = path.read_bytes()
    if len(raw) < HEADER_SIZE + TRAILER_SIZE + 64:
        raise ValueError(f"File too small to be a valid MFOTA image: {path} ({len(raw)} bytes)")

    host_len, slave_len, host_to_ver, slave_to_ver = struct.unpack("<4I", raw[:HEADER_SIZE])
    expected_total = HEADER_SIZE + host_len + slave_len + TRAILER_SIZE
    ota_tag = raw[HEADER_SIZE : HEADER_SIZE + 4]
    has_amebad_magic = raw[HEADER_SIZE + 0x18 : HEADER_SIZE + 0x20] == AMEBAD_MAGIC

    trailer = raw[-TRAILER_SIZE:]
    trailer_magic = trailer[:8]
    trailer_version, build_ts = struct.unpack(">2I", trailer[8:16])
    pubkeys = PEM_PUBKEY_RE.findall(raw)

    return FirmwareInfo(
        path=path,
        size=len(raw),
        md5=hashlib.md5(raw).hexdigest(),
        sha256=hashlib.sha256(raw).hexdigest(),
        host_len=host_len,
        slave_len=slave_len,
        host_to_ver=host_to_ver,
        slave_to_ver=slave_to_ver,
        size_matches_layout=(len(raw) == expected_total),
        ota_tag=ota_tag,
        has_amebad_magic=has_amebad_magic,
        trailer_magic=trailer_magic,
        trailer_version=trailer_version,
        build_timestamp=build_ts,
        pubkeys=pubkeys,
        raw=raw,
    )


def verify_signature_with_pubkey(fw: FirmwareInfo, pubkey_pem: bytes) -> tuple[bool, str]:
    payload = fw.raw[:-TRAILER_SIZE]
    signature = fw.raw[-SIG_SIZE:]
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        payload_file = tmp / "payload.bin"
        sig_file = tmp / "sig.bin"
        pub_file = tmp / "pub.pem"
        payload_file.write_bytes(payload)
        sig_file.write_bytes(signature)
        pub_file.write_bytes(pubkey_pem + b"\n")

        proc = subprocess.run(
            [
                "openssl",
                "dgst",
                "-sha256",
                "-verify",
                str(pub_file),
                "-signature",
                str(sig_file),
                str(payload_file),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        msg = (proc.stdout or proc.stderr).strip()
        return proc.returncode == 0, msg


def print_info(label: str, fw: FirmwareInfo) -> None:
    print(f"=== {label}: {fw.path.name} ===")
    print(f"  Size             : {fw.size:,} bytes (limit < {MAX_FOTA_SIZE:,}: {'OK' if fw.size < MAX_FOTA_SIZE else 'EXCEEDS'})")
    print(f"  MD5              : {fw.md5}")
    print(f"  SHA-256          : {fw.sha256}")
    print(f"  Header layout    : host_len=0x{fw.host_len:x}, slave_len=0x{fw.slave_len:x}, match={fw.size_matches_layout}")
    print(f"  Target versions  : host_to_ver=0x{fw.host_to_ver:08x}, slave_to_ver=0x{fw.slave_to_ver:08x}")
    print(f"  Host OTA header  : tag={fw.ota_tag!r}, AmebaD magic(81958711)={fw.has_amebad_magic}")
    print(f"  Signature tail   : magic={fw.trailer_magic!r}, ver=0x{fw.trailer_version:08x}, build={fw.build_time_utc}")
    print(f"  Embedded pubkeys : {len(fw.pubkeys)} (sha256[:16]={fw.pubkey_fingerprints})")


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__.strip(), file=sys.stderr)
        return 2

    target_path = Path(argv[1]).expanduser().resolve()
    target = parse_firmware(target_path)
    print_info("Target Firmware", target)

    if target.pubkeys:
        ok, msg = verify_signature_with_pubkey(target, target.pubkeys[0])
        print(f"  Self RSA verify  : {'PASS' if ok else 'FAIL'} ({msg})")

    if len(argv) == 2:
        return 0

    current_path = Path(argv[2]).expanduser().resolve()
    current = parse_firmware(current_path)
    print()
    print_info("Current (Installed) Firmware", current)

    print("\n=== Cross-Verification (Can Current Firmware Accept Target Rollback?) ===")
    checks: list[tuple[str, bool, str]] = [
        (
            "Layout & size < 2MB",
            target.size_matches_layout and target.size < MAX_FOTA_SIZE and current.size_matches_layout,
            f"target={target.size:,}B, current={current.size:,}B",
        ),
        (
            "Same platform (OTA1 + AmebaD 81958711)",
            target.ota_tag == b"OTA1"
            and current.ota_tag == b"OTA1"
            and target.has_amebad_magic
            and current.has_amebad_magic,
            f"target={target.ota_tag!r}/{target.has_amebad_magic}, current={current.ota_tag!r}/{current.has_amebad_magic}",
        ),
        (
            "PLAUD.AI trailer magic",
            target.trailer_magic == TRAILER_MAGIC and current.trailer_magic == TRAILER_MAGIC,
            f"target={target.trailer_magic!r}, current={current.trailer_magic!r}",
        ),
        (
            "BLE slave_to_ver compatibility",
            target.slave_to_ver == current.slave_to_ver,
            f"target=0x{target.slave_to_ver:x}, current=0x{current.slave_to_ver:x}",
        ),
        (
            "host_to_ver wildcard (0xffffffff)",
            target.host_to_ver == 0xFFFFFFFF,
            f"target=0x{target.host_to_ver:08x}",
        ),
    ]

    rsa_ok = False
    rsa_detail = "No PEM public key found in current firmware"
    if current.pubkeys:
        for idx, pem in enumerate(current.pubkeys):
            ok, msg = verify_signature_with_pubkey(target, pem)
            if ok:
                rsa_ok = True
                rsa_detail = f"PASS with current pubkey[{idx}] ({hashlib.sha256(pem).hexdigest()[:16]})"
                break
            rsa_detail = f"FAIL ({msg})"
    checks.append(("RSA-2048 signature (target signed for current pubkey)", rsa_ok, rsa_detail))

    all_passed = True
    for name, passed, detail in checks:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"  [{status}] {name}: {detail}")

    print("\n=== Automated Check Verdict ===")
    if all_passed:
        print("  ALL AUTOMATED BINARY/CRYPTO CHECKS PASSED.")
        print("  NOTE: Before flashing from an UNTESTED newer version (anything newer than V2.2.2/V131586),")
        print("        still disassemble current firmware to confirm:")
        print("          1) mmi_ble_handle_fota_push_ind / tnt_fota_fw_verify have NO anti-rollback version check")
        print("          2) NVRAM_APP_VERSION struct size/address (0x274 @ 0x003f9000) has NOT changed")
        return 0

    print("  STOP (NO-GO): One or more compatibility checks FAILED. Do NOT flash without deeper analysis.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
