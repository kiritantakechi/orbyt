include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-run
PKG_VERSION:=1
PKG_RELEASE:=1

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-run
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=A daemon run with what it needs set up in the kernel
  PKGARCH:=all
endef

define Package/orbyt-run/description
  The shell function the wrappers of einat and sing-box share (failure-paths
  D5): it runs a daemon as its child and, however the daemon ends, removes what
  the wrapper had set up in the kernel for it.
endef

define Build/Compile
endef

define Package/orbyt-run/install
	$(INSTALL_DIR) $(1)/lib/functions
	$(INSTALL_DATA) ./files/orbyt-run.sh $(1)/lib/functions/orbyt-run.sh
endef

$(eval $(call BuildPackage,orbyt-run))
