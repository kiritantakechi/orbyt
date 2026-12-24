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
  TITLE:=The shell functions around a daemon's run
  PKGARCH:=all
endef

define Package/orbyt-run/description
  What the scripts around the firmware's daemons share (failure-paths D5, D7):
  for the wrappers of einat and sing-box, a daemon run as the wrapper's child
  that, however it ends, takes with it what the wrapper had set up in the kernel
  for it; and for an init script, the wait for its daemon's end.
endef

define Build/Compile
endef

define Package/orbyt-run/install
	$(INSTALL_DIR) $(1)/lib/functions
	$(INSTALL_DATA) ./files/orbyt-run.sh $(1)/lib/functions/orbyt-run.sh
endef

$(eval $(call BuildPackage,orbyt-run))
