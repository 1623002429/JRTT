#!/data/data/com.termux/files/usr/bin/bash
# ============================================================
#  头条发布助手 · 环境一键安装（在线版，替代 termux_pkgs.tar.gz）
#  用法：手机 Termux 里执行
#     curl -sL https://raw.githubusercontent.com/1623002429/JRTT/refs/heads/main/install.sh | bash
# ============================================================

# 脚本和 APK 的下载地址（改成你自己的 GitHub 地址即可）
SCRIPT_URL="https://raw.githubusercontent.com/1623002429/JRTT/refs/heads/main/fake_server.py"
# APK_URL 留空则不下载 APK；填上发布助手 APK 的直链则自动下载到“下载”目录
APK_URL=""

echo "############################################################"
echo "#          头条发布助手 环境一键安装                        #"
echo "############################################################"

# 国内网络慢可先换镜像：termux-change-repo 选清华/中科大
echo ""
echo "[1/4] 更新软件源并安装 Python（第一次较慢，耐心等）..."
pkg update -y
pkg install -y python python-pip

echo ""
echo "[2/4] 安装 websockets ..."
pip install --upgrade websockets

echo ""
echo "[3/4] 下载服务器脚本 fake_server.py ..."
mkdir -p "$HOME/termux_pkgs"
curl -L --retry 3 -o "$HOME/termux_pkgs/fake_server.py" "$SCRIPT_URL"

echo ""
echo "[4/4] 生成一键启动命令 f ..."
cat > "$PREFIX/bin/f" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
exec python "$HOME/termux_pkgs/fake_server.py" "$@"
EOF
chmod +x "$PREFIX/bin/f"

# 可选：下载发布助手 APK 到“下载”目录（方便你直接点安装）
if [ -n "$APK_URL" ]; then
  echo ""
  echo "[附加] 下载发布助手 APK 到 下载 目录 ..."
  termux-setup-storage
  curl -L --retry 3 -o "/sdcard/Download/AI头条.apk" "$APK_URL"
  echo "      已下载到 下载/AI头条.apk，去文件管理点一下安装即可"
fi

echo ""
echo "------------------------------------------------------------"
python -c "import websockets" 2>/dev/null && echo "  ✅ 环境检测通过"
echo "  安装完成！以后打开 Termux 敲  f  回车 启动服务器"
echo "  （看到 [*] v7.1 pure-phone on 0.0.0.0:32662 即成功）"
echo "------------------------------------------------------------"
