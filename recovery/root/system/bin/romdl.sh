#!/system/bin/sh
# romdl.sh <url|预设名> - 下载 ROM 刷机包到内部存储(TWRP 扩展页用)
# 只负责下载保存,不做解压/刷机等任何后续操作
# 预设名: nx809j = RedMagic 11 Pro HyperOS; z80ultra = Z80 Ultra HyperOS
URL="$1"
DEST_DIR="/data/media/0/Download"

if [ -z "$URL" ]; then
	echo "错误:未设置下载地址,请先点 设置下载地址"
	exit 1
fi

case "$URL" in
	nx809j)
		URL="https://pan.whitisnot.me/d/139Cloud/Guest/Android/ZTE%20ROM/RedMagic%2011%20%E7%B3%BB%E5%88%97/HyperOS/NX809J_HyperOS_3.0.307.6_A16_7.28.zip?sign=k0aLheody_G2ihiIbMuw8hRntz4tTvY0i0uVlAoTwJc=:0"
		;;
	z80ultra)
		URL="https://pan.whitisnot.me/d/139Cloud/Guest/Android/ZTE%20ROM/Nubia%20Z80%20Ultra/HyperOS/NX741J_HyperOS_3.0.307.6_A16_7.28.zip?sign=tvsniJXAxWZrRhjfqJGkaV6rA76RimLwjQIrLBW9Br4=:0"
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

# 失败或被停止时删除不完整文件
OK=0
trap '[ "$OK" = 1 ] || rm -f "$DEST_DIR/$FNAME" 2>/dev/null' EXIT

nxdl "$URL" "$DEST_DIR/$FNAME"
RC=$?
echo ""
if [ $RC -ne 0 ]; then
	echo "下载失败(rc=$RC)"
	exit $RC
fi

OK=1
echo "下载完成:$DEST_DIR/$FNAME"
# 机器可读标记:GUI romdl 动作据此设置 tw_romdl_file,完成页出现"安装"按钮
echo "ROMDL_FILE:$DEST_DIR/$FNAME"
exit 0
