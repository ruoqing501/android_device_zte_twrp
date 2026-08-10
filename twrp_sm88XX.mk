#
# Copyright (C) 2026 The Android Open Source Project
#
# SPDX-License-Identifier: Apache-2.0
#

DEVICE_PATH := device/zte/sm88XX

$(call inherit-product, $(DEVICE_PATH)/device.mk)

PRODUCT_DEVICE  := sm88XX
PRODUCT_NAME    := twrp_sm88XX
PRODUCT_BRAND   := zte

TW_STATUS_ICONS_ALIGN   := center
