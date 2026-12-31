include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-sync
PKG_VERSION:=1
PKG_RELEASE:=16

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-sync
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Local repository of releases, and upgrades from it
  DEPENDS:=+orbyt-data +flock +usign +ucert +ucode +ucode-mod-fs +ucode-mod-uclient +ucode-mod-uloop
  PKGARCH:=all
endef

define Package/orbyt-sync/description
  On-device release synchronization and upgrades: `orbyt-sync` downloads the
  newest release for the router's board into /mnt/data/repo and activates it
  atomically after verifying its signed manifest, upgrade image checksum, and
  signed apk package indexes. `apk` installs packages from the active release,
  and `orbyt-update` flashes its upgrade image onto the inactive slot.
endef

define Package/orbyt-sync/conffiles
/etc/config/orbyt-sync
endef

define Build/Compile
endef

define Package/orbyt-sync/install
	$(CP) ./files/. $(1)/
endef

$(eval $(call BuildPackage,orbyt-sync))
