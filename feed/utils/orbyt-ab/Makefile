include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-ab
PKG_VERSION:=1
PKG_RELEASE:=17

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-ab
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=A/B slots: upgrade, health check, slot switch
  DEPENDS:=@TARGET_rockchip +uboot-envtools +ucode +ucode-mod-fs +ucode-mod-ubus +ucode-mod-uci
  PKGARCH:=all
endef

define Package/orbyt-ab/description
  User-space A/B slot management: sysupgrade flashes the inactive slot and marks
  it for trial boot, orbyt-healthcheck confirms a healthy trial boot or reboots
  so U-Boot rolls back, orbyt-trial enforces a monotonic trial boot deadline,
  and orbyt-slot reports status or switches slots manually.
endef

define Package/orbyt-ab/conffiles
/etc/config/orbyt-ab
endef

define Build/Compile
endef

define Package/orbyt-ab/install
	$(CP) ./files/* $(1)/
	$(INSTALL_DIR) $(1)/etc/healthcheck.d
endef

$(eval $(call BuildPackage,orbyt-ab))
