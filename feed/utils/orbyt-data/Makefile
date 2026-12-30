include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-data
PKG_VERSION:=1
PKG_RELEASE:=11

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-data
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=The USB data disk: setup and daily read-only snapshots
  DEPENDS:=+btrfs-progs +block-mount +blockd +kmod-fs-btrfs +flock
  PKGARCH:=all
endef

define Package/orbyt-data/description
  USB data disk provisioning and daily snapshots: `orbyt-data init` formats a
  USB disk as btrfs with the subvolumes containers, downloads, shares, logs,
  and .snapshots and registers its UUID at /mnt/data; `orbyt-snap` creates
  daily read-only snapshots of containers and shares and retains seven days.
endef

define Build/Compile
endef

define Package/orbyt-data/install
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,orbyt-data))
