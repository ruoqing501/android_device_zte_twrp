#!/system/bin/sh
# romdl.sh <url|预设名> - 下载 ROM 刷机包到内部存储(TWRP 扩展页用)
# 预设名: nx809j = RedMagic 11 Pro HyperOS; z80ultra = Z80 Ultra HyperOS
URL="$1"
DEST_DIR="/data/media/0/Download"

if [ -z "$URL" ]; then
	echo "错误:未设置下载地址,请先点 设置下载地址"
	exit 1
fi

case "$URL" in
	nx809j)
		URL="https://pan.whitisnot.me/d/139Cloud/Guest/Android/ZTE%20ROM/RedMagic%2011%20%E7%B3%BB%E5%88%97/HyperOS/NX809J_HyperOS_3.0.307.6_A16_7.21.zip?sign=K7dL9PGvIirbd1b0oKPyaB54-KQlK4ZA2euuWlLSwFs=:0"
		;;
	z80ultra)
		URL="https://pan.whitisnot.me/d/139Cloud/Guest/Android/ZTE%20ROM/Nubia%20Z80%20Ultra/HyperOS/NX741J_HyperOS_3.0.307.6_A16_7.21.zip?sign=54g3peMj1_5GmYNKKgn5OQwYDEY-JiY7ELNFc609bXo=:0"
		;;
	http://*|https://*) ;;
	*)
		echo "错误:地址必须以 http:// 或 https:// 开头"
		exit 1
		;;
esac

if [ ! -d /data/media/0 ]; then
	echo "错误:内部存储不可用(请先在解密页输入密码解密 data)"
	exit 1
fi

mkdir -p "$DEST_DIR"

# 从 URL 取文件名(去掉 query 参数)
FNAME="${URL%%\?*}"
FNAME="${FNAME##*/}"
[ -z "$FNAME" ] && FNAME="rom.zip"

echo "下载地址:$URL"
echo "保存位置:$DEST_DIR/$FNAME"
echo ""

nxdl "$URL" "$DEST_DIR/$FNAME"
RC=$?
echo ""
if [ $RC -ne 0 ]; then
	echo "下载失败(rc=$RC)"
	exit $RC
fi

# 7z 包自动解压到同名目录
case "$FNAME" in
	*.7z)
		echo "检测到 7z 压缩包,开始解压..."
		EXTRACT_DIR="$DEST_DIR/${FNAME%.7z}"
		mkdir -p "$EXTRACT_DIR"
		7zr x "$DEST_DIR/$FNAME" -o"$EXTRACT_DIR" -y
		if [ $? -ne 0 ]; then
			echo "解压失败"
			exit 1
		fi
		echo ""
		echo "解压完成:$EXTRACT_DIR"
		ls "$EXTRACT_DIR"
		echo ""
		echo "可到 安装 页面选择解压出的 zip 刷入"
		;;
	*)
		echo "下载完成,可到 安装 页面选择 $FNAME 刷入"
		;;
esac
exit 0
