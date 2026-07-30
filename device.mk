#
# Copyright (C) 2025 The Android Open Source Project
# Copyright (C) 2025 SebaUbuntu's TWRP device tree generator
#
# SPDX-License-Identifier: Apache-2.0
#
# Copyright (C) 2024 The OrangeFox Recovery Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

LOCAL_PATH := device/zte/sm88XX

# Base product configuration
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)
$(call inherit-product, vendor/twrp/config/common.mk)

# Shipping API level
BOARD_SHIPPING_API_LEVEL := 36
PRODUCT_SHIPPING_API_LEVEL := 36
PRODUCT_TARGET_VNDK_VERSION := 36

# Dynamic partitions
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# Register this tree's soong namespace (declared by the soong_namespace{}
# in Android.bp). Without it every soong module under this directory
# (nxdl, libinit_zte_sm88XX, ...) is invisible to the build and make-side
# references are silently dropped by ALLOW_MISSING_DEPENDENCIES.
PRODUCT_SOONG_NAMESPACES += $(LOCAL_PATH)

# Fastbootd
PRODUCT_PACKAGES += \
    brotli \
    fastbootd \
    lz4_recovery \
    nxdl \
    7zr \
    xz \
    zstd

# Wi-Fi
PRODUCT_PACKAGES += \
    wpa_cli_recovery \
    wpa_supplicant_recovery

# Kernel
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS   := false
PRODUCT_ENABLE_UFFD_GC                          := true
PRODUCT_CHECK_PREBUILT_MAX_PAGE_SIZE            := false
