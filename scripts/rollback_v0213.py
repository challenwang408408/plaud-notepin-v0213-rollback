import hashlib
import json
import os
import re
import time
from pathlib import Path
from mitmproxy import http, tls

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FW_PATH = PROJECT_ROOT / "firmware" / "MFOTA_V0213_20260130131147.bin"
LOCAL_FW_PATH = Path(os.environ.get("FIRMWARE_PATH", str(DEFAULT_FW_PATH))).expanduser().resolve()

EXPECTED_MD5 = "0e0aa905dda32556f79422ea2b2a6e8c"
EXPECTED_SHA256 = "00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4"
EXPECTED_SIZE = 1128440
OTA_DOWNLOAD_URL = "https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin"
TARGET_VERSION_PATH = "/device-app/device/version/880"
LOG_PATH = PROJECT_ROOT / "logs" / "proxy.log"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()


def load_verified_local_firmware() -> bytes:
    if not LOCAL_FW_PATH.is_file():
        raise FileNotFoundError(
            f"Missing local firmware file: {LOCAL_FW_PATH}. "
            "Run ./scripts/start_rollback_proxy.sh to download from official CDN, "
            "or place MFOTA_V0213_20260130131147.bin there manually."
        )
    data = LOCAL_FW_PATH.read_bytes()
    md5_hex = hashlib.md5(data).hexdigest()
    sha256_hex = hashlib.sha256(data).hexdigest()
    if len(data) != EXPECTED_SIZE or md5_hex != EXPECTED_MD5 or sha256_hex != EXPECTED_SHA256:
        raise ValueError(
            "Local firmware checksum mismatch! "
            f"size={len(data)} (expected {EXPECTED_SIZE}), "
            f"md5={md5_hex} (expected {EXPECTED_MD5}), "
            f"sha256={sha256_hex} (expected {EXPECTED_SHA256})"
        )
    return data


LOCAL_FW_BYTES = load_verified_local_firmware()
log(
    f"[INIT] Verified local V0213 firmware: {LOCAL_FW_PATH.name} "
    f"({len(LOCAL_FW_BYTES)} bytes, md5={EXPECTED_MD5}, sha256={EXPECTED_SHA256[:16]}...)"
)


def parse_version_number(version_code: str) -> int | None:
    m = re.fullmatch(r"[Vv]?(\d+)", version_code.strip())
    if not m:
        return None
    return int(m.group(1))


def build_rollback_payload(target_num: int) -> dict:
    return {
        "data_version": {
            "id": 1429,
            "model": "880",
            "version_number": target_num,
            "version_code": f"V{target_num}",
            "version_description": "V0213 for Pin (local verified rollback package)",
            "version_type": "V",
            "version_state": True,
            "is_force": False,
            "is_Strong_Guidance": False,
            "download_url": OTA_DOWNLOAD_URL,
            "branch_id": 1,
            "package_type": "full",
            "source_version_code": "",
            "release_strategy": "normal",
            "release_start_time": "2026-02-09T02:17:00",
            "uid_white_list": None,
            "bin_md5": EXPECTED_MD5,
            "status": 1,
            "multilingual_id": 10252,
        },
        "msg": "success",
        "status": 0,
    }


def tls_failed_client(data: tls.TlsData) -> None:
    log(f"[TLS-FAIL-CLIENT] sni={data.context.client.sni} err={data.conn.error}")


def request(flow: http.HTTPFlow) -> None:
    host = flow.request.pretty_host

    # 1) Serve local checksum-verified V0213 full firmware directly
    if host == "ota.plaud.ai" and flow.request.path.split("?")[0] == "/bins/MFOTA_V0213_20260130131147.bin":
        log(f"[OTA-LOCAL-SERVE] {flow.request.method} {flow.request.pretty_url} -> local {len(LOCAL_FW_BYTES)} bytes")
        headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(LOCAL_FW_BYTES)),
            "ETag": f'"{EXPECTED_MD5}"',
            "Accept-Ranges": "bytes",
        }
        body = b"" if flow.request.method.upper() == "HEAD" else LOCAL_FW_BYTES
        flow.response = http.Response.make(200, body, headers)
        return

    # 2) Intercept firmware update check for NotePin Gen 1 (model 880) when current version > V0213 (213)
    if host == "api.plaud.ai" and TARGET_VERSION_PATH in flow.request.path:
        vc = flow.request.query.get("version_code", "")
        cur_num = parse_version_number(vc)
        log(f"[VER-REQ] {flow.request.method} {flow.request.pretty_url} (parsed={cur_num})")

        if cur_num is not None and cur_num > 213:
            target_num = cur_num + 1
            payload = build_rollback_payload(target_num)
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            flow.response = http.Response.make(
                200,
                body,
                {"Content-Type": "application/json; charset=utf-8"},
            )
            log(f"[VER-INJECT] Spoofed target V{target_num} -> local V0213 full bin (md5={EXPECTED_MD5})")
        elif cur_num == 213:
            log("[VER-PASSTHROUGH] Device is already on V0213; blocking accidental upgrade")
            body = json.dumps({"msg": "version not found", "status": -1}, separators=(",", ":")).encode("utf-8")
            flow.response = http.Response.make(
                200,
                body,
                {"Content-Type": "application/json; charset=utf-8"},
            )
