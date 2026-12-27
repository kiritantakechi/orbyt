# pnpm.mk: host pnpm runner backed by the Node toolchain from flake.nix.
# Before including this file (after OpenWrt's package makefiles), set
# PNPM_VERSION, PNPM_HASH, PNPM_BIN, and PNPM_BUILD_DIR, and add pnpm.mk to
# PKG_FILE_DEPENDS. Call Pnpm/Install during prepare and invoke $(PNPM) to build.

define Download/pnpm
  FILE:=pnpm-$(PNPM_VERSION).tgz
  URL:=https://registry.npmjs.org/pnpm/-/
  HASH:=$(PNPM_HASH)
endef
$(eval $(call Download,pnpm))

PNPM_DIR:=$(PNPM_BUILD_DIR)/.pnpm
# Share the content-addressed pnpm store under DL_DIR across rebuilds while
# keeping transient caches and state inside the package build directory.
PNPM_ENV:= \
	PATH="$(PNPM_DIR)/bin:$(PATH)" \
	CI=true \
	pnpm_config_store_dir=$(DL_DIR)/pnpm-store \
	pnpm_config_cache_dir=$(PNPM_BUILD_DIR)/.pnpm-cache \
	pnpm_config_update_notifier=false \
	XDG_CACHE_HOME=$(PNPM_BUILD_DIR)/.cache \
	XDG_DATA_HOME=$(PNPM_BUILD_DIR)/.local/share \
	XDG_STATE_HOME=$(PNPM_BUILD_DIR)/.local/state \
	SOURCE_DATE_EPOCH=$(SOURCE_DATE_EPOCH)
PNPM:=cd $(PNPM_BUILD_DIR) && $(PNPM_ENV) pnpm

# Unpack pnpm and expose its CLI entry point under $(PNPM_DIR)/bin/pnpm.
define Pnpm/Install
	mkdir -p $(PNPM_DIR)/bin
	tar -xzf $(DL_DIR)/pnpm-$(PNPM_VERSION).tgz -C $(PNPM_DIR)
	ln -sf ../package/$(PNPM_BIN) $(PNPM_DIR)/bin/pnpm
endef
