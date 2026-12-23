#
# Copyright (C) 2026 The Android Open Source Project
# Copyright (C) 2026 SebaUbuntu's TWRP device tree generator
#
# SPDX-License-Identifier: Apache-2.0
#
# Copyright (C) 2026 The OrangeFox Recovery Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

DEVICE_PATH := device/nubia/NX819J

ALLOW_MISSING_DEPENDENCIES := true
BUILD_BROKEN_DUP_RULES := true
BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true

BUILD_BROKEN_NINJA_USES_ENV_VARS += RTIC_MPGEN
BUILD_BROKEN_PLUGIN_VALIDATION := soong-libaosprecovery_defaults soong-libguitwrp_defaults soong-libminuitwrp_defaults soong-vold_defaults

TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_VARIANT := generic
TARGET_CPU_VARIANT_RUNTIME := oryon

ENABLE_CPUSETS := true
ENABLE_SCHEDBOOST := true

PRODUCT_PLATFORM := art
TARGET_BOOTLOADER_BOARD_NAME := $(PRODUCT_RELEASE_NAME)
TARGET_NO_BOOTLOADER := true

TARGET_BOARD_PLATFORM := art
TARGET_BOARD_PLATFORM_GPU := qcom-adreno850
QCOM_BOARD_PLATFORMS += art

TARGET_INIT_VENDOR_LIB          := //$(DEVICE_PATH):libinit_NX819J
TARGET_RECOVERY_DEVICE_MODULES  := libinit_NX819J

TARGET_KERNEL_ARCH            := arm64
TARGET_KERNEL_HEADER_ARCH     := arm64
BOARD_KERNEL_IMAGE_NAME       := Image
BOARD_BOOT_HEADER_VERSION     := 4
BOARD_KERNEL_PAGESIZE         := 4096
BOARD_KERNEL_BASE             := 0x00000000
BOARD_MKBOOTIMG_ARGS          += --header_version $(BOARD_BOOT_HEADER_VERSION)
BOARD_MKBOOTIMG_ARGS          += --pagesize $(BOARD_KERNEL_PAGESIZE)

# Stock NX819J vendor_boot cmdline (build system appends one more "bootconfig"
# because BOARD_BOOTCONFIG_FILE is set, matching the stock double token).
BOARD_KERNEL_CMDLINE := video=vfb:640x400,bpp=32,memsize=3072000 nosoftlockup console=ttynull qcom_geni_serial.con_enabled=0 bootconfig
BOARD_BOOTCONFIG_FILE := $(DEVICE_PATH)/prebuilt/vendor_boot/bootconfig
BOARD_INCLUDE_DTB_IN_BOOTIMG := true
BOARD_PREBUILT_DTBIMAGE_DIR := $(DEVICE_PATH)/prebuilt/vendor_boot/dtb

# Stock/AERA use lz4 (legacy frame) for the recovery fragment; zstd fragments are
# rejected by this device's boot flow. Recovery root is slimmed (theme zips omit
# files shared with /twres) so the lz4 fragment fits the 96 MiB vendor_boot.
BOARD_RAMDISK_USE_LZ4 := true

# Recovery lives in vendor_boot as a dedicated RECOVERY ramdisk fragment.
BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true
BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT := true
BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 100663296
# Keep the stock 16K-page kernel-module fragment alongside the 4K ramdisk.
BOARD_VENDOR_RAMDISK_FRAGMENTS := 16K
BOARD_VENDOR_RAMDISK_FRAGMENT.16K.PREBUILT := $(DEVICE_PATH)/prebuilt/vendor_boot/ramdisk-16k.lz4

AB_OTA_UPDATER := true
AB_OTA_PARTITIONS := \
    boot \
    init_boot \
    vendor_boot \
    dtbo \
    odm \
    product \
    system \
    system_ext \
    system_dlkm \
    vbmeta \
    vbmeta_system \
    vendor \
    vendor_dlkm

BOARD_AVB_ENABLE := true

BOARD_PROPERTY_OVERRIDES_SPLIT_ENABLED := true

BOARD_SUPER_PARTITION_SIZE := 21474836480
BOARD_SUPER_PARTITION_GROUPS := qti_dynamic_partitions
BOARD_QTI_DYNAMIC_PARTITIONS_SIZE := 21470642176
BOARD_QTI_DYNAMIC_PARTITIONS_PARTITION_LIST := \
	system system_ext product vendor vendor_dlkm odm system_dlkm

BOARD_PARTITION_LIST := $(call to-upper, $(BOARD_QTI_DYNAMIC_PARTITIONS_PARTITION_LIST))
$(foreach p, $(BOARD_PARTITION_LIST), $(eval BOARD_$(p)IMAGE_FILE_SYSTEM_TYPE := erofs))
$(foreach p, $(BOARD_PARTITION_LIST), $(eval TARGET_COPY_OUT_$(p) := $(call to-lower, $(p))))
BOARD_VENDOR_DLKMIMAGE_FILE_SYSTEM_TYPE := erofs

BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true

BOARD_USES_METADATA_PARTITION := true
BOARD_USES_QCOM_FBE_DECRYPTION := true
TW_INCLUDE_CRYPTO := true
TW_INCLUDE_CRYPTO_FBE := true
TW_INCLUDE_FBE_METADATA_DECRYPT := true
TW_USE_FSCRYPT_POLICY := 2

BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE := true
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
TW_INCLUDE_FASTBOOTD := true
TW_NO_NETWORK := false
TW_SKIP_ADDITIONAL_FSTAB := true

TW_INCLUDE_LIBRESETPROP := true
TW_INCLUDE_LPDUMP := true
TW_INCLUDE_LPTOOLS := true
TW_INCLUDE_REPACKTOOLS := true
TW_INCLUDE_RESETPROP := true

TARGET_USES_LOGD := true
TWRP_INCLUDE_LOGCAT := true
TARGET_RECOVERY_DEVICE_MODULES += debuggerd
TARGET_RECOVERY_DEVICE_MODULES += strace
TARGET_RECOVERY_DEVICE_MODULES += cacerts
TARGET_RECOVERY_DEVICE_MODULES += wpa_cli_recovery
TARGET_RECOVERY_DEVICE_MODULES += wpa_supplicant_recovery
TARGET_RECOVERY_DEVICE_MODULES += nxdl
TARGET_RECOVERY_DEVICE_MODULES += nx819j-vendorboot-update
TARGET_RECOVERY_DEVICE_MODULES += xz
TARGET_RECOVERY_DEVICE_MODULES += lz4_recovery
TARGET_RECOVERY_DEVICE_MODULES += brotli
TARGET_RECOVERY_DEVICE_MODULES += zstd
TW_INCLUDE_ZSTD := true
RECOVERY_BINARY_SOURCE_FILES += $(TARGET_OUT_EXECUTABLES)/debuggerd
RECOVERY_BINARY_SOURCE_FILES += $(TARGET_OUT_EXECUTABLES)/strace
RECOVERY_BINARY_SOURCE_FILES += $(TARGET_OUT_EXECUTABLES)/wpa_cli_recovery
RECOVERY_BINARY_SOURCE_FILES += $(TARGET_OUT_EXECUTABLES)/wpa_supplicant_recovery

TW_BRIGHTNESS_PATH := "/sys/class/backlight/panel0-backlight/brightness"
TW_DEFAULT_BRIGHTNESS := 3000
TW_FRAMERATE := 120
TW_MAX_BRIGHTNESS := 16383
TW_NO_SCREEN_BLANK := true
# Keep the standard TWRP screen timeout/lock overlay enabled (swipe to unlock);
# the touch-controller power-cycle service ensures touch works after boot.
TW_SCREEN_BLANK_ON_BOOT := false
TW_NO_HAPTICS := false
# Read /sys/class/power_supply/battery/{capacity,status} directly;
# the health HAL reports "battery none" in recovery, leaving the UI without a level.
TW_USE_LEGACY_BATTERY_SERVICES := true
TW_USE_QCOM_HAPTICS_VIBRATOR := true
TW_USE_LEDS_HAPTICS := true
TW_THEME := portrait_hdpi
TW_SCREEN_W := 1216
TW_SCREEN_H := 2688
TARGET_SCREEN_WIDTH := 1216
TARGET_SCREEN_HEIGHT := 2688
TW_INPUT_BLACKLIST := "goodix_fp:nubia_tgk_aw_sar0_ch0:nubia_tgk_aw_sar1_ch0:gpio-keys:art-mtp-snd-card Headset Jack:art-mtp-snd-card Button Jack"

RECOVERY_SDCARD_ON_DATA := true
TARGET_USES_MKE2FS := true
TW_ENABLE_FS_COMPRESSION := true
TW_INCLUDE_FUSE_EXFAT := true
TW_INCLUDE_FUSE_NTFS := true
TW_INCLUDE_NTFS_3G := true
TW_NO_EXFAT_FUSE := true

PLATFORM_VERSION := 99.87.36
PLATFORM_VERSION_LAST_STABLE := $(PLATFORM_VERSION)
PLATFORM_SECURITY_PATCH := 2099-12-31
VENDOR_SECURITY_PATCH := $(PLATFORM_SECURITY_PATCH)
BOOT_SECURITY_PATCH := $(PLATFORM_SECURITY_PATCH)
TW_DEVICE_VERSION := Nubia

TARGET_RECOVERY_QCOM_RTC_FIX := true
TW_CUSTOM_CPU_TEMP_PATH := "/sys/class/thermal/thermal_zone28/temp"
TW_EXCLUDE_APEX := true
TW_EXCLUDE_DEFAULT_USB_INIT := true
TW_DEFAULT_LANGUAGE := zh_CN
TW_DEFAULT_TIMEZONE := "Asia/Shanghai"
TW_EXTRA_LANGUAGES := true
TW_USE_SERIALNO_PROPERTY_FOR_DEVICE_ID := true
TW_USE_TOOLBOX := true
TW_INCLUDE_OMAPI := false

TARGET_COPY_OUT_VENDOR := vendor

TW_INCLUDE_7ZA := true
TW_INCLUDE_REPACKTOOLS := true
TW_INCLUDE_RESETPROP := true
TW_INCLUDE_LIBRESETPROP := true
TW_ENABLE_ALL_PARTITION_TOOLS := true

BOARD_WLAN_DEVICE := qcwcn
BOARD_WPA_SUPPLICANT_DRIVER := NL80211
WPA_SUPPLICANT_VERSION := VER_0_8_X

TW_LOAD_VENDOR_MODULES := "kmparam.ko panel_event_notifier.ko zte_tpd.ko"
TW_LOAD_VENDOR_MODULES_EXCLUDE_GKI := true
