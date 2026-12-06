# Plaud NotePin（初代 / 型号 880）固件回退方案：从 V2.2.2 降回官方 V0213

[English](./README.md) | 简体中文 | [AI Agent 接手手册](./AGENTS.md)

针对**初代 Plaud NotePin（硬件型号 `880`）**升级至 **`V2.2.2`（`V131586`）** 后出现「开始录音持续蜂鸣、十几秒自动中止录音」故障的排查记录、二进制安全验证方法与本地 `mitmproxy` 降级工具。

> **本仓库不包含任何 Plaud 专有固件二进制文件（`.bin`）。**  
> 一键脚本会自动从 Plaud 官方地址 `https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin` 下载固件，并在启动前强制校验 MD5 与 SHA-256。
>
> **如果未来官方 CDN 下架该固件导致无法下载**：可以发邮件到 **`wangchallen@gmail.com`**（标题注明 `Plaud NotePin V0213 固件`），我可以把个人归档的 `MFOTA_V0213_20260130131147.bin` 通过邮件发给你。拿到后放进 `firmware/MFOTA_V0213_20260130131147.bin` 并对照 `firmware/CHECKSUMS.txt` 校验即可离线使用。

---

## 一、适用范围与故障现象

- **适用设备**：初代 Plaud NotePin，硬件型号 **`880`**（主控 Realtek RTL8711 / AmebaD）。
  - **严禁用于其他 Plaud 型号**（如 Plaud Note、NotePin 2 或其他非 `880` 硬件）。
- **故障现象（`V2.2.2` / `V131586`）**：
  - 无论在设备上按键还是通过国际版 Plaud iOS App 发起录音，设备均持续蜂鸣，约 10 到 15 秒后自动停止录音，蓝牙仍保持连接。
  - 按客服建议在充电座上长按 12 秒复位无效。
- **真机实测结果**：
  - 2026 年 12 月 6 日将 `V2.2.2`（`V131586`）降回官方 **`V0213`** 全量包后，蜂鸣和十几秒断录问题彻底消失，设备恢复正常。

---

## 二、官方更新接口实测结论（2026-12-06）

### 1. 版本号编码规则
- 早期 `0.x` 系列采用十进制补零格式：`V0192`（`192`）、`V0213`（`213`）。
- `2.x.y` 系列采用字节位拼接 `(major << 16) | (minor << 8) | patch`：
  - `V2.0.10` = `0x02000A` = `131082`（`V131082`）
  - `V2.1.7` = `0x020107` = `131335`（`V131335`）
  - `V2.2.2` = `0x020202` = `131586`（`V131586`）

### 2. 接口鉴权与必填请求头
- 接口：`GET https://api.plaud.ai/device-app/device/version/880?version_code=<CODE>`
- 鉴权：国际版用户态 Cookie `pld_ut`（登录 `https://web.plaud.ai` 后可得；Workspace Token `WT` 会返回 `status: -3901`）。
- 必填头：`app-versionNumber`（例如 `4.6.0`；缺失会返回 `{"msg":"app version not found","status":-1}`；`<= 2.7.9` 返回 `version not found`）。

### 3. 官方升级链
```text
V0119 / V0126 / V0130 / V0133 / V0137 / V0139 / V0179 /
V0183 / V0190 / V0192 / V0195 / V0198 / V0207
    |
    v  (id=1429, package_type="full", 2026-01-30)
  V0213  ->  https://ota.plaud.ai/bins/MFOTA_V0213_20260130131147.bin
    |        大小:   1,128,440 bytes
    |        MD5:    0e0aa905dda32556f79422ea2b2a6e8c
    |        SHA256: 00268ae0d0c08bc2f6b36026068c0124ea17e2b37227d836d6dc785e38678fb4
    |
    v  (id=1537, 2026-07-29；同时 V2.0.10 与 V2.1.7 也全部直接指向 V2.2.2)
  V2.2.2 (V131586) -> https://ota.plaud.ai/bins/MFOTA_V2.2.2_20260729114606.bin
                      大小:   1,152,936 bytes
                      MD5:    c408a8e78313b07ffb458573e682fac4
                      SHA256: baf7046497584223d5765cd2f6b2562f3a863177f663fb5684e9f9b33bbb8ccf
```

截至 2026-12-06，官方接口已不再下发 `V2.1`（`V2.1.7`），但所有 `V0xxx` 早期版本仍会先收到官方 **`V0213` 全量包**（升入 `2.x` 分支前的最后一个正式版本）。

---

## 三、刷机前固件安全验证

在向 `V2.2.2` 设备刷入 `V0213` 之前，对两个官方 `.bin` 固件进行了结构解析与 ARM Thumb-2 反汇编核查：

1. **硬件平台与打包格式一致**：主控为 Realtek RTL8711 / AmebaD（`KM0 + KM4`，A/B 双槽 `OTA1/OTA2`，魔数 `81958711`），由 `[16 字节双镜像头] + [主控 OTA1 镜像] + [BLE 从芯镜像] + [512 字节 PLAUD.AI RSA-2048 签名尾]` 组成。
2. **RSA-2048 验签通过**：从 `V2.2.2` 提取内置 PEM 公钥，对 `MFOTA_V0213_20260130131147.bin` 尾部 256 字节签名（覆盖 `payload[:-512]`，`PKCS#1 v1.5 + SHA-256`）验签直接 `Verified OK`。可用本仓 `scripts/verify_firmware_compat.py` 一键复现。
3. **无设备端防回滚**：反汇编 `V2.2.2` 的 `mmi_ble_handle_fota_push_ind` 与 `tnt_fota_fw_verify` 确认设备仅校验来源版本号、文件大小 `< 2MB` 及 RSA 签名，不限制目标版本必须高于当前版本。
4. **NVRAM 与从芯兼容**：两版 `NVRAM_APP_VERSION` 结构体大小完全一致（`0x274` 字节，基址 `0x003f9000`），`host_to_ver = 0xffffffff`，`slave_to_ver = 0x1`（两版一致，跳过从芯 DFU）。

> **更高版本安全提示**：本方案仅在 `V2.2.2 -> V0213` 上完成真机实测。如果你的设备版本高于 `V2.2.2`（如 `V2.3.x` / `V3.x`），请先运行 `scripts/verify_firmware_compat.py` 并严格按照 [`AGENTS.md`](./AGENTS.md) 中的 5 道安全闸门核查后再决定是否降级。

---

## 四、回退到 `V0213` 操作步骤

### 准备条件
- 一台与手机连在**同一 Wi-Fi** 的 macOS 或 Linux 电脑（需安装 `mitmproxy` 或 `uv`）。
- NotePin 放在**充电座**上，电量保持在中等或满电。

### 1. 启动本地回退代理
```bash
git clone https://github.com/challenwang408408/plaud-notepin-v0213-rollback.git
cd plaud-notepin-v0213-rollback
./scripts/start_rollback_proxy.sh
```
脚本会自动完成：
- 若本地不存在 `firmware/MFOTA_V0213_20260130131147.bin`，自动从 Plaud 官方 CDN 下载；
- 强制校验 MD5 与 SHA-256，校验不通过拒绝启动；
- 在端口 `8888`（可用 `PORT=8899` 指定）启动 `mitmdump`，仅拦截 `api.plaud.ai`、`ota.plaud.ai` 和 `mitm.it`；
- 将大于 `V0213` 的更新查询伪装返回 `V<当前版本+1>` 并直供本地校验通过的 `V0213` 包；当设备已在 `V0213` 时返回 `version not found`，防止误升级。

### 2. iPhone 配置临时 Wi-Fi 代理与证书
1. 「设置 -> 无线局域网 -> 当前 Wi-Fi 右侧 `i` -> 配置代理 -> 手动」：服务器填脚本输出的局域网 IP，端口填 `8888`，点「存储」。
2. Safari 打开 **`http://mitm.it`**，点击 Apple 下载描述文件，点「允许」。
3. 「设置 -> 通用 -> VPN 与设备管理 -> `mitmproxy` -> 安装」。
4. 「设置 -> 通用 -> 关于本机 -> 证书信任设置 -> 开启 `mitmproxy` 完全信任」。

### 3. 在国际版 Plaud App 触发回退
1. 打开国际版 Plaud App，连接 NotePin，进入「固件更新」。
2. 确认更新说明显示 `V0213 for Pin (local verified rollback package)`，点击「立即更新 -> 开始更新」。
3. 等待下载与蓝牙传输到 `100%`。
4. **正常现象说明**：传输完成后设备写入 Flash 并重启进入 `V0213`。由于 App 期待的是伪装后的高版本号（例如 `V2.2.3`），而设备实际回报 `V0213`，App 界面通常会一直停在「重启中…」。耐心等待 1 到 2 分钟（切勿断电），退出更新页重新连接，确认固件版本变为 `V0213` 并实测录音 30 秒以上验证恢复正常。

### 4. 务必完成善后清理
1. 在电脑终端按 `Ctrl + C` 停止 `start_rollback_proxy.sh`。
2. iPhone：「设置 -> 无线局域网 -> 当前 Wi-Fi 右侧 `i` -> 配置代理 -> **关闭** -> 存储」（否则手机会断网）。
3. iPhone：「设置 -> 通用 -> VPN 与设备管理 -> `mitmproxy` -> **移除描述文件**」。
4. 后续在 Plaud 官方修复前，避免再次点击 NotePin 的固件更新。

---

## 五、如果官方链接失效如何获取固件包

出于版权与合规考虑，本仓库不直接托管 Plaud 专有 `.bin` 固件包。如果未来 Plaud 从官方 CDN 撤下了 `MFOTA_V0213_20260130131147.bin`，你可以发邮件到 **`wangchallen@gmail.com`** 联系我获取归档包，放入 `firmware/MFOTA_V0213_20260130131147.bin` 后重新运行 `./scripts/start_rollback_proxy.sh`（脚本会自动做 MD5 + SHA-256 校验）。

---

## 免责声明

本项目仅供个人设备自救与技术研究分享，与 Plaud.ai 官方无关。刷写固件存在使设备变砖的固有风险，请务必确认机型为**初代 Plaud NotePin（型号 `880`）**并自行承担操作风险。
