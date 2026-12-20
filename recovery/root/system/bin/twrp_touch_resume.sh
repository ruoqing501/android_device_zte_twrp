#!/system/bin/sh
# NX819J: power-cycle the synaptics touch controller once TWRP's UI starts.
# On this kernel the controller can finish boot in a state where touch reports
# are read from the IC but never dispatched to evdev; power_ctl 0 -> 1 resets it.
# Trigger on UI start (not main2): with a lockscreen password TWRP stops at the
# decrypt/pattern page before main2, and touch must already work there.
P=/sys/devices/platform/synaptics_tcm.0/sysfs/power_ctl
i=0
while [ ! -e "$P" ] && [ $i -lt 300 ]; do
    sleep 0.1
    i=$((i+1))
done
i=0
while [ $i -lt 600 ]; do
    if grep -q "Starting the UI" /tmp/recovery.log 2>/dev/null; then
        break
    fi
    sleep 0.1
    i=$((i+1))
done
sleep 1
echo 0 > "$P"
sleep 0.3
echo 1 > "$P"
