include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-keyring
PKG_VERSION:=1
PKG_RELEASE:=4

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/orbyt-keyring
  SECTION:=base
  CATEGORY:=Base system
  TITLE:=Release public keys of Orbyt
  PKGARCH:=all
endef

define Package/orbyt-keyring/description
  Release trust anchors for Orbyt firmware builds: public keys for apk package
  verification (/etc/apk/keys) and sysupgrade firmware signatures
  (/etc/usign/keys, checked by usign and ucert). Replaces openwrt-keyring and
  supports multiple active keys during key rotation.
endef

define Build/Compile
endef

# files/ mirrors the root filesystem; scripts/release-keys.sh adds the keys. A
# keyring without a key of each kind trusts nothing: its build fails.
define Package/orbyt-keyring/install
	$(INSTALL_DIR) $(1)/etc/apk/keys $(1)/etc/usign/keys
	ls ./files/etc/apk/keys/*.pem ./files/etc/usign/keys/* >/dev/null
	$(CP) ./files/* $(1)/
endef

$(eval $(call BuildPackage,orbyt-keyring))
