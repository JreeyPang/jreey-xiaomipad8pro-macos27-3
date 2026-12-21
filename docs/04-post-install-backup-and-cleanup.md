# 04 — 双系统验收、极简救援备份与 WSL2 C 盘空间回收

刷入永久 `boot_a` 并完成 RAM 全量 SHA-256 回读校验后，执行 `fastboot reboot` 拔掉 USB 线，即可开始真机验收与后续收尾。

---

## 1. 真机双系统验收清单

1. **拔线冷启动进 macOS**：
   - 开机应出现 **Xiaomi Pad 8 Pro（UniXNU）** 图形引导菜单（默认 5 秒自动进 macOS）。
   - 进入 macOS 桌面后持续停留 **3 分半钟以上**，确认**不再触发 180 秒定时重启**。
   - 可打开 `PianoStatus.app` 与 `HardwareDiag.app` 检查 Wi-Fi、蓝牙、屏幕、电池、传感器等状态。
   - **安全必做**：修改 macOS 默认登录密码（初始默认通常为 `admin` / `admin`）。
2. **切入 Android A（必做）**：
   - 重启平板，在 UniXNU 菜单用音量键选择 **`Android`**、电源键确认。
   - 确认能正常进入国行 HyperOS `OS4.0.6.0.XPYCNXM`，查看存储总容量接近 **200 GB**。
   - 进入安卓后系统会自动将 `slot-successful:a` 重新标记为 `yes`（解除 7 次重试倒计时）。
   - **防变砖必做**：在 HyperOS 系统更新设置里**关闭自动下载更新与夜间自动安装（OTA）**，避免官方 OTA 覆盖挂接后的 `boot_a` 或静默切换槽位。
3. **返回 macOS**：
   - 在 Android 中点击重启，确认自动回到 UniXNU 菜单并再次顺利进入 macOS 桌面。

---

## 2. 极简救援备份（仅约 110 MB，建议存私人网盘）

全套编译环境动辄上百 GB，但**真正需要长期妥善保存的本机救援与身份文件原始不到 500 MB，压缩后只有约 110 MB**！

可以使用本仓库的 [scripts/pack-rescue-backup.py](../scripts/pack-rescue-backup.py) 一键打包并逐文件回读校验 SHA-256：

```bash
python3 scripts/pack-rescue-backup.py \
  --work ~/piano-macos/install-piano-200 \
  --memory-json ~/piano-macos/inputs/piano-memory.json \
  --board-dir ~/piano-macos/device-config/preview-only-piano-a \
  --bundle-dir ~/piano-macos/reset-200/bundle \
  --output /mnt/d/Piano-Rescue/Piano8Pro-Backup.zip
```

压缩包包含：
- `backup/`：原厂 34 分区 GPT（`gpt.bin`、`table.txt`、`backup.json`）及原厂 `boot_a`、`init_boot_a`、`vendor_boot_a`（完整兼容官方 `tools/install restore-android`）
- `identity/IDENTITY.BIN`：本机唯一 macOS 设备身份
- `sensors/piano-sensors.pack`：本机传感器校准包
- `device-config/`：本机 `piano-memory.json` + 实机匹配板级配置 `preview-only-piano-a/`
- `install-record/`：已验签通过的 `boot-target.img`、`install-state.json`、`trial-boot-report.log` 及版本元数据
- `SHA256SUMS.txt` 与恢复说明

> [!CAUTION]
> 该压缩包含本机唯一 `IDENTITY.BIN` 及小米原厂分区镜像，**只存个人私密网盘/本地硬盘，绝对不要公开分享或提交到 GitHub！**

### 可选：离线归档全部编译原料与 Docker 镜像（约 5.3 GB）
如果以后还想升级编译新版 macOS，但平时不想把 `inputs`（7.6 GB）和 Docker 编译镜像（3.8 GB）留在 C 盘，可以用 `tar` + `pigz` 打包（**必须用 `tar.gz` 而不是 `zip`，以完整保留 macOS/iOS SDK 软链接和 git 权限**）：

```bash
OUT=/mnt/d/Piano-Rescue
# 1. 归档 inputs + 仓库 + 板级配置 + 安装记录（实测压后约 4.4 GB）
tar -C ~/piano-macos -cf - inputs xiaomipad-8pro-macos-linux device-config install-piano-200 rescue-200 \
  | pigz -p 8 -6 > "$OUT/Piano8Pro-Inputs-And-Repo.tar.gz"

# 2. 归档 Docker 编译镜像（实测压后约 887 MB）
docker save gunyahvm-macos-kit-build:<TAG> gunyahvm-macos-appleclang:<TAG> \
  | pigz -p 8 -6 > "$OUT/Piano8Pro-Docker-Images.tar.gz"

# 3. 校验完整性
pigz -t "$OUT/Piano8Pro-Inputs-And-Repo.tar.gz"
pigz -t "$OUT/Piano8Pro-Docker-Images.tar.gz"
```

将来需要恢复时，在 WSL Ubuntu 内两条命令即可满血还原：
```bash
mkdir -p ~/piano-macos
tar -I pigz -xf /mnt/d/Piano-Rescue/Piano8Pro-Inputs-And-Repo.tar.gz -C ~/piano-macos
docker load -i /mnt/d/Piano-Rescue/Piano8Pro-Docker-Images.tar.gz
```

---

## 3. 回收 WSL2 占用的 200 GB C 盘空间（实测立省 80–200 GB）

完成多次构建后，很多人会发现 Windows C 盘下 WSL2 的 `ext4.vhdx` 暴涨到 **200 GB+**，即使 Ubuntu 里删完大文件，C 盘看起来依然没变空。原因有两点：
1. 中间构建目录（`out-piano-200` ~61 GB、`out-piano` ~25 GB、`reset-200` ~3 GB）极其庞大；
2. WSL2 的虚拟磁盘删除文件后不会立刻把空闲块交还给 Windows NTFS。

### 回收步骤
1. **先确认已保留板级配置和救援备份**，然后删除已完成使命的构建目录：
   ```bash
   mkdir -p ~/piano-macos/device-config
   cp -a ~/piano-macos/out-piano-200/preview-only-piano-a ~/piano-macos/device-config/
   rm -rf ~/piano-macos/out-piano-200 ~/piano-macos/out-piano ~/piano-macos/reset-200 ~/piano-macos/ram-installer ~/piano-macos/reset-src
   ```
2. **在 WSL root 下执行 `fstrim`**，将所有已释放的 ext4 数据块通知给稀疏 VHDX：
   ```powershell
   wsl -d Ubuntu-24.04 -u root -- fstrim -v /
   ```
   实测开启了稀疏模式的 `ext4.vhdx` 执行 `fstrim` 后，C 盘可用空间立刻从 **110 GB 涨回 192 GB**（`ext4.vhdx` 实际占盘从 ~120 GB 降至 **37.9 GB**，逻辑大小虽仍显示 201 GB 但不占真实磁盘）。
3. **（可选）离线深度压缩剩余 ~20 GB 碎片**：以**管理员身份**运行 PowerShell：
   ```powershell
   wsl --shutdown
   Optimize-VHD -Path "$env:LOCALAPPDATA\wsl\<你的实例GUID>\ext4.vhdx" -Mode Full
   ```
4. **（如果编译原料也已上传网盘、平时不用 WSL）**：确认备份无误后直接 `wsl --unregister Ubuntu-24.04`，可一次性把剩余空间全部归还给 C 盘。
