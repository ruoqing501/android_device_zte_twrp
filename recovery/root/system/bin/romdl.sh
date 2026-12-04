#!/system/bin/sh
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
	nx741j|z80ultra)
		URL="https://pan.whitisnot.me/d/139Cloud/Guest/Android/ZTE%20ROM/Nubia%20Z80%20Ultra/HyperOS/NX741J_HyperOS_3.0.307.6_A16_7.28.zip?sign=tvsniJXAxWZrRhjfqJGkaV6rA76RimLwjQIrLBW9Br4=:0"
		;;
	https://*) ;;
	http://*)
		[ "${NXDL_ALLOW_INSECURE_HTTP:-}" = 1 ] || { echo "错误:默认仅允许 HTTPS 下载"; exit 1; }
		;;
	*)
		echo "错误:地址必须是 HTTPS 链接"
		exit 1
		;;
esac

if [ ! -d /data/media/0 ]; then
	echo "错误:内部存储不可用(请先在解密页输入密码解密 data)"
	exit 1
fi

mkdir -p "$DEST_DIR"

FNAME="${URL%%\?*}"
FNAME="${FNAME##*/}"
[ -z "$FNAME" ] && FNAME="rom.zip"

echo "下载地址:$URL"
echo "保存位置:$DEST_DIR/$FNAME"
echo ""

FINAL="$DEST_DIR/$FNAME"
PART="$FINAL.part"
rm -f "$PART"
trap 'rm -f "$PART" 2>/dev/null' EXIT

nxdl "$URL" "$PART"
RC=$?
echo ""
if [ $RC -ne 0 ]; then
	echo "下载失败(rc=$RC)"
	exit $RC
fi
if ! mv -f "$PART" "$FINAL"; then
	echo "错误:无法保存完整下载文件"
	exit 1
fi

echo "下载完成:$FINAL"
echo "ROMDL_FILE:$DEST_DIR/$FNAME"
exit 0
