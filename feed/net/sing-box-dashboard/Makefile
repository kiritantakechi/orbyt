# sing-box-dashboard (sing-box-backend D10): sing-box's own web dashboard,
# which sing-box's API serves when the proxy's model asks for a web UI. It is
# built from source as its own deployment builds it: the dependencies its
# lockfile pins (integrity-checked by pnpm), its generated code, then its
# build. pnpm is the version its packageManager names, run by the Node of
# flake.nix, and the terminal colour schemes its generator reads are the
# commit its submodule names. pnpm 12 is a native binary, which its package's
# install script puts in place of a placeholder: the build host's is a download
# of its own, the file the lockfile pins, put where that script puts it. The
# dashboard has no release: its source is a commit of its main branch. sing-box
# serves the files as they are, and never downloads or updates them.

include $(TOPDIR)/rules.mk

PKG_NAME:=sing-box-dashboard
PKG_SOURCE_DATE:=2026-12-16
PKG_SOURCE_VERSION:=8dc3deb770cb39bdb53724bff84b687c68b7d4a7
PKG_RELEASE:=1

PKG_SOURCE:=$(PKG_NAME)-$(PKG_SOURCE_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/SagerNet/sing-box-dashboard/tar.gz/$(PKG_SOURCE_VERSION)?
PKG_HASH:=52628d7b904371d192851c1f7bf91f7463c1b0204d4e166338df2ce237df2849
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_SOURCE_VERSION)

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-or-later
PKG_LICENSE_FILES:=LICENSE

PNPM_VERSION:=12.28.0
# pnpm's binary for the build host: x86-64 or arm64 Linux, with glibc.
PNPM_HOST:=linux-$(if $(filter aarch64,$(HOST_ARCH)),arm64,x64)
PNPM_HASH_linux-x64:=2ba135c7cf9c8d7f07760309b153ccc38be7c9048501bc907d8db1206ab813a5
PNPM_HASH_linux-arm64:=b3bcf0066137a886e97ff3becd76043faaaa329f4c40a2f8525493bfa8568c5a
# The commit of vendor/iterm2-color-schemes, the submodule, at the source's.
THEMES_VERSION:=27cbbb5ee7e98ff15484e7342b07a20606260176

include $(INCLUDE_DIR)/package.mk

define Download/pnpm
  FILE:=pnpm-$(PNPM_VERSION).tgz
  URL:=https://registry.npmjs.org/pnpm/-/
  HASH:=2824a6f869598d8b1eb81bf41d99718bd12d8e4497970262832c502bfbc7b5f6
endef
$(eval $(call Download,pnpm))

define Download/pnpm-exe
  FILE:=pnpm-exe.$(PNPM_HOST)-$(PNPM_VERSION).tgz
  URL_FILE:=exe.$(PNPM_HOST)-$(PNPM_VERSION).tgz
  URL:=https://registry.npmjs.org/@pnpm/exe.$(PNPM_HOST)/-/
  HASH:=$(PNPM_HASH_$(PNPM_HOST))
endef
$(eval $(call Download,pnpm-exe))

define Download/iterm2-color-schemes
  FILE:=iTerm2-Color-Schemes-$(THEMES_VERSION).tar.gz
  URL:=https://codeload.github.com/mbadolato/iTerm2-Color-Schemes/tar.gz/$(THEMES_VERSION)?
  HASH:=ae9a71d88ac2a41c8a86634cdb34e17f9dc751fb5d05adbeccf0b031542c2560
endef
$(eval $(call Download,iterm2-color-schemes))

define Package/sing-box-dashboard
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=Web dashboard of sing-box
  URL:=https://github.com/SagerNet/sing-box-dashboard
  PKGARCH:=all
endef

define Package/sing-box-dashboard/description
  sing-box's own web dashboard: its groups and nodes, connections, logs and
  network tests, through sing-box's API with the API's token. sing-box serves
  it at /dashboard/ when the proxy's model asks for a web UI.
endef

PNPM_DIR:=$(PKG_BUILD_DIR)/.pnpm
# pnpm's package store sits with the other downloads, so that a rebuild fetches
# no package the lockfile already pinned; its cache and state stay in the build.
# pnpm reads its settings from pnpm_config_*. It still asks the registry for
# each package's metadata, to hold back releases younger than the source's
# minimumReleaseAge.
PNPM_ENV:= \
	PATH="$(PNPM_DIR)/bin:$(PATH)" \
	CI=true \
	pnpm_config_store_dir=$(DL_DIR)/pnpm-store \
	pnpm_config_cache_dir=$(PKG_BUILD_DIR)/.pnpm-cache \
	pnpm_config_update_notifier=false \
	XDG_CACHE_HOME=$(PKG_BUILD_DIR)/.cache \
	XDG_DATA_HOME=$(PKG_BUILD_DIR)/.local/share \
	XDG_STATE_HOME=$(PKG_BUILD_DIR)/.local/state \
	SOURCE_DATE_EPOCH=$(SOURCE_DATE_EPOCH)

# pnpm as a package manager installs it: the build host's binary in place of
# the package's placeholder, as pnpm's install script puts it, beside the
# node-gyp the package carries, which the binary finds there; the package's bin
# linked to it. The colour schemes go where the submodule would be checked out.
define Build/Prepare
	$(call Build/Prepare/Default)
	mkdir -p $(PNPM_DIR)/bin $(PKG_BUILD_DIR)/vendor/iterm2-color-schemes
	tar -xzf $(DL_DIR)/pnpm-$(PNPM_VERSION).tgz -C $(PNPM_DIR)
	tar -xzf $(DL_DIR)/pnpm-exe.$(PNPM_HOST)-$(PNPM_VERSION).tgz --strip-components=1 \
		-C $(PNPM_DIR)/package package/pnpm
	ln -s ../package/pnpm $(PNPM_DIR)/bin/pnpm
	tar -xzf $(DL_DIR)/iTerm2-Color-Schemes-$(THEMES_VERSION).tar.gz --strip-components=1 \
		-C $(PKG_BUILD_DIR)/vendor/iterm2-color-schemes
endef

define Build/Configure
endef

# As the dashboard's deployment builds it: dist is what it publishes.
define Build/Compile
	cd $(PKG_BUILD_DIR) && $(PNPM_ENV) pnpm install --frozen-lockfile
	cd $(PKG_BUILD_DIR) && $(PNPM_ENV) pnpm generate
	cd $(PKG_BUILD_DIR) && $(PNPM_ENV) pnpm build
endef

define Package/sing-box-dashboard/install
	$(INSTALL_DIR) $(1)/usr/share/sing-box-dashboard
	$(CP) $(PKG_BUILD_DIR)/dist/. $(1)/usr/share/sing-box-dashboard/
endef

$(eval $(call BuildPackage,sing-box-dashboard))
