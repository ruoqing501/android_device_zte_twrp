#=============================================================================
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# All rights reserved.
# Confidential and Proprietary - Qualcomm Technologies, Inc.
#=============================================================================

ddr_type=`od -An -tx /proc/device-tree/memory/ddr_device_type`
ddr_type5="08"
ddr_type6="09"

bus_dcvs="/sys/devices/system/cpu/bus_dcvs"

for device in $bus_dcvs/*
do
	cat $device/hw_min_freq > $device/boost_freq
done

for llccbw in $bus_dcvs/LLCC/*bwmon-llcc
do
	echo "8605 10681 16265 18310 24597 28472 32531 36956 41198" > $llccbw/mbps_zones
	echo 4 > $llccbw/sample_ms
	echo 120 > $llccbw/io_percent
	echo 180 > $llccbw/low_power_io_percent
	echo "1017600 1017600 1017600" > $llccbw/max_low_power_cluster_freqs
	echo 20 > $llccbw/hist_memory
	echo 5 > $llccbw/hyst_length
	echo 1 > $llccbw/idle_length
	echo 30 > $llccbw/down_thres
	echo 0 > $llccbw/guard_band_mbps
	echo 250 > $llccbw/up_scale
	echo 1600 > $llccbw/idle_mbps
	echo 806000 > $llccbw/max_freq
	echo 70 > $llccbw/ab_scale
	echo 40 > $llccbw/window_ms
	echo 60000 > $llccbw/max_freq_max_mbps
	echo 1350000 > $llccbw/sched_boost_freq
	echo 1 > $llccbw/use_sched_boost
done

for ddrbw in $bus_dcvs/DDR/*bwmon-ddr
do
	if [ ${ddr_type:4:2} == $ddr_type5 ]; then
		echo "2086 5161 7980 12157 14060 16113 18234 20343" > $ddrbw/mbps_zones
	elif [ ${ddr_type:4:2} == $ddr_type6 ]; then
		echo "3129 8897 9773 15655 18236 21091 27242 30515" > $ddrbw/mbps_zones
	fi
	echo 4 > $ddrbw/sample_ms
	echo 120 > $ddrbw/io_percent
	echo 180 > $ddrbw/low_power_io_percent
	echo "1017600 1017600 1017600" > $ddrbw/max_low_power_cluster_freqs
	echo 20 > $ddrbw/hist_memory
	echo 5 > $ddrbw/hyst_length
	echo 1 > $ddrbw/idle_length
	echo 30 > $ddrbw/down_thres
	echo 0 > $ddrbw/guard_band_mbps
	echo 250 > $ddrbw/up_scale
	echo 1600 > $ddrbw/idle_mbps
	if [ ${ddr_type:4:2} == $ddr_type5 ]; then
		echo 3187000 > $ddrbw/max_freq
	elif [ ${ddr_type:4:2} == $ddr_type6 ]; then
		echo 3686000 > $ddrbw/max_freq
	fi
	echo 70 > $ddrbw/ab_scale
	echo 40 > $ddrbw/window_ms
	echo 40000 > $ddrbw/max_freq_max_mbps
	echo 5333000 > $ddrbw/sched_boost_freq
	echo 1 > $ddrbw/use_sched_boost
done

for latfloor in $bus_dcvs/*/*latfloor
do
	echo 300000 > $latfloor/ipm_ceil
done

for qosgold in $bus_dcvs/DDRQOS/*gold
do
	echo 700 > $qosgold/ipm_ceil
done

for qosprime in $bus_dcvs/DDRQOS/*prime
do
	echo 350 > $qosprime/ipm_ceil
done

for ddrprime in $bus_dcvs/DDR/*prime
do
	echo 13000 > $ddrprime/ipm_ceil
	echo 25 > $ddrprime/freq_scale_pct
	echo 1500 > $ddrprime/freq_scale_floor_mhz
	echo 2800 > $ddrprime/freq_scale_ceil_mhz
done

for ddrgold in $bus_dcvs/DDR/*gold
do
	echo 3000 > $ddrgold/ipm_ceil
done
