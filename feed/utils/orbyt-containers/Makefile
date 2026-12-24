include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-containers
PKG_VERSION:=1
PKG_RELEASE:=9

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-containers
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Pods declared on the data disk, started once it is mounted
  DEPENDS:=+flock +orbyt-data +orbyt-run +podman
  PKGARCH:=all
endef

define Package/orbyt-containers/description
  The app containers of r4s-services: Kubernetes Pod declarations in
  /mnt/data/containers/pods, played by podman when the data disk is mounted
  and played again only when a declaration changes; and their network,
  10.0.10.0/24. netavark installs no firewall rules; fw4 and einat handle the
  container network.
endef

define Package/orbyt-containers/conffiles
/etc/containers/containers.conf.d/50-orbyt.conf
/etc/containers/storage.conf.d/50-orbyt.conf
endef

define Build/Compile
endef

define Package/orbyt-containers/install
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,orbyt-containers))
