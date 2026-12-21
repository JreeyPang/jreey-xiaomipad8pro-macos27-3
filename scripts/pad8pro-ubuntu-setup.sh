#!/usr/bin/env bash
# 小米平板 8 Pro (piano) WSL2 Ubuntu 24.04 编译环境初始化脚本
set -euo pipefail

echo "============================================================"
echo " 小米平板 8 Pro (piano) WSL2 Ubuntu 24.04 编译环境初始化脚本"
echo "============================================================"

# 1. Host sanity checks
echo ""
echo "[1/6] 检查 WSL2 硬件资源与虚拟化..."
CPUS="$(nproc)"
echo "  CPU 逻辑核数: ${CPUS}"
if [ "${CPUS}" -lt 8 ]; then
  echo "  [警告] CPU 核数小于 8，Docker 容器可能拒绝启动，请检查 C:\\Users\\<用户名>\\.wslconfig 并执行 wsl --shutdown。"
fi

free -h | sed 's/^/  /'

if [ -e /dev/kvm ]; then
  echo "  /dev/kvm: 存在 ($(ls -l /dev/kvm))"
else
  echo "  [警告] 未检测到 /dev/kvm！请确认 .wslconfig 中已设置 nestedVirtualization=true 并执行过 wsl --shutdown。"
fi

HOME_FREE_GB="$(df -BG "$HOME" | awk 'NR==2 {gsub(/G/,"",$4); print $4}')"
echo "  当前 Linux 根目录 ($HOME) 剩余空间: ${HOME_FREE_GB} GiB"

# 2. Ensure systemd=true in /etc/wsl.conf
echo ""
echo "[2/6] 检查 /etc/wsl.conf 的 systemd 配置..."
NEED_WSL_RESTART=0
if [ ! -f /etc/wsl.conf ] || ! grep -qE '^\s*systemd\s*=\s*true' /etc/wsl.conf; then
  echo "  正在写入 systemd=true 到 /etc/wsl.conf ..."
  sudo tee -a /etc/wsl.conf >/dev/null <<'EOF'

[boot]
systemd=true
EOF
  NEED_WSL_RESTART=1
else
  echo "  systemd=true 已配置。"
fi

# 3. Install required packages from counhopig/xiaomipad-8pro-macos-linux docs/BUILD.md
echo ""
echo "[3/6] 安装编译与打包依赖（Ubuntu 24.04）..."
sudo apt-get update
sudo apt-get install -y \
  git patch tar cpio dpkg make gcc gcc-13 \
  busybox-static qemu-system-x86 mtools libelf1t64 \
  python3-cryptography liblzfse1 docker.io fastboot adb \
  erofs-utils pigz

# 4. Configure groups and Docker daemon
echo ""
echo "[4/6] 配置 docker / kvm 用户组与服务..."
sudo usermod -aG docker,kvm "$USER"
if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  sudo systemctl enable --now docker
else
  echo "  [提示] 当前会话尚未由 systemd 启动，重启 WSL (wsl --shutdown) 后 docker 服务将自动启动。"
  NEED_WSL_RESTART=1
fi

# 5. Prepare workspace in native Linux ext4 filesystem (NOT /mnt/*)
echo ""
echo "[5/6] 准备本地 ext4 工作目录并拉取 8 Pro 上游仓库..."
WORKDIR="$HOME/piano-macos"
REPO_DIR="$WORKDIR/xiaomipad-8pro-macos-linux"
mkdir -p "$WORKDIR/inputs/piano-firmware" "$WORKDIR/out-piano"

git config --global http.version HTTP/1.1
git config --global http.postBuffer 524288000

if [ -d "$REPO_DIR/.git" ]; then
  echo "  仓库已存在：$REPO_DIR，跳过克隆。"
else
  echo "  克隆 https://github.com/counhopig/xiaomipad-8pro-macos-linux.git ..."
  git clone https://github.com/counhopig/xiaomipad-8pro-macos-linux.git "$REPO_DIR"
fi

if [ -f "$REPO_DIR/tools/installer/70-piano-macos-installer.rules" ]; then
  sudo cp "$REPO_DIR/tools/installer/70-piano-macos-installer.rules" /etc/udev/rules.d/
  if command -v udevadm >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    sudo udevadm control --reload-rules || true
    sudo udevadm trigger || true
  fi
  echo "  已安装 USB 串口 udev 规则。"
fi

# 6. Configure PIANO_BUILD_JOBS=4 for 16GB RAM host safety
echo ""
echo "[6/6] 为 16 GB 内存主机配置默认 PIANO_BUILD_JOBS=4 ..."
if ! grep -q 'PIANO_BUILD_JOBS=' "$HOME/.bashrc" 2>/dev/null; then
  cat >> "$HOME/.bashrc" <<'EOF'

# Xiaomi Pad 8 Pro (piano) build concurrency cap for 16GB RAM host
export PIANO_BUILD_JOBS=4
EOF
  echo "  已写入 ~/.bashrc。"
else
  echo "  ~/.bashrc 中已有 PIANO_BUILD_JOBS 配置，跳过。"
fi

echo ""
echo "============================================================"
echo " Ubuntu 24.04 环境初始化完成！"
echo " 仓库路径: $REPO_DIR"
echo " 输入目录: $WORKDIR/inputs"
echo " 输出目录: $WORKDIR/out-piano"
echo ""
echo " [重要] WSL2 下请记得给仓库应用 patches/wsl2-preflight-seccomp.patch。"
if [ "$NEED_WSL_RESTART" -eq 1 ]; then
  echo " [重要] 请先在 Windows PowerShell 运行：wsl --shutdown"
  echo "        然后重新打开 Ubuntu 24.04，让 systemd 与 docker/kvm 组生效。"
else
  echo " [重要] 请关闭并重开一次 Ubuntu 24.04（或运行 newgrp docker），让用户组权限生效。"
fi
echo ""
echo " 权限生效后可先运行以下命令自检："
echo "   docker run --rm hello-world && ls -l /dev/kvm && echo \"PIANO_BUILD_JOBS=\$PIANO_BUILD_JOBS\""
echo "============================================================"
