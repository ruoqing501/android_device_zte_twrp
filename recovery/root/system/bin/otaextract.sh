#!/system/bin/sh
# otaextract.sh -n [-p "boot,init_boot"] [-o /sdcard/Download] <src>
# 分区提取统一入口(TWRP 扩展页 otarip 动作调用):
#   1) src 是 http(s) 直链,或包内有 payload.bin(真 OTA 包) → 转 otaripper
#   2) 本地 zip 无 payload.bin(线刷包,Firmware/*.img) → 7zr 直接抽取镜像
# 留空 -p = 提取包内全部 .img(线刷包) / 全部分区(payload 包)
PARTS=""
OUT="/sdcard/Download"
PASSTHRU=""
while [ $# -gt 0 ]; do
	case "$1" in
		-p) PARTS="$2"; shift 2 ;;
		-o) OUT="$2"; shift 2 ;;
		-n) PASSTHRU="$PASSTHRU -n"; shift ;;
		*) SRC="$1"; shift ;;
	esac
done

if [ -z "$SRC" ]; then
	echo "错误:未指定 OTA 包或地址"
	exit 1
fi

# 直链一律交给 otaripper(支持流式)
case "$SRC" in
	http://*|https://*)
		exec otaripper $PASSTHRU ${PARTS:+-p "$PARTS"} -o "$OUT" "$SRC"
		;;
esac

if [ ! -f "$SRC" ]; then
	echo "错误:文件不存在:$SRC"
	exit 1
fi

# 包内有 payload.bin → 真 OTA 包,交 otaripper
if 7zr l "$SRC" 2>/dev/null | grep -q 'payload\.bin'; then
	exec otaripper $PASSTHRU ${PARTS:+-p "$PARTS"} -o "$OUT" "$SRC"
fi

# ===== 线刷包:7zr 直接抽取 .img =====
echo "未检测到 payload.bin,按线刷包直接提取镜像..."

# 列出包内全部 .img 条目(7zr l 输出最后一列是路径)
LIST=$(7zr l "$SRC" 2>/dev/null | awk '/\.img$/{print $NF}')
if [ -z "$LIST" ]; then
	echo "错误:包内未找到任何 .img 镜像,无法识别的包结构"
	exit 1
fi

ENTRIES=""
if [ -n "$PARTS" ]; then
	FAIL=0
	for p in $(echo "$PARTS" | tr ',' ' '); do
		e=$(echo "$LIST" | grep -E "(^|/)${p}\.img$" | head -n1)
		if [ -z "$e" ]; then
			echo "警告:包内未找到分区 $p 的镜像"
			FAIL=1
		else
			ENTRIES="$ENTRIES$e
"
		fi
	done
else
	ENTRIES="$LIST
"
fi

DEST="$OUT/extracted_$(basename "${SRC%.*}")"
mkdir -p "$DEST" || { echo "错误:无法创建 $DEST"; exit 1; }

RC=${FAIL:-0}
printf '%s' "$ENTRIES" | while IFS= read -r e; do
	[ -z "$e" ] && continue
	name="${e##*/}"
	echo "提取 $e -> $DEST/$name"
	if ! 7zr x -so "$SRC" "$e" 2>/dev/null > "$DEST/$name" || [ ! -s "$DEST/$name" ]; then
		echo "提取失败:$e"
		rm -f "$DEST/$name"
		exit 1
	fi
done
[ $? -ne 0 ] && RC=1

if [ $RC -eq 0 ]; then
	echo ""
	echo "提取完成,镜像在 $DEST"
else
	echo ""
	echo "部分提取失败(rc=$RC)"
fi
exit $RC
