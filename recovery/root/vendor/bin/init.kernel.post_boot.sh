#=============================================================================
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# All Rights Reserved.
# Confidential and Proprietary - Qualcomm Technologies, Inc.
#=============================================================================

if [ -f /sys/devices/soc0/soc_id ]; then
	platformid=`cat /sys/devices/soc0/soc_id`
fi

case "$platformid" in
	"707"|"708"|"755")
		/vendor/bin/sh /vendor/bin/init.kernel.post_boot-art.sh 3
		;;
	"760")
		/vendor/bin/sh /vendor/bin/init.kernel.post_boot-arth.sh 3
		;;
	"735"|"741")
		/vendor/bin/sh /vendor/bin/init.kernel.post_boot-pebble.sh 3
		;;
	"761"|"797")
		/vendor/bin/sh /vendor/bin/init.kernel.post_boot-coast.sh 3
		;;
	*)
		echo "***WARNING***: Invalid SoC ID\n\t No postboot settings applied!!\n"
		;;
esac


# add for ZPerfCube
source /vendor/bin/init.zte.post_boot.sh
