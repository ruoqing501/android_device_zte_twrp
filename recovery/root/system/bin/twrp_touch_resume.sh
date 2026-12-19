#!/system/bin/sh
# NX819J: power-cycle the synaptics touch controller once TWRP's main UI is up.
# On this kernel the controller can finish boot in a state where touch reports
# are read from the IC but never dispatched to evdev; power_ctl 0 -> 1 resets it.
P=/sys/devices/platform/synaptics_tcm.0/sysfs/power_ctl
i=0
while [ ! -e "$P" ] && [ $i -lt 300 ]; do
    sleep 0.1
    i=$((i+1))
done
i=0
while [ $i -lt 900 ]; do
    if grep -q "Set page: 'main2'" /tmp/recovery.log 2>/dev/null; then
        break
    fi
    sleep 0.1
    i=$((i+1))
done
sleep 0.5
echo 0 > "$P"
sleep 0.3
echo 1 > "$P"
