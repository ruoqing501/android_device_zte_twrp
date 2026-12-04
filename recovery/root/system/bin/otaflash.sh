#!/system/bin/sh
STAGE=/sdcard/ota_apply_stage
DRY=""
SKIP=""
SKIPV=""
SKIPF=""
TARGET=""
ACT=""
EXPECTED=""
TRUSTED_KEY=""
TMP=""
DL_PART=""
cleanup() {
	[ -n "$DL_PART" ] && rm -f "$DL_PART"
	[ -n "$TMP" ] && rm -f "$TMP"
}
trap cleanup EXIT
while [ $# -gt 0 ]; do
	case "$1" in
		--skip|--skip-verify|--skip-flash|--target-slot|--active-slot|--expected-sha256|--trusted-key)
			[ $# -ge 2 ] || { echo "错误:$1 缺少参数"; exit 2; }
			;;
	esac
	case "$1" in
		-d) DRY="--dry-run"; shift ;;
		--skip) SKIP="$2"; shift 2 ;;
		--skip-verify) SKIPV="$2"; shift 2 ;;
		--skip-flash) SKIPF="$2"; shift 2 ;;
		--target-slot) TARGET="$2"; shift 2 ;;
		--active-slot) ACT="$2"; shift 2 ;;
		--expected-sha256) EXPECTED="$2"; shift 2 ;;
		--trusted-key) TRUSTED_KEY="$2"; shift 2 ;;
		-*) echo "错误:未知选项 $1"; exit 2 ;;
		*) [ -z "$SRC" ] || { echo "错误:只能指定一个 OTA 包"; exit 2; }; SRC="$1"; shift ;;
	esac
done

EXPECTED=$(printf '%s' "$EXPECTED" | tr 'A-F' 'a-f')
if [ -n "$EXPECTED" ]; then
	case "$EXPECTED" in
		*[!0-9a-f]*) echo "错误:SHA-256 格式不正确"; exit 2 ;;
	esac
	[ ${#EXPECTED} -eq 64 ] || { echo "错误:SHA-256 必须为 64 位十六进制"; exit 2; }
fi

if [ -z "$SRC" ]; then
	echo "错误:未指定 OTA 包"
	exit 1
fi

case "$SRC" in
	http://*)
		[ "${NXDL_ALLOW_INSECURE_HTTP:-}" = 1 ] || { echo "错误:默认仅允许 HTTPS 下载"; exit 1; }
		;;
esac
case "$SRC" in
	http://*|https://*)
		echo "下载 OTA 包..."
		mkdir -p /sdcard/Download
		F=$(basename "${SRC%%\?*}")
		[ -n "$F" ] && [ "$F" != "." ] && [ "$F" != ".." ] || { echo "错误:下载地址缺少文件名"; exit 1; }
		DL_PART="/sdcard/Download/$F.part"
		rm -f "$DL_PART"
		nxdl "$SRC" "$DL_PART" || { echo "下载失败"; exit 1; }
		mv -f "$DL_PART" "/sdcard/Download/$F" || { echo "错误:无法保存 OTA 包"; exit 1; }
		DL_PART=""
		SRC="/sdcard/Download/$F"
		;;
esac

if [ ! -f "$SRC" ]; then
	echo "错误:文件不存在:$SRC"
	exit 1
fi

PAYLOAD_SUM=""
if [ -n "$EXPECTED" ]; then
	ACTUAL=$(sha256sum "$SRC" | awk '{print $1}')
	[ "$ACTUAL" = "$EXPECTED" ] || { echo "错误:OTA 包 SHA-256 不匹配，拒绝刷入"; exit 1; }
	echo "OTA 包 SHA-256 校验通过"
	PAYLOAD_SUM="$ACTUAL"
fi

PAYLOAD="$SRC"

if 7zr l "$SRC" 2>/dev/null | grep -q 'payload\.bin'; then
	META=$(7zr x -so "$SRC" META-INF/com/android/metadata 2>/dev/null)
	echo "$META" | grep -E '^(pre|post)-build' || true
	case "$META" in
		*ota-type=AB*) ;;
		*) echo "错误:未确认 ota-type=AB，拒绝刷入"; exit 1 ;;
	esac
	mkdir -p "$STAGE"
	TMP="$STAGE/payload.bin"
	echo "解出 payload.bin ..."
	if ! 7zr x -so "$SRC" payload.bin 2>/dev/null > "$TMP"; then
		echo "错误:payload.bin 提取命令失败"
		exit 1
	fi
	if [ ! -s "$TMP" ]; then
		echo "错误:payload.bin 提取失败"
		rm -f "$TMP"
		exit 1
	fi
	PAYLOAD="$TMP"
fi
if [ -n "$EXPECTED" ] && [ -n "$TMP" ]; then
	PAYLOAD_SUM=$(sha256sum "$PAYLOAD" | awk '{print $1}')
fi

ota_apply $DRY ${SKIP:+--skip "$SKIP"} ${SKIPV:+--skip-verify "$SKIPV"} \
	${SKIPF:+--skip-flash "$SKIPF"} ${TARGET:+--target-slot "$TARGET"} \
	${ACT:+--active-slot "$ACT"} ${PAYLOAD_SUM:+--expected-sha256 "$PAYLOAD_SUM"} \
	${TRUSTED_KEY:+--trusted-key "$TRUSTED_KEY"} \
	--payload "$PAYLOAD" --staging "$STAGE"
RC=$?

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
