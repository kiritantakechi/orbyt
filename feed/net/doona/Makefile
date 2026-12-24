# doona (honk-datapath D3): honk's web UI, built from source and embedded
# into honk by its native-ui feature. It is built as doona's own release is:
# the dependencies its lockfile pins (integrity-checked by pnpm), both editions,
# then tools/package.sh, which adds each edition's licence notices. Both
# editions land in DOONA_DIR, as honk's ci/fetch-doona.sh lays them out.

include $(TOPDIR)/rules.mk

PKG_NAME:=doona
PKG_VERSION:=0.1.0-rc.10
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/Zakkaus/doona/tar.gz/refs/tags/v$(PKG_VERSION)?
PKG_HASH:=7ddeb82724ca2f2b4418d46b6dc7f1e1478b9efbece4fc20b709132967f717c2

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=AGPL-3.0-only
PKG_LICENSE_FILES:=LICENSE

PKG_HOST_ONLY:=1
PKG_FILE_DEPENDS:=$(CURDIR)/../../devel/pnpm.mk

PNPM_VERSION:=11.15.1
PNPM_HASH:=27460629b10111604e7f98882753b53398986820c20e0a065f3a4a5e9e7db71f
PNPM_BIN:=bin/pnpm.mjs
PNPM_BUILD_DIR=$(HOST_BUILD_DIR)

include $(INCLUDE_DIR)/host-build.mk
include $(INCLUDE_DIR)/package.mk
include ../../devel/pnpm.mk

define Package/doona
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Web UI of honk, embedded into honk
  URL:=https://github.com/Zakkaus/doona
  BUILDONLY:=1
endef

define Package/doona/description
  doona is honk's web UI, served by honk's native API. The firmware embeds it
  into honk; this package builds it on the host.
endef

# honk's package sets HONK_DOONA_DIR to $(DOONA_DIR)/doona; honk takes the lite
# edition from its sibling, doona-lite.
DOONA_DIR:=$(STAGING_DIR_HOSTPKG)/share/doona

define Host/Prepare
	$(call Host/Prepare/Default)
	$(call Pnpm/Install)
endef

define Host/Configure
endef

# The lite edition is a workspace of its own, with its own lockfile: installed
# on its own, as doona's release does.
define Host/Compile
	$(PNPM) install --frozen-lockfile
	$(PNPM) build
	$(PNPM) -C apps/lite install --frozen-lockfile
	$(PNPM) -C apps/lite build
	rm -rf $(HOST_BUILD_DIR)/release
	cd $(HOST_BUILD_DIR) && $(PNPM_ENV) sh tools/package.sh
endef

# Each edition without its fonts, which honk does not embed (ci/fetch-doona.sh).
define Host/Install
	rm -rf $(DOONA_DIR)
	$(INSTALL_DIR) $(DOONA_DIR)/doona $(DOONA_DIR)/doona-lite
	tar -xzf $(HOST_BUILD_DIR)/release/doona-$(PKG_VERSION).tar.gz -C $(DOONA_DIR)/doona
	tar -xzf $(HOST_BUILD_DIR)/release/doona-lite-$(PKG_VERSION).tar.gz -C $(DOONA_DIR)/doona-lite
	rm -rf $(DOONA_DIR)/doona/fonts $(DOONA_DIR)/doona-lite/fonts
endef

define Host/Clean
	rm -rf $(DOONA_DIR)
	$(call Host/Clean/Default)
endef

$(eval $(call HostBuild))
$(eval $(call BuildPackage,doona))
