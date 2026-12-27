# Emulator U-Boot target: qemu_arm64 built from the same upstream U-Boot tree
# and A/B slot environment logic as the hardware boards. Exported only into
# STAGING_DIR_IMAGE for emulation tests, never installed into the rootfs.

include $(TOPDIR)/rules.mk

# Share version, hash, and patches with uboot-rockchip so emulator and board
# bootloaders stay lockstep.
UBOOT_ROCKCHIP:=$(TOPDIR)/package/boot/uboot-rockchip
PKG_VERSION:=$(shell sed -n 's/^PKG_VERSION:=//p' $(UBOOT_ROCKCHIP)/Makefile)
PKG_HASH:=$(shell sed -n 's/^PKG_HASH:=//p' $(UBOOT_ROCKCHIP)/Makefile)
PKG_RELEASE:=3
PATCH_DIR:=$(UBOOT_ROCKCHIP)/patches
PKG_FILE_DEPENDS+=$(PATCH_DIR)/

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>

UBOOT_USE_INTREE_DTC:=1

include $(INCLUDE_DIR)/u-boot.mk
include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/env/uboot/orbyt-ab.mk

define U-Boot/Default
  BUILD_TARGET:=rockchip
  BUILD_SUBTARGET:=armv8
  UENV:=default
endef

define U-Boot/orbyt-qemu
  NAME:=the emulated boards (QEMU virt)
  UBOOT_CONFIG:=qemu_arm64 $(call OrbytAB/config,qemu)
endef

UBOOT_TARGETS:=orbyt-qemu

# As uboot-rockchip builds its host tools.
UBOOT_CUSTOMIZE_CONFIG:= \
	--disable TOOLS_MKEFICAPSULE \
	--set-str MKIMAGE_DTC_PATH $(PKG_BUILD_DIR)/scripts/dtc/dtc

$(eval $(call OrbytAB/Build,qemu,board/emulation/qemu-arm,$(call OrbytAB/config,qemu)))

define Build/InstallDev
	$(INSTALL_DIR) $(STAGING_DIR_IMAGE)
	$(CP) $(PKG_BUILD_DIR)/u-boot.bin $(STAGING_DIR_IMAGE)/orbyt-qemu-u-boot.bin
endef

define Package/u-boot/install/default
endef

$(eval $(call BuildPackage/U-Boot))
