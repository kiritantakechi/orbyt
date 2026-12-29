include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-run
PKG_VERSION:=1
PKG_RELEASE:=3

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-run
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=The shell functions around a daemon's run
  PKGARCH:=all
endef

define Package/orbyt-run/description
  Shared shell lifecycle helpers for firmware daemons: a supervised wrapper
  (used by einat and sing-box) that guarantees kernel state teardown whenever a
  daemon exits, and a cgroup-aware termination wait for init scripts.
endef

define Build/Compile
endef

define Package/orbyt-run/install
	$(INSTALL_DIR) $(1)/lib/functions
	$(INSTALL_DATA) ./files/orbyt-run.sh $(1)/lib/functions/orbyt-run.sh
endef

$(eval $(call BuildPackage,orbyt-run))
