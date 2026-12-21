# 03 — B 槽切 A 槽、RAM 流式落盘、试启动排障与永久引导

本节是整个刷机过程最核心的实战与排障精华，覆盖从 **B 槽迁移到 A 槽** 到 **永久写入 `boot_a` 并全量回读校验** 的每一步，以及几个在公开文档里几乎找不到、实机一定会碰到的深水坑。

---

## 1. 第一关：把平板安全地从 B 槽切到 A 槽

`counhopig` 的安装器 `tools/installer/main.py` 全程强制 `current-slot == 'a'`（会挂接 `boot_a`，且 macOS 的 `PianoAdsp` / `Sm8750Bluetooth` 驱动直接从 `modem_a` / `bluetooth_a` 读取固件）。

但很多出厂后做过系统更新的平板当前运行在 **B 槽（`_b`）**，且启用了 Virtual A/B（`ro.virtual_ab.enabled=true`），**绝对不能直接跑 `fastboot --set-active=a`**（A 槽逻辑分区未就绪会导致直接进不去系统）。

### 推荐做法：通过系统更新本地安装同版本完整 OTA（零风险）
1. 在电脑上准备好与当前版本一致的国行完整卡刷 OTA 包（`piano-ota_full-OS4.0.6.0.XPYCNXM-*.zip`，约 9.6 GB），推送到平板：
   ```bash
   adb push piano-ota_full-OS4.0.6.0.XPYCNXM.zip /sdcard/Download/
   ```
2. 在平板上操作：**设置 → 我的设备 → 点击 Xiaomi HyperOS 图标 → 连续点击图标 7–10 次打开扩展功能 → 右上角 `⋮` → 手动选择安装包 → 选择刚推入的完整包**。
3. 升级会自动把完整 `OS4.0.6.0.XPYCNXM` 写入非活动槽 **`_a`**，重启后即切入 A 槽并完成 Virtual A/B 合并。

### 切槽后的强制核验（全满足才允许进入下一步）
在安卓桌面通过 ADB 核验：
```bash
adb shell getprop ro.boot.slot_suffix            # 必须为 _a
adb shell getprop sys.boot_completed             # 必须为 1
adb shell getprop ro.build.version.incremental   # 必须为 OS4.0.6.0.XPYCNXM
```
再重启到 Fastboot 核验：
```bash
fastboot -s <SERIAL> getvar is-userspace         # 必须为 no
fastboot -s <SERIAL> getvar current-slot         # 必须为 a
fastboot -s <SERIAL> getvar slot-successful:a    # 必须为 yes
fastboot -s <SERIAL> getvar slot-unbootable:a    # 必须为 no
```

> 备选兜底：若某些版本 Updater 拒绝同版本本地安装，可使用 `payload-dumper-go` 解出全部分区，在 Fastboot 写物理 `*_a`（保留 `*_b` 作退路），再进 `fastbootd` 调整并写入 `super` 内 8 个 `*_a` 逻辑分区；或者用官方 Fastboot 线刷包配 `flash_all.bat`（**绝不能用 `flash_all_lock.bat`**）。

---

## 2. 第二关：原厂救援备份、改 GPT 与绕过 ABL 21 GiB 断连

### 2.1 写盘前的强制前置步骤
1. 先跑只读预览确认分区几何，核对 1–33 受保护分区 100% 保持原样。
2. 通过 RAM 维护环境（`installer.img`）提取并双份校验原厂备份（本机一份 + 外部盘一份，共 9 个文件）：
   - `gpt.bin`、`table.txt`、`backup.json`
   - `android/{boot_a,init_boot_a,vendor_boot_a}.img` 与 `current/{boot_a,init_boot_a,vendor_boot_a}.img`
3. 在宿主机用 `tools/boot-hook.py` 提前合成候选 `boot-target.img`（v4 Android 内核 + `stage0.bin` + `uefi-esp.img`），确认大小与原 `boot_a` 完全一致（`100,663,296` 字节）。
4. 生成本机唯一 `IDENTITY.BIN` 和从 `persist` 提取构建的传感器校准包 `piano-sensors.pack`。

### 2.2 为什么官方 `tools/install install --execute` 会拒绝直接刷系统盘？
小米 8 Pro 的 ABL bootloader 在执行超过 21 GiB 的大型稀疏镜像 `fastboot -S 256M flash macos disk.sparse` 时容易中途 USB 断连，所以上游代码在 `install` 动作中设置了 `SYSTEM_DISK_LIMIT` 保护。

### 2.3 实战落盘流程（RAM 流式写入 + 校验 + 官方 `resume` 收尾）
1. 在 RAM 维护 Linux 中使用 `sgdisk` 应用已核对的新 37 分区表，执行 `sgdisk --verify /dev/sda` 确认 `No problems found`，重启回 Fastboot 核验 `partition-size:userdata / macos_esp / macos_nvram / macos`。
2. 在 Fastboot 下执行小分区擦除与刷写（毫秒级完成，无断连风险）：
   - `erase userdata`、`erase metadata`
   - `flash macos_esp esp.sparse`（已用 `first_lba` 修补 FAT32 起始扇区）
   - `flash macos_nvram nvram-init.sparse`
3. **通过 RAM 维护环境直接流式写入 `/dev/sda37`（`macos` 分区）**：
   - 将静态编译的 ARM64 接收器上传到 `/run` 并核验 SHA-256，在 `/dev/sda37` 保持未挂载且容量精确匹配 `279,453,872,128` 字节的前提下，先写入 `disk.sparse` 的全部数据区段并逐区段读回校验 SHA-256；
   - **全部数据区段校验无误后，最后才单独写入 `disk-header.sparse`（4096 字节 APFS 容器头）并 `fsync`**。
4. 在 RAM 维护环境中挂载 `macos_esp`，原子写入 `IDENTITY.BIN` 与 `piano-sensors.pack` 并读回校验 SHA-256。
5. 将前 7 步准确记录到 `install-state.json`（`completed` 顺序为 `erase:userdata` → `erase:metadata` → `flash:macos_esp` → `flash:macos_nvram` → `flash:macos` → `flash-header:macos` → `device-files:macos_esp`，此时 `verified_boot_sha256` 仍为 `null`，**尚未触碰 `boot_a`**）。

---

## 3. 第三关：试启动超时根因深度排障（最关键突破！）

按官方 `tools/installer/main.py` 的 `resume()` → `verify_boot_target()` 逻辑：
1. 安装器把试启动菜单 `unixnu-trial.toml`（带 `args = "piano-reset-after=180 piano-reset-to=bootloader"`）写入 ESP，清除启动状态，重启回 Fastboot。
2. 执行 `fastboot boot uefi-esp.img`（纯 RAM 临时引导）进入 macOS 桌面。
3. 等待 macOS 启动至桌面、系统内置守护进程 `org.piano.boot-healthy`（`/opt/piano/bin/boot-switch clear-attempts`）自动清零 PMIC SDAM2 保护计数，然后等待 180 秒定时重启自动回到 Fastboot，再进 RAM 维护环境核验 `trial_healthy(report)` 并写入 `boot_a`。

### 3.1 遇到的顽固现象
实机上 **macOS 明明已经顺利进入桌面，180 秒定时重启也正常触发了，但重启后总是掉进 Android 欢迎页（USB `2717:ff40`），绝不自动进 Fastboot**，导致安装器等满 300 秒报 `TimeoutError` 退出！

### 3.2 源码级定位的精确根因（上游参数拼接顺序 Bug）
排查 `BOOT.BIN`、XNU 补丁与 `pexpert/gen/bootargs.c` 后，完整复现了因果链：

1. `tools/boot-build-kc.py` 因 DarwinBoot 头部 `CommandLine` 限制在 1024 字节，把构建参数拆成两段：
   - **头部 `CommandLine`**（约 882 字节，留在 `BOOT.BIN` 头）
   - **尾部 ADT `/chosen/piano-boot-args`**，其中包含生产环境的默认参数：
     ```text
     ... piano-boot-guard=180 piano-boot-guard-exec=WindowServer piano-reset-to=normal project-image=1
     ```
2. 试启动时，`unixnu-trial.toml` 把 `piano-reset-after=180 piano-reset-to=bootloader` 追加到了**头部 `CommandLine`** 末尾。
3. 但 XNU 内核补丁 `0066-k27-piano-boot-args-the-ADT-s-tail-appended-to-the-boot-args.patch` 是在启动时把 **ADT 尾部拼在 `CommandLine` 后面**！最终合并给内核的启动参数顺序变成：
   ```text
   <head> piano-reset-after=180 piano-reset-to=bootloader <tail ... piano-reset-to=normal ...>
   ```
4. XNU 的 `PE_parse_boot_argn_internal()` 从左到右扫描整个字符串且**后者覆盖前者**！因此 **`piano-reset-to=normal` 必定覆盖 `piano-reset-to=bootloader`**。
5. 结果：`piano-reset-after=180`（尾部没有重复项）正常生效并在 180 秒触发 PSCI 重启，但 `piano_reset_init()` 读到的 `piano-reset-to` 是 `"normal"`，没有写 PMIC SDAM 重启原因 `2`（bootloader），重启后 ABL 就按正常路径进了 Android！

### 3.3 零绕过、100% 合规的优雅解法（`Sm8750Dwc3` `reset fastboot`）
我们**不需要重打包 `BOOT.BIN`**（正式日常使用本来就需要 `piano-reset-to=normal`），也**绝对不需要绕过任何 SDAM 保护检查**！

查阅 `drivers/soc/usb/Sm8750Dwc3/Sm8750Dwc3.cpp` 发现：macOS 内核自带的 USB 调试监控口（`USB VID:PID 1209:0001`，接口 `MI_00`，随 `sm8750-usb=2` 默认开启）原生支持一条 `reset fastboot` 命令：
- 它会设置 `machdep.sm8750_restart_started = 1` 锁定重启原因，通过 SPMI 写入 PMIC SDAM 重启原因 `2`（bootloader），然后调用 `PEHaltRestart(kPERestartCPU)` 精准重启进入 ABL Fastboot！

因此，在运行官方 `verify_boot_target()` 的同时，在 Windows 宿主机并行启动本仓库的 [scripts/watch_macos_reset.py](../scripts/watch_macos_reset.py)：
1. 自动侦测 `USB 1209:0001 MI_00` 串口上线；
2. 轮询 `uptime`，等待 macOS 稳定运行至 **`uptime >= 110s`**（实测约 `68s` 时 `WindowServer`/`Dock`/`Finder` 及 `org.piano.boot-healthy` 已全部就绪并自然清零 SDAM2 保护字节）；
3. 自动发送 `reset fastboot`，平板在 1 秒内精准重启回 **A 槽 ABL Fastboot**，全程**零实体按键操作**！
4. 官方 `verify_boot_target()` 立即接住 Fastboot，进 RAM 读取完整 `installer-device check-default-boot`，严格通过 `trial_healthy(report) == True`（`SDAM_B64=AAAAAAAAAAA=`，8 字节全零），自动恢复正常的 `EFI/UniXNU/unixnu.toml`（清除 `piano-reset-after=180`），然后自动刷写 `boot-target.img` 到 `boot_a`！

---

## 4. 第四关：刷完 `boot_a` 后 `slot-successful:a` 重置为 `no` 的处理

`fastboot flash boot_a boot-target.img` 写入成功后执行 `fastboot reboot bootloader` 时，会观察到一个完全正常的高通 A/B 引导行为：
- **`slot-successful:a` 会自动从 `yes` 变为 `no`，`slot-retry-count:a` 重置为 `7`**（`slot-unbootable:a` 仍为 `no`）。

注意两件事：
1. **RAM 回读校验阶段**：官方 `main.py` 的 `check_slot_a()` 允许 `slot-successful:a == 'no'`（只要 `retries > 0`），不要在自定义封装脚本中死卡 `slot-successful:a == 'yes'`，否则会在刚刷完 `boot_a` 准备做 RAM 全量 SHA-256 回读时误报错。
   - 正确做法：使用 RAM `installer.img` 回读并确认以下四项 100% 通过后，再记录 `flash-boot:boot_a`：
     - `sha256sum /dev/disk/by-partlabel/boot_a` 与 `verified_boot_sha256`（即 `boot-target.img`）完全一致；
     - 只读挂载 `macos_esp` 核验 `EFI/UniXNU/unixnu.toml` SHA-256 与正式包一致且不含 `piano-reset-after`；
     - `sgdisk --verify /dev/sda` 为 `No problems found`；
     - `installer-device check-default-boot` 为 `SDAM_B64=AAAAAAAAAAA=`。
2. **首次双系统验收阶段**：务必在 UniXNU 菜单中**启动一次 Android A**！进入安卓桌面后系统会自动将 `slot-successful:a` 重新置回 `yes`，避免只重启 macOS 把 7 次重试计数耗尽。

---

## 5. 实用小坑：小米平板 8 Pro 实体键进 Fastboot 防死循环技巧

在安卓界面如果一直死按「电源 + 音量下」30 秒不松手，小米平板每 ~10 秒会反复触发强制硬重启循环，松手后只会重新进安卓。

**稳进 Fastboot 的正确姿势**：
1. 先在系统里按一下音量键，**确认横竖屏下哪一端是真正的「音量减（音量下）」**。
2. 在安卓里长按电源键选择**彻底关机**，等完全黑屏 5 秒。
3. 关机状态下，**先按住「音量下」不松，再按住「电源键」**；**一看到屏幕亮起或震动，立刻松开「电源键」，手只继续死按着「音量下」不松**，几秒内必出 `FASTBOOT`。
4. 如果已经在安卓桌面里，开启「开发者选项 → USB 调试」后直接从电脑跑 `adb reboot bootloader` 是最省心的零失误方案。
