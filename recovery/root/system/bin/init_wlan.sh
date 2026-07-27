#!/system/bin/sh

# Module search dirs, in priority order. vendor is mounted at /vendor by
# `twrp mount vendor`; ko files may live in vendor, vendor_dlkm or
# system_dlkm depending on the firmware super layout. The ramdisk
# modules.load never includes wlan modules, so this script is the only
# loader for them.
CTRL_DIR=/tmp/recovery/sockets
WPA_CONF=/tmp/recovery/wpa_supplicant.conf
WPA_SUPP=/system/bin/wpa_supplicant_recovery
LOG=/tmp/recovery/init_wlan.log
LD_LIBRARY_PATH=/vendor/lib64:/system/lib64
export LD_LIBRARY_PATH

log() {
    echo "$(date '+%H:%M:%S') $*" >> "$LOG"
}

# insmod the first existing match for <name>.ko across all candidate dirs
load_module() {
    name="$1"
    for dir in /vendor/lib/modules /vendor_dlkm/lib/modules \
               /system_dlkm/lib/modules /tmp/vendor/lib/modules; do
        if [ -f "$dir/$name" ]; then
            if insmod "$dir/$name" 2>>"$LOG"; then
                log "loaded: $dir/$name"
            else
                log "FAILED: $dir/$name"
            fi
            return 0
        fi
    done
    log "skip (not found anywhere): $name"
}

: > "$LOG"

/system/bin/twrp mount vendor >/dev/null 2>&1 || true
/system/bin/twrp mount vendor_dlkm >/dev/null 2>&1 || true
/system/bin/twrp mount system_dlkm >/dev/null 2>&1 || true

log "vendor modules: $(ls /vendor/lib/modules 2>/dev/null | wc -l), vendor_dlkm: $(ls /vendor_dlkm/lib/modules 2>/dev/null | wc -l), system_dlkm: $(ls /system_dlkm/lib/modules 2>/dev/null | wc -l)"

load_module rfkill.ko
load_module smem-mailbox.ko
load_module cnss_prealloc.ko
load_module wlan_firmware_service.ko
load_module cnss_utils.ko
load_module cnss_nl.ko
load_module cnss_plat_ipc_qmi_svc.ko
load_module qcom_ramdump.ko
load_module qcom_va_minidump.ko
load_module gsim.ko
load_module rmnet_mem.ko
load_module wcd_usbss_i2c.ko
load_module repeater.ko
load_module redriver.ko
load_module dwc3-msm.ko
load_module usb_f_gsi.ko
load_module ipam.ko
load_module cfg80211.ko
load_module mhi.ko
load_module pcie-pdc.ko
load_module pci-msm-drv.ko
load_module cnss2.ko
load_module qca_cld3_peach_v2.ko

if ! pidof cnss-daemon >/dev/null 2>&1; then
    /vendor/bin/cnss-daemon >>"$LOG" 2>&1 &
    log "cnss-daemon started"
fi

sleep 1
[ -e /sys/kernel/cnss/fs_ready ] && echo 1 > /sys/kernel/cnss/fs_ready 2>/dev/null || true

for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do
    if ifconfig wlan0 >/dev/null 2>&1; then
        ifconfig wlan0 up >/dev/null 2>&1 || true
        if ifconfig wlan0 2>/dev/null | grep -q "UP"; then
            log "wlan0 is UP"
            break
        fi
    fi
    sleep 1
done

if ! ifconfig wlan0 >/dev/null 2>&1; then
    log "ERROR: wlan0 never appeared"
fi

mkdir -p /tmp/recovery "$CTRL_DIR"
chmod 0775 /tmp/recovery
chmod 0777 "$CTRL_DIR"

if [ ! -s "$WPA_CONF" ]; then
    cat > "$WPA_CONF" <<EOF
ctrl_interface=$CTRL_DIR
update_config=1
ap_scan=1
EOF
fi
chmod 0644 "$WPA_CONF"

if ! pidof wpa_supplicant_recovery >/dev/null 2>&1 && [ -x "$WPA_SUPP" ]; then
    log "starting wpa_supplicant_recovery"
    exec "$WPA_SUPP" -iwlan0 -Dnl80211 -c"$WPA_CONF" -O"$CTRL_DIR"
fi
