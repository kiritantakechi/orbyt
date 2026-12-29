include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-containers
PKG_VERSION:=1
PKG_RELEASE:=11

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-containers
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Pods declared on the data disk, started once it is mounted
  DEPENDS:=+flock +orbyt-data +orbyt-run +podman +ucode +ucode-mod-fs
  PKGARCH:=all
endef

define Package/orbyt-containers/description
  Declarative Podman orchestration on the USB data disk: Kubernetes Pod
  manifests in /mnt/data/containers/pods are played when the data disk mounts,
  re-played only when their content hash changes, and attached to the 10.0.10.0/24
  podman bridge network managed by fw4 and einat.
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
