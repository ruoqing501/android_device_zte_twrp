#!/system/bin/sh
STAGE=/sdcard/ota_apply_stage
DRY=""
SKIP=""
SKIPV=""
SKIPF=""
TARGET=""
while [ $# -gt 0 ]; do
	case "$1" in
		-d) DRY="--dry-run"; shift ;;
		--skip) SKIP="$2"; shift 2 ;;
		--skip-verify) SKIPV="$2"; shift 2 ;;
		--skip-flash) SKIPF="$2"; shift 2 ;;
		--target-slot) TARGET="$2"; shift 2 ;;
		--active-slot) ACT="$2"; shift 2 ;;
		*) SRC="$1"; shift ;;
	esac
done

if [ -z "$SRC" ]; then
	echo "错误:未指定 OTA 包"
	exit 1
fi

case "$SRC" in
	http://*|https://*)
		echo "下载 OTA 包..."
		mkdir -p /sdcard/Download
		F=$(basename "${SRC%%\?*}")
		nxdl "$SRC" "/sdcard/Download/$F" || { echo "下载失败"; exit 1; }
		SRC="/sdcard/Download/$F"
		;;
esac

if [ ! -f "$SRC" ]; then
	echo "错误:文件不存在:$SRC"
	exit 1
fi

PAYLOAD="$SRC"
TMP=""

if 7zr l "$SRC" 2>/dev/null | grep -q 'payload\.bin'; then
	META=$(7zr x -so "$SRC" META-INF/com/android/metadata 2>/dev/null)
	echo "$META" | grep -E '^(pre|post)-build' || true
	case "$META" in
		*ota-type=AB*) ;;
		*) echo "警告:未确认 ota-type=AB" ;;
	esac
	mkdir -p "$STAGE"
	TMP="$STAGE/payload.bin"
	echo "解出 payload.bin ..."
	7zr x -so "$SRC" payload.bin 2>/dev/null > "$TMP"
	if [ ! -s "$TMP" ]; then
		echo "错误:payload.bin 提取失败"
		rm -f "$TMP"
		exit 1
	fi
	PAYLOAD="$TMP"
fi

ota_apply $DRY ${SKIP:+--skip "$SKIP"} ${SKIPV:+--skip-verify "$SKIPV"} \
	${SKIPF:+--skip-flash "$SKIPF"} ${TARGET:+--target-slot "$TARGET"} \
	${ACT:+--active-slot "$ACT"} \
	--payload "$PAYLOAD" --staging "$STAGE"
RC=$?

[ -n "$TMP" ] && rm -f "$TMP"
if [ $RC -eq 3 ]; then
	echo "警告:个别不影响引导的分区未写入(见上方日志),其余已完成"
	exit 0
fi
if [ $RC -eq 4 ]; then
	echo "错误:引导关键分区未写入,目标槽不可引导,请勿切换槽位"
	exit 1
fi
[ $RC -eq 0 ] && [ -z "$DRY" ] && echo "刷入完成,切换到新槽位并重启后生效"
exit $RC
