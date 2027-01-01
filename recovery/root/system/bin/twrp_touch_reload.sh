#!/system/bin/sh
# NX809J: revive touch when the system's vendor_dlkm ships
# modules.load.recovery containing zte_tpd.ko (newer vendor).
#
# Recovery init then loads zte_tpd.ko very early (~0.5s), before the SPI
# controller and DRM panel are ready. The Synaptics TCM platform device
# "synaptics_tcm.0" probes while dev->platform_data is still NULL, prints
# "syna_dev_probe: Fail to find hardware configuration" and fails with
# -EINVAL. The SPI probe runs later and fills platform_data, but the failed
# platform probe is never retried, so touch stays dead for the whole session.
#
# Reload zte_tpd.ko right as TWRP's UI starts: at that point SPI and the panel
# are up, so syna_spi_probe runs synchronously inside syna_hw_interface_init
# and fills platform_data before the platform driver registers.
#
# On the older Android 16 vendor there is no modules.load.recovery entry for
# zte_tpd.ko; TWRP's KernelModuleLoader loads it late itself and touch already
# works, so this script just exits.

PATH=/system/bin:/vendor/bin:/sbin:/usr/sbin:$PATH

PCTL=/sys/devices/platform/synaptics_tcm.0/sysfs/power_ctl
LOG=/tmp/twrp_touch_reload.log
VENDOR_FW=/vendor/firmware/syna_firmware.img
RAMDISK_FW=/lib/firmware/syna_firmware.img

log() {
    echo "$*" >> "$LOG" 2>/dev/null
}

touch_ready() {
    [ -e "$PCTL" ] || return 1
    grep -q "synaptics_tcm_touch" /proc/bus/input/devices 2>/dev/null
}

# Already brought up (old vendor, or init order fixed in a later update).
touch_ready && exit 0

# Wait for TWRP to reach UI startup; the display/panel and SPI controller are
# guaranteed to be ready by then. Keep waiting for touch as well in case the
# module finishes probing on its own.
i=0
while [ $i -lt 900 ]; do
    touch_ready && exit 0
    if grep -q "Starting the UI" /tmp/recovery.log 2>/dev/null; then
        break
    fi
    sleep 0.1
    i=$((i+1))
done
sleep 1
touch_ready && exit 0

MOD=""
for m in /lib/modules/zte_tpd.ko /tmp/vendor/lib/modules/zte_tpd.ko \
         /tmp/vendor_dlkm/lib/modules/zte_tpd.ko \
         /vendor_dlkm/lib/modules/zte_tpd.ko /vendor/lib/modules/zte_tpd.ko; do
    if [ -r "$m" ] && [ -s "$m" ]; then
        MOD="$m"
        break
    fi
done
if [ -z "$MOD" ]; then
    log "ERROR: zte_tpd.ko not found"
    exit 1
fi

# Prefer the firmware shipped with the currently installed vendor partition
# so the driver matches the system (the bundled ramdisk firmware is the
# Android 16 image and would downgrade the touch IC on newer systems).
i=0
while [ ! -r "$VENDOR_FW" ] && [ $i -lt 50 ]; do
    sleep 0.1
    i=$((i+1))
done
if [ -r "$VENDOR_FW" ]; then
    cp -f "$VENDOR_FW" "$RAMDISK_FW" 2>>"$LOG" && log "firmware: using $VENDOR_FW"
    chmod 0644 "$RAMDISK_FW" 2>/dev/null
else
    log "WARN: $VENDOR_FW not available, keeping bundled firmware"
fi

if grep -q '^zte_tpd ' /proc/modules 2>/dev/null; then
    log "reloading $MOD (loaded early, probe failed)"
    rmmod zte_tpd 2>>"$LOG"
    if grep -q '^zte_tpd ' /proc/modules 2>/dev/null; then
        sleep 0.2
        /system/bin/rmmod zte_tpd 2>>"$LOG"
    fi
    sleep 0.2
else
    log "loading $MOD"
fi

insmod "$MOD" 2>>"$LOG"
log "insmod rc=$?"

i=0
while [ $i -lt 100 ]; do
    if touch_ready; then
        log "touch ready"
        exit 0
    fi
    sleep 0.1
    i=$((i+1))
done
log "ERROR: touch not ready after reload"
exit 1
