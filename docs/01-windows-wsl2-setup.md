# 01 — Windows 11（16 GB 内存）+ WSL2 Ubuntu 24.04 环境搭建

上游 `counhopig/xiaomipad-8pro-macos-linux` 官方要求 x86_64 Linux 宿主机（8 核、14 GB+ 内存、KVM 虚拟化、Docker）。如果手头只有 **16 GB 内存的 Windows 11 电脑**，通过 **WSL2 Ubuntu 24.04 + 嵌套虚拟化（`/dev/kvm`）+ 外置大 Swap** 可以完整跑通全套构建（含 22 GiB 完整双系统 bundle）。

> [!NOTE]
> 为什么不建议在低配 Mac（如 6 核 / 8 GB 内存机型）或纯 macOS 宿主机上构建？
> 1. 上游 `volumes` / `desktop` / `bundle` 阶段依赖 Linux 容器、QEMU/KVM 与 EROFS/APFS 宿主机工具链，纯 macOS 宿主机无法直接跑通完整 bundle 打包。
> 2. 编译需要至少 8 个逻辑核和充裕内存 + Swap，8 GB 内存机型无法满足容器预检。

---

## 1. Windows 侧配置（`.wslconfig` 与工具）

在 `C:\Users\<你的用户名>\.wslconfig` 写入以下配置（如果 D 盘空间充裕，强烈建议把 Swap 放到 D 盘减轻 C 盘压力）：

```ini
[wsl2]
nestedVirtualization=true
processors=12
memory=10GB
swap=16GB
swapFile=D:\\wsl-swap.vhdx
```

- **为什么是 `10GB` 而不是 `14GB`？** 在 16 GB 物理内存的 Windows 宿主上，给 WSL2 分配 `10GB` 物理内存 + `16GB` NVMe Swap，再配合 `PIANO_BUILD_JOBS=4`，既不会把 Windows 宿主机卡死，也能稳定通过上游全部链接与打包阶段（实测全量构建耗时约 1 小时 03 分）。
- 也可以直接运行本仓库的 [scripts/pad8pro-win-setup.ps1](../scripts/pad8pro-win-setup.ps1) 一键安装：
  - `Google.PlatformTools`（Windows 原生 `adb` 与 `fastboot`）
  - `dorssel.usbipd-win`（可选，USB 转发工具）
  - WSL2 `Ubuntu-24.04`（并尝试开启稀疏模式 `sparse`）

---

## 2. Ubuntu 24.04 内初始化依赖

从开始菜单启动 Ubuntu 24.04，设置好 Linux 用户名后，运行 [scripts/pad8pro-ubuntu-setup.sh](../scripts/pad8pro-ubuntu-setup.sh)，它会自动完成：

1. 开启 `/etc/wsl.conf` 的 `[boot] systemd=true`（Docker 守护进程需要 systemd）。
2. 安装上游 `docs/BUILD.md` 所需的全部 Ubuntu 24.04 依赖包（另推荐补装 `erofs-utils`、`pigz`）：
   ```bash
   sudo apt-get install -y \
     git patch tar cpio dpkg make gcc gcc-13 \
     busybox-static qemu-system-x86 mtools libelf1t64 \
     python3-cryptography liblzfse1 docker.io fastboot adb erofs-utils pigz
   ```
3. 将当前用户加入 `docker` 和 `kvm` 组，在 `~/.bashrc` 中写入 `export PIANO_BUILD_JOBS=4`。
4. 在 **Linux 原生 ext4 文件系统**（`~/piano-macos/`）下建立工作目录并克隆 `counhopig/xiaomipad-8pro-macos-linux`。
   - **切记不要把代码、输入或构建输出放在 `/mnt/c/` 或 `/mnt/d/` 下！** WSL2 的 9P 跨盘 I/O 极慢且不支持完整 POSIX 权限/软链接，会导致构建失败或耗时翻倍。

配置完后在 Windows PowerShell 执行 `wsl --shutdown`，再重新打开 Ubuntu，运行以下命令确认基础环境正常：

```bash
ls -l /dev/kvm
docker run --rm hello-world
echo "PIANO_BUILD_JOBS=$PIANO_BUILD_JOBS"
```

---

## 3. 必踩坑与修复清单

### 坑 1：Docker 代理配置千万不要写进 `~/.docker/config.json`
- **现象**：如果你在 Windows 上开了代理（例如 `http://127.0.0.1:17890`），直接把代理写进 `~/.docker/config.json` 后，Docker 会把 `http_proxy=http://127.0.0.1:17890` 自动注入到每一个默认 bridge 网络容器内——容器里的 `127.0.0.1` 是容器自己而不是宿主机，会导致容器内 `apt-get` 全部失败！
- **正确做法**：
  1. 确保 `~/.docker/config.json` 里**没有** `proxies` 字段。
  2. 只给 `dockerd` 守护进程配 systemd drop-in（用于拉取基础镜像）：
     ```bash
     sudo mkdir -p /etc/systemd/system/docker.service.d
     sudo tee /etc/systemd/system/docker.service.d/http-proxy.conf >/dev/null <<'EOF'
     [Service]
     Environment="HTTP_PROXY=http://127.0.0.1:17890"
     Environment="HTTPS_PROXY=http://127.0.0.1:17890"
     Environment="NO_PROXY=localhost,127.0.0.1"
     EOF
     sudo systemctl daemon-reload
     sudo systemctl restart docker
     ```
  3. 仅在构建编译镜像需要联网时，显式使用 `--network=host` 并传入 `--build-arg http_proxy=... --build-arg https_proxy=...`。

### 坑 2：WSL2 `systemd` 导致 `tools/build-support/preflight.py` 报 `seccomp=unconfined did not take effect`
- **根因**：在启用了 `systemd=true` 的 WSL2 中，宿主机 PID 1 本身携带了 1 个继承下来的 seccomp filter（`/proc/self/status` 显示 `Seccomp: 2`、`Seccomp_filters: 1`）。即使 Docker 正确执行了 `--security-opt seccomp=unconfined`（没有额外叠加 filter），容器内依然继承了宿主的 1 个 filter（`Seccomp: 2, Seccomp_filters: 1`；而默认未关闭 seccomp 时是 `Seccomp_filters: 2`）。
- **修复**：对上游仓库应用本仓库的 [patches/wsl2-preflight-seccomp.patch](../patches/wsl2-preflight-seccomp.patch)，改为检查容器内 `Seccomp_filters <= 宿主机 Seccomp_filters` 即视为 unconfined 生效：
  ```bash
  cd ~/piano-macos/xiaomipad-8pro-macos-linux
  git apply /path/to/patches/wsl2-preflight-seccomp.patch
  ```

### 坑 3：Git 拉取与大文件下载 `GnuTLS recv error (-9)` 中途断连
- **修复**：
  ```bash
  git config --global http.version HTTP/1.1
  git config --global http.postBuffer 524288000
  ```
  下载大包（如 `CLTools`、`debs_*.zip`、`piano-ubuntu-*-boot.zip`）时使用 `curl --http1.1 -C - -L` 配合断点续传，并把所有上游源码提前缓存到 `~/piano-macos/inputs/git/`。

### 坑 4：USB 连接方式（Windows 桥接 vs `usbipd`）
- 如果 Windows 安装了火绒安全软件，其 USB 过滤驱动 `hrdevmon` 会导致 `usbipd bind` 提示必须加 `--force`；并且平板在 Fastboot（`18d1:d00d`）、RAM 维护环境 ACM（`1d6b:0104`）、macOS 调试串口（`1209:0001`）之间频繁切换时，`usbipd` 的 BUSID/重新挂载很容易掉线。
- **更稳的实战方案**：**不要用 `usbipd` 把 USB 转发进 WSL2**，保持 USB 由 Windows 独占，在 WSL2 中直接调用 Windows 侧的 `fastboot.exe`，串口通信通过 Windows 侧 Python + `pyserial` 桥接执行。这样可以彻底杜绝 USB 枚举切换时的掉线问题。

### 坑 5：从 Windows PowerShell 5.1 调用 WSL Bash 时的转义与 BOM 问题
- PowerShell 5.1 直接传含 `$()` 的双引号 bash 命令容易被二次转义，写文件还容易带 UTF-8 BOM。
- 推荐做法：要么直接在 Ubuntu 24.04 终端内操作；若必须从 PowerShell 5.1 调 WSL，统一把 LF 换行的脚本做 base64 编码再喂给 `wsl -- bash -c "echo $b64 | base64 -d | bash"`，调 `fastboot.exe` / `adb.exe` 用 `cmd /c "fastboot ... 2>&1"` 避免 stderr 被 PowerShell 当成终止异常。
