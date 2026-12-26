# orbyt-daemons (rust-daemons D1): Orbyt's daemons and commands in Rust, built
# from this repository's crates/ workspace in one cargo run each, into one
# target directory: orbyt-terminal, the shells of LuCI's terminal page (D2,
# D3), orbyt-discovery, which announces the file share to Windows and Apple
# devices (D4, D5), and orbyt-proxy, the proxy's model and subscriptions, which
# it renders into the configuration of the backend it selects (proxy-engine D1,
# sing-box-backend D2). The terminal page draws with xterm.js, from npm, which
# orbyt-terminal installs under LuCI's resources.

include $(TOPDIR)/rules.mk

PKG_NAME:=orbyt-daemons
PKG_VERSION:=0.1.0
PKG_RELEASE:=16

PKG_MAINTAINER:=Takechi Kiritan <kiritantakechi@gmail.com>
PKG_LICENSE:=GPL-3.0-only GPL-2.0-only MIT

PKG_BUILD_PARALLEL:=1
# The workspace, which a change of rebuilds the daemons.
CRATES:=$(CURDIR)/../../../crates
PKG_FILE_DEPENDS:=$(CRATES) $(CURDIR)/../../devel/cargo.mk

XTERM_VERSION:=6.0.0
XTERM_FILE:=xterm-$(XTERM_VERSION).tgz
XTERM_FIT_VERSION:=0.11.0
XTERM_FIT_FILE:=addon-fit-$(XTERM_FIT_VERSION).tgz

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/rust-package.mk
include ../../devel/cargo.mk

define Download/xterm
  FILE:=$(XTERM_FILE)
  URL:=https://registry.npmjs.org/@xterm/xterm/-/
  HASH:=908e66e04af6c8dc6b00dd3b54de088e2e81e5ed866284fd6c2fb3c2d1c7a3f6
endef
$(eval $(call Download,xterm))

define Download/xterm-fit
  FILE:=$(XTERM_FIT_FILE)
  URL:=https://registry.npmjs.org/@xterm/addon-fit/-/
  HASH:=26003b4517a132b64e4ff228fd88a5fda3fff5e606c76093f6dcff772e9ecec0
endef
$(eval $(call Download,xterm-fit))

define Package/orbyt-daemons/Default
  SECTION:=utils
  CATEGORY:=Utilities
  URL:=https://github.com/kiritantakechi/orbyt
  DEPENDS:=$(RUST_PKG_DEPENDS)
endef

define Package/orbyt-terminal
  $(call Package/orbyt-daemons/Default)
  TITLE:=Shells for LuCI's terminal page, over ubus
  DEPENDS+= +ubus +rpcd +uhttpd +uhttpd-mod-ubus
endef

define Package/orbyt-terminal/description
  orbyt-terminal runs the router's shell on pseudo-terminals for the terminal
  page of luci-app-orbyt. The page reaches it through uhttpd's ubus, with the
  LuCI session it was opened with: no port and no login of its own, LuCI's
  HTTPS and LuCI's login. It also installs xterm.js, which draws the page's
  terminal.
endef

define Package/orbyt-discovery
  $(call Package/orbyt-daemons/Default)
  TITLE:=Announces the file share by WS-Discovery and mDNS
  USERID:=orbyt-discovery:orbyt-discovery
endef

define Package/orbyt-discovery/description
  orbyt-discovery announces the router's SMB share on the LAN: to Windows by
  WS-Discovery, so that the router is under Network in Explorer, and to Apple
  devices by mDNS/DNS-SD, so that Finder lists it. ksmbd's service runs it
  while it shares, as a user of its own with no capability.
endef

define Package/orbyt-proxy
  $(call Package/orbyt-daemons/Default)
  TITLE:=The proxy's model and subscriptions, rendered for its backend
  DEPENDS+= +ca-bundle +flock +orbyt-data +orbyt-run
endef

define Package/orbyt-proxy/description
  orbyt-proxy keeps the proxy's model, one description of its subscriptions,
  nodes, groups, rules and DNS for every backend, and renders the
  configuration of the backend it selects, sing-box or honk, from it. It
  fetches the subscriptions itself, direct, keeps each one's last good copy,
  and selects every group's nodes by name. cron runs it every hour.
endef

define Package/orbyt-proxy/conffiles
/etc/config/orbyt-proxy
endef

# The workspace without a local build's target directory, and the files of
# xterm.js the page loads, with its licence.
define Build/Prepare
	$(TAR) -C $(CRATES) --exclude=./target -cf - . | $(TAR) -C $(PKG_BUILD_DIR) -xf -
	mkdir -p $(PKG_BUILD_DIR)/xterm $(PKG_BUILD_DIR)/xterm-fit
	$(TAR) -C $(PKG_BUILD_DIR)/xterm -xzf $(DL_DIR)/$(XTERM_FILE) --strip-components=1
	$(TAR) -C $(PKG_BUILD_DIR)/xterm-fit -xzf $(DL_DIR)/$(XTERM_FIT_FILE) --strip-components=1
endef

CARGO_PKG_VARS+= CARGO_TARGET_DIR=$(PKG_BUILD_DIR)/target

define Build/Compile
	$(call Build/Compile/Cargo,orbyt-terminal)
	$(call Build/Compile/Cargo,orbyt-discovery)
	$(call Build/Compile/Cargo,orbyt-proxy)
endef

# xterm.js's ES modules as .js: uhttpd serves .mjs with no type, and a browser
# runs a module only with a script's.
XTERM_DIR:=/www/luci-static/resources/xterm

define Package/orbyt-terminal/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)$(XTERM_DIR)
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/bin/orbyt-terminal $(1)/usr/bin/
	$(CP) ./files/orbyt-terminal/* $(1)/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/xterm/lib/xterm.mjs $(1)$(XTERM_DIR)/xterm.js
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/xterm-fit/lib/addon-fit.mjs $(1)$(XTERM_DIR)/addon-fit.js
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/xterm/css/xterm.css $(PKG_BUILD_DIR)/xterm/LICENSE $(1)$(XTERM_DIR)/
endef

define Package/orbyt-discovery/install
	$(INSTALL_DIR) $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/bin/orbyt-discovery $(1)/usr/bin/
	$(CP) ./files/orbyt-discovery/* $(1)/
endef

# The firmware's model (proxy-chains D6), and the directory of the one that
# takes its place, root's alone: its subscriptions and nodes are secrets.
define Package/orbyt-proxy/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/etc/config $(1)/etc/orbyt-proxy $(1)/etc/uci-defaults \
		$(1)/lib/functions $(1)/lib/upgrade/keep.d $(1)/usr/share/orbyt-proxy
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/bin/orbyt-proxy $(1)/usr/bin/
	$(INSTALL_CONF) ./files/orbyt-proxy/etc/config/orbyt-proxy $(1)/etc/config/
	chmod 0700 $(1)/etc/orbyt-proxy
	$(INSTALL_BIN) ./files/orbyt-proxy/etc/uci-defaults/83-orbyt-proxy $(1)/etc/uci-defaults/
	$(INSTALL_DATA) ./files/orbyt-proxy/lib/functions/*.sh $(1)/lib/functions/
	$(INSTALL_DATA) ./files/orbyt-proxy/lib/upgrade/keep.d/orbyt-proxy $(1)/lib/upgrade/keep.d/
	$(INSTALL_DATA) ./files/orbyt-proxy/usr/share/orbyt-proxy/*.toml $(1)/usr/share/orbyt-proxy/
endef

$(eval $(call BuildPackage,orbyt-terminal))
$(eval $(call BuildPackage,orbyt-discovery))
$(eval $(call BuildPackage,orbyt-proxy))
