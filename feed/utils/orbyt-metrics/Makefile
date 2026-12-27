include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-metrics
PKG_VERSION:=1
PKG_RELEASE:=6

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-metrics
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=hwmon and filesystem collectors for the ucode node exporter
  DEPENDS:=+prometheus-node-exporter-ucode +rpcd-mod-ucode
  PKGARCH:=all
endef

define Package/orbyt-metrics/description
  Additional Prometheus collectors for prometheus-node-exporter-ucode using
  standard node_exporter metric names: hwmon thermal sensors and host filesystem
  capacity/usage. Because the exporter runs inside a mount-isolated procd jail,
  an rpcd ucode plugin exposes host statvfs() metrics over ubus.
endef

define Build/Compile
endef

define Package/orbyt-metrics/install
	$(INSTALL_DIR) $(1)/usr/share/ucode/node-exporter/lib $(1)/usr/share/rpcd/ucode
	$(INSTALL_DATA) ./files/*.uc $(1)/usr/share/ucode/node-exporter/lib/
	$(INSTALL_DATA) ./files/usr/share/rpcd/ucode/orbyt-metrics $(1)/usr/share/rpcd/ucode/
endef

define Package/orbyt-metrics/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || /etc/init.d/rpcd reload
endef

$(eval $(call BuildPackage,orbyt-metrics))
