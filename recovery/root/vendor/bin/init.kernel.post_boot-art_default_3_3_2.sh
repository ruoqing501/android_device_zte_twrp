#=============================================================================
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# All rights reserved.
# Confidential and Proprietary - Qualcomm Technologies, Inc.
#=============================================================================

rev=`cat /sys/devices/soc0/revision`

# Configure RT parameters:
# Long running RT task detection is confined to consolidated builds.
# Set RT throttle runtime to 50ms more than long running RT
# task detection time.
# Set RT throttle period to 100ms more than RT throttle runtime.
long_running_rt_task_ms=1200
sched_rt_runtime_ms=`expr $long_running_rt_task_ms + 50`
sched_rt_runtime_us=`expr $sched_rt_runtime_ms \* 1000`
sched_rt_period_ms=`expr $sched_rt_runtime_ms + 100`
sched_rt_period_us=`expr $sched_rt_period_ms \* 1000`
echo $sched_rt_period_us > /proc/sys/kernel/sched_rt_period_us
echo $sched_rt_runtime_us > /proc/sys/kernel/sched_rt_runtime_us
# Reset the RT boost, which is 1024 (max) by default.
echo 0 > /proc/sys/kernel/sched_util_clamp_min_rt_default

# Enable boost freqs before setting other params
echo 1 > /sys/devices/system/cpu/cpufreq/boost

if [ -d /proc/sys/walt ]; then
	# configure maximum frequency when CPUs are partially halted
	echo 2147483647 > /proc/sys/walt/sched_max_freq_partial_halt

	# Core control parameters for silvers
	echo 3 > /sys/devices/system/cpu/cpu0/core_ctl/min_cpus
	echo 60 > /sys/devices/system/cpu/cpu0/core_ctl/busy_up_thres
	echo 30 > /sys/devices/system/cpu/cpu0/core_ctl/busy_down_thres
	echo 100 > /sys/devices/system/cpu/cpu0/core_ctl/offline_delay_ms
	echo 3 > /sys/devices/system/cpu/cpu0/core_ctl/task_thres
	echo 0 0 0 > /sys/devices/system/cpu/cpu0/core_ctl/not_preferred
	echo 0xFF > /sys/devices/system/cpu/cpu0/core_ctl/nrrun_cpu_mask
	echo 0x00 > /sys/devices/system/cpu/cpu0/core_ctl/nrrun_cpu_misfit_mask
	echo 0x38 > /sys/devices/system/cpu/cpu0/core_ctl/assist_cpu_mask
	echo 0x00 > /sys/devices/system/cpu/cpu0/core_ctl/assist_cpu_misfit_mask

	# Core control parameters for gold
	echo 3 > /sys/devices/system/cpu/cpu3/core_ctl/min_cpus
	echo 60 > /sys/devices/system/cpu/cpu3/core_ctl/busy_up_thres
	echo 30 > /sys/devices/system/cpu/cpu3/core_ctl/busy_down_thres
	echo 100 > /sys/devices/system/cpu/cpu3/core_ctl/offline_delay_ms
	echo 3 > /sys/devices/system/cpu/cpu3/core_ctl/task_thres
	echo 0 0 0 > /sys/devices/system/cpu/cpu3/core_ctl/not_preferred
	echo 0xF8 > /sys/devices/system/cpu/cpu3/core_ctl/nrrun_cpu_mask
	echo 0x7 > /sys/devices/system/cpu/cpu3/core_ctl/nrrun_cpu_misfit_mask
	echo 0x00 > /sys/devices/system/cpu/cpu3/core_ctl/assist_cpu_mask
	echo 0x00 > /sys/devices/system/cpu/cpu3/core_ctl/assist_cpu_misfit_mask

	# Core control parameters for gold+
	echo 0 > /sys/devices/system/cpu/cpu6/core_ctl/min_cpus
	echo 60 > /sys/devices/system/cpu/cpu6/core_ctl/busy_up_thres
	echo 30 > /sys/devices/system/cpu/cpu6/core_ctl/busy_down_thres
	echo 100 > /sys/devices/system/cpu/cpu6/core_ctl/offline_delay_ms
	echo 2 > /sys/devices/system/cpu/cpu6/core_ctl/task_thres
	echo 1 0 > /sys/devices/system/cpu/cpu6/core_ctl/not_preferred
	echo 0xC0 > /sys/devices/system/cpu/cpu6/core_ctl/nrrun_cpu_mask
	echo 0x3F > /sys/devices/system/cpu/cpu6/core_ctl/nrrun_cpu_misfit_mask
	echo 0x00 > /sys/devices/system/cpu/cpu6/core_ctl/assist_cpu_mask
	echo 0x00 > /sys/devices/system/cpu/cpu6/core_ctl/assist_cpu_misfit_mask

	echo 1 > /sys/devices/system/cpu/cpu0/core_ctl/enable
	echo 1 > /sys/devices/system/cpu/cpu3/core_ctl/enable
	echo 1 > /sys/devices/system/cpu/cpu6/core_ctl/enable

	#Disable big task rotation
	echo 0 > /proc/sys/walt/sched_walt_rotate_big_tasks

	# Configure Single Boost Thread
	echo 0 > /proc/sys/walt/sched_sbt_delay_windows
	echo 0x00 > /proc/sys/walt/sched_sbt_pause_cpus

	# Setting b.L scheduler parameters
	echo 95 85 > /proc/sys/walt/cluster0/sched_background_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster0/sched_foreground_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster0/sched_other_cgroup_updownmigrate
	echo 85 75 > /proc/sys/walt/cluster0/sched_topapp_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster1/sched_background_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster1/sched_foreground_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster1/sched_other_cgroup_updownmigrate
	echo 95 85 > /proc/sys/walt/cluster1/sched_topapp_updownmigrate

	echo 400000000 > /proc/sys/walt/sched_coloc_downmigrate_ns
	echo 8500000 1000000 1000000 1000000 1000000 1000000 2000000 2000000 > /proc/sys/walt/sched_coloc_busy_hyst_cpu_ns
	echo 255 > /proc/sys/walt/sched_coloc_busy_hysteresis_enable_cpus
	echo 10 10 10 10 10 10 95 95 > /proc/sys/walt/sched_coloc_busy_hyst_cpu_busy_pct
	echo 8500000 1000000 1000000 1000000 1000000 1000000 2000000 2000000 > /proc/sys/walt/sched_util_busy_hyst_cpu_ns
	echo 255 > /proc/sys/walt/sched_util_busy_hysteresis_enable_cpus
	echo 30 30 30 30 30 30 15 15 > /proc/sys/walt/sched_util_busy_hyst_cpu_util
	echo 40 > /proc/sys/walt/sched_cluster_util_thres_pct
	echo 30 > /proc/sys/walt/sched_idle_enough
	echo 10 > /proc/sys/walt/sched_ed_boost

	#Set early upmigrate tunables
	sched_upmigrate=`cat /proc/sys/walt/sched_upmigrate`
	sched_downmigrate=`cat /proc/sys/walt/sched_downmigrate`
	sched_upmigrate=${sched_upmigrate:0:2}
	sched_downmigrate=${sched_downmigrate:0:2}
	gold_early_upmigrate=`expr \( 1024 \* 100 \) \/ $sched_upmigrate`
	gold_early_downmigrate=`expr \( 1024 \* 100 \) \/ $sched_downmigrate`
	echo $gold_early_downmigrate > /proc/sys/walt/sched_early_downmigrate
	echo $gold_early_upmigrate > /proc/sys/walt/sched_early_upmigrate

	# Enable 4567 CPUs for pipeline
	echo 240 > /proc/sys/walt/sched_pipeline_cpus
	# Enable config 1 by default for pipeline
	echo 1 > /proc/sys/walt/sched_pipeline_force_config

	# set the threshold for low latency task boost feature which prioritize
	# binder activity tasks
	echo 325 > /proc/sys/walt/walt_low_latency_task_threshold

	echo 105 > /proc/sys/walt/sched_topapp_weight_pct

	# configure maximum frequency of large and medium cluster for
	# different smart freq ipc reasons
	echo 1267200 1267200 1267200 1267200 1267200 > /proc/sys/walt/cluster0/smart_freq/ipc_freq_levels
	echo 2400000 2400000 2400000 2400000 2400000 > /proc/sys/walt/cluster1/smart_freq/ipc_freq_levels
	echo 3513600 3800000 4100000 4200000 2147483647 > /proc/sys/walt/cluster2/smart_freq/ipc_freq_levels

	# Turn off scheduler boost at the end
	echo 0 > /proc/sys/walt/sched_boost

	# configure input boost settings
	if [ $rev == "1.0" ] || [ $rev == "1.1" ]; then
		echo 864000 0 0 0 0 0 0 0 > /proc/sys/walt/input_boost/input_boost_freq
	else
		echo 864000 0 0 0 0 0 0 0 > /proc/sys/walt/input_boost/input_boost_freq
	fi
	echo 100 > /proc/sys/walt/input_boost/input_boost_ms

	echo "walt" > /sys/devices/system/cpu/cpufreq/policy0/scaling_governor
	echo "walt" > /sys/devices/system/cpu/cpufreq/policy3/scaling_governor
	echo "walt" > /sys/devices/system/cpu/cpufreq/policy6/scaling_governor

	echo 0 > /sys/devices/system/cpu/cpufreq/policy0/walt/down_rate_limit_us
	echo 0 > /sys/devices/system/cpu/cpufreq/policy0/walt/up_rate_limit_us
	echo 0 > /sys/devices/system/cpu/cpufreq/policy3/walt/down_rate_limit_us
	echo 0 > /sys/devices/system/cpu/cpufreq/policy3/walt/up_rate_limit_us
	echo 0 > /sys/devices/system/cpu/cpufreq/policy6/walt/down_rate_limit_us
	echo 0 > /sys/devices/system/cpu/cpufreq/policy6/walt/up_rate_limit_us

	echo 1 > /sys/devices/system/cpu/cpufreq/policy0/walt/pl
	echo 1 > /sys/devices/system/cpu/cpufreq/policy3/walt/pl
	echo 1 > /sys/devices/system/cpu/cpufreq/policy6/walt/pl

	echo 2611200 90 > /sys/devices/system/cpu/cpufreq/policy0/walt/zone_max_util_pct
	echo 2611200 90 > /sys/devices/system/cpu/cpufreq/policy3/walt/zone_max_util_pct

	if [ $rev == "1.0" ] || [ $rev == "1.1" ]; then
		echo 0 > /sys/devices/system/cpu/cpufreq/policy0/walt/rtg_boost_freq
		echo 0 > /sys/devices/system/cpu/cpufreq/policy3/walt/rtg_boost_freq
		echo 0 > /sys/devices/system/cpu/cpufreq/policy6/walt/rtg_boost_freq
		echo 1286400 > /sys/devices/system/cpu/cpufreq/policy0/walt/hispeed_freq
		echo 2438400 > /sys/devices/system/cpu/cpufreq/policy3/walt/hispeed_freq
		echo 2438400 > /sys/devices/system/cpu/cpufreq/policy6/walt/hispeed_freq
	else
		echo 0 > /sys/devices/system/cpu/cpufreq/policy0/walt/rtg_boost_freq
		echo 0 > /sys/devices/system/cpu/cpufreq/policy3/walt/rtg_boost_freq
		echo 0 > /sys/devices/system/cpu/cpufreq/policy6/walt/rtg_boost_freq
		echo 1286400 > /sys/devices/system/cpu/cpufreq/policy0/walt/hispeed_freq
		echo 2438400 > /sys/devices/system/cpu/cpufreq/policy3/walt/hispeed_freq
		echo 2438400 > /sys/devices/system/cpu/cpufreq/policy6/walt/hispeed_freq
	fi
else
	echo "schedutil" > /sys/devices/system/cpu/cpufreq/policy0/scaling_governor
	echo "schedutil" > /sys/devices/system/cpu/cpufreq/policy3/scaling_governor
	echo "schedutil" > /sys/devices/system/cpu/cpufreq/policy6/scaling_governor
	echo 1 > /proc/sys/kernel/sched_pelt_multiplier
fi

echo 480000 > /sys/devices/system/cpu/cpufreq/policy0/scaling_min_freq
echo 480000 > /sys/devices/system/cpu/cpufreq/policy3/scaling_min_freq
echo 864000 > /sys/devices/system/cpu/cpufreq/policy6/scaling_min_freq
echo "0:480000 3:480000 6:864000" > /data/vendor/perfd/default_scaling_min_freq
echo 806400 > /sys/devices/system/cpu/cpufreq/policy0/walt/hispeed_cond_freq
echo 806400 > /sys/devices/system/cpu/cpufreq/policy3/walt/hispeed_cond_freq

echo 0 > /proc/sys/walt/sched_suppress_region2
echo 0 > /proc/sys/walt/sched_group_downmigrate
echo 0 > /proc/sys/walt/sched_group_upmigrate

# cpuset parameters
echo 0-5 > /dev/cpuset/background/cpus
echo 0-5 > /dev/cpuset/system-background/cpus

echo s2idle > /sys/power/mem_sleep
echo N > /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled

echo 4 > /proc/sys/kernel/printk

# Change console log level as per console config property
console_config=`getprop persist.vendor.console.silent.config`
case "$console_config" in
	"1")
		echo "Enable console config to $console_config"
		echo 0 > /proc/sys/kernel/printk
	;;
	*)
		echo "Enable console config to $console_config"
	;;
esac
