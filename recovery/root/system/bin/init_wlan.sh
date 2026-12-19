#!/system/bin/sh

MODDIR=/tmp/vendor/lib/modules
SYSDLKM=/system_dlkm/lib/modules
CTRL_DIR=/tmp/recovery/sockets
WPA_CONF=/tmp/recovery/wpa_supplicant.conf
WPA_SUPP=/system/bin/wpa_supplicant_recovery
# /persist 不参与 FBE 加密,进 recovery 即可读写,
# 不依赖 /data 解密,设不设锁屏密码行为一致
PERSIST_DIR=/persist/twrp
PERSIST_CONF=$PERSIST_DIR/wpa_supplicant.conf
OLD_CONF=/data/media/0/TWRP/wpa_supplicant.conf
LOG=/tmp/recovery/init_wlan.log
LD_LIBRARY_PATH=/vendor/lib64:/system/lib64
export LD_LIBRARY_PATH

# Create log/ctrl dirs before loading modules: insmod stderr goes to $LOG,
# and a failed redirection would skip the insmod entirely.
mkdir -p /tmp/recovery "$CTRL_DIR" "$PERSIST_DIR"
chmod 0775 /tmp/recovery
chmod 0777 "$CTRL_DIR"

log() {
    echo "$(date '+%H:%M:%S' 2>/dev/null || echo '?') $1" >> "$LOG"
}

load_module() {
    [ -f "$1" ] || return 0
    insmod "$1" 2>/dev/null || true
}

# 直接挂分区,不走 `twrp mount` CLI:ORS 命令要经 GUI 主循环处理,
# 设了锁屏密码后 decrypt 页阶段上一条命令收尾重建管道时会丢掉下一条
# 命令(CLI 写进旧管道后无读者),把整个脚本死锁在 twrp mount 上。
SLOT=$(getprop ro.boot.slot_suffix)
mount_part() {
    grep -q " /$1 " /proc/mounts && return 0
    blk=$(readlink -f "/dev/block/mapper/$1$SLOT" 2>/dev/null)
    [ -b "$blk" ] || return 1
    mkdir -p "/$1"
    mount -t erofs -o ro "$blk" "/$1" 2>/dev/null || \
        mount -t ext4 -o ro "$blk" "/$1" 2>/dev/null
}
mount_part vendor
mount_part system_dlkm
# /persist 已由 init.recovery.qcom.rc 在 on fs 挂载(rw),这里只兜底
grep -q " /persist " /proc/mounts || \
    mount -t ext4 /dev/block/bootdevice/by-name/persist /persist 2>/dev/null || true

# 旧版主题 zip 存放在 /persist(可占满分区导致 WiFi 配置保存失败),
# 迁移为 /sdcard 的 zip + /persist 的标记文件,释放空间
if [ -f /persist/TWRP/theme/ui.zip ]; then
    echo keqing.zip > /persist/TWRP/active_theme
    mkdir -p /sdcard/TWRP/theme 2>/dev/null && \
        mv /persist/TWRP/theme/ui.zip /sdcard/TWRP/theme/ui.zip 2>/dev/null
    rm -rf /persist/TWRP/theme
    log "migrated legacy theme zip out of /persist"
fi

load_module "$SYSDLKM/rfkill.ko"
load_module "$MODDIR/smem-mailbox.ko"
load_module "$MODDIR/cnss_prealloc.ko"
load_module "$MODDIR/wlan_firmware_service.ko"
load_module "$MODDIR/cnss_utils.ko"
load_module "$MODDIR/cnss_nl.ko"
load_module "$MODDIR/cnss_plat_ipc_qmi_svc.ko"
load_module "$MODDIR/qcom_ramdump.ko"
load_module "$MODDIR/qcom_va_minidump.ko"
load_module "$MODDIR/gsim.ko"
load_module "$MODDIR/rmnet_mem.ko"
load_module "$MODDIR/wcd_usbss_i2c.ko"
load_module "$MODDIR/repeater.ko"
load_module "$MODDIR/redriver.ko"
load_module "$MODDIR/dwc3-msm.ko"
load_module "$MODDIR/usb_f_gsi.ko"
load_module "$MODDIR/ipam.ko"
load_module "$MODDIR/cfg80211.ko"
load_module "$MODDIR/mhi.ko"
load_module "$MODDIR/pcie-pdc.ko"
load_module "$MODDIR/pci-msm-drv.ko"
load_module "$MODDIR/cnss2.ko"
for wlan_mod in "$MODDIR"/qca_cld3_*.ko; do
    [ -f "$wlan_mod" ] || continue
    if ! insmod "$wlan_mod" 2>>"$LOG"; then
        log "insmod $(basename "$wlan_mod") failed"
    fi
done

if ! pidof cnss-daemon >/dev/null 2>&1; then
    /vendor/bin/cnss-daemon >/dev/null 2>&1 &
fi

sleep 1
[ -e /sys/kernel/cnss/fs_ready ] && echo 1 > /sys/kernel/cnss/fs_ready 2>/dev/null || true

for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do
    if ifconfig wlan0 >/dev/null 2>&1; then
        ifconfig wlan0 up >/dev/null 2>&1 || true
        if ifconfig wlan0 2>/dev/null | grep -q "UP"; then
            break
        fi
    fi
    sleep 1
done

# 恢复上次保存的 Wi-Fi 配置(记住密码 + 开机自动连接)。
# 只接受真正包含 network 块的配置,空模板(只有头部三行)一律忽略,
# 避免历史上的空模板被恢复回来继续自我循环。
restore_config() {
    if [ -f "$PERSIST_CONF" ] && grep -q "^network=" "$PERSIST_CONF" 2>/dev/null; then
        cp "$PERSIST_CONF" "$WPA_CONF"
        log "restored saved wifi config from $PERSIST_CONF"
        return 0
    fi
    # 兜底:从旧位置 /data/media/0/TWRP 迁移(若已解密且配置有效)
    if [ -f "$OLD_CONF" ] && grep -q "^network=" "$OLD_CONF" 2>/dev/null; then
        cp "$OLD_CONF" "$WPA_CONF"
        cp "$OLD_CONF" "$PERSIST_CONF"
        log "migrated wifi config from $OLD_CONF to $PERSIST_CONF"
        return 0
    fi
    return 1
}

if ! restore_config; then
    log "no saved wifi config found"
fi

if [ ! -s "$WPA_CONF" ]; then
    cat > "$WPA_CONF" <<EOF
ctrl_interface=$CTRL_DIR
update_config=1
ap_scan=1
EOF
fi
chmod 0600 "$WPA_CONF"
# supplicant 启动后切到 wifi(1010) 再读配置,运行副本须归 wifi
chown 1010:1010 "$WPA_CONF"
[ ! -f "$PERSIST_CONF" ] || chmod 0600 "$PERSIST_CONF"

# 后台看守:wpa_supplicant 自动连上保存的 Wi-Fi 后再跑 DHCP。
# dhcpcd 封装的是 toybox dhcp(-n 前台 -q 拿到租约即退),没有等待
# carrier 的能力,必须在关联(wpa_state=COMPLETED)之后调用,否则
# DISCOVER 发在空链路上,超时后直接退出,开机自动连永远拿不到 IP。
(
    for _ in $(seq 1 90); do
        if /system/bin/wpa_cli -i wlan0 -p "$CTRL_DIR" status 2>/dev/null | grep -q "wpa_state=COMPLETED"; then
            if ! ifconfig wlan0 2>/dev/null | grep -q "inet addr"; then
                /system/bin/dhcpcd wlan0 >/dev/null 2>&1 || true
                log "dhcp watchdog: got ip $(ifconfig wlan0 2>/dev/null | sed -n 's/.*inet addr:\([^ ]*\).*/\1/p')"
            fi
            break
        fi
        sleep 2
    done
) &

# 后台看守:用户进 recovery 后才输锁屏密码解密 /data 时,
# 旧位置的有效配置此时才可见,补做迁移并 reconfigure 触发自动重连
(
    for _ in $(seq 1 60); do
        if [ -f "$OLD_CONF" ] && grep -q "^network=" "$OLD_CONF" 2>/dev/null; then
            if ! grep -q "^network=" "$WPA_CONF" 2>/dev/null; then
                cp "$OLD_CONF" "$WPA_CONF"
                cp "$OLD_CONF" "$PERSIST_CONF"
                chmod 0600 "$WPA_CONF" "$PERSIST_CONF"
                chown 1010:1010 "$WPA_CONF"
                if [ -x /system/bin/wpa_cli_recovery ]; then
                    /system/bin/wpa_cli_recovery -i wlan0 -p "$CTRL_DIR" reconfigure >/dev/null 2>&1 || true
                fi
                log "watchdog: migrated config after late /data decrypt, reconfigure sent"
            fi
            break
        fi
        sleep 2
    done
) &

if ! pidof wpa_supplicant_recovery >/dev/null 2>&1 && [ -x "$WPA_SUPP" ]; then
    exec "$WPA_SUPP" -iwlan0 -Dnl80211 -c"$WPA_CONF" -O"$CTRL_DIR"
fi
