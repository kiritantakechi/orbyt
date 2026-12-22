# pnpm.mk: the pnpm a web UI builds with (honk-datapath D3, sing-box-backend
# D10), run by the Node of flake.nix. A package names the version its source's
# packageManager does, PNPM_VERSION, that archive's hash, PNPM_HASH, the
# command in it, PNPM_BIN, and its build directory, PNPM_BUILD_DIR, before it
# includes this after OpenWrt's own makefiles; its PKG_FILE_DEPENDS names this
# file. Its preparation then calls Pnpm/Install, and it builds with $(PNPM).

define Download/pnpm
  FILE:=pnpm-$(PNPM_VERSION).tgz
  URL:=https://registry.npmjs.org/pnpm/-/
  HASH:=$(PNPM_HASH)
endef
$(eval $(call Download,pnpm))

PNPM_DIR:=$(PNPM_BUILD_DIR)/.pnpm
# pnpm's package store sits with the other downloads, so that a rebuild fetches
# no package the lockfile already pinned; its cache and state stay in the build.
# pnpm reads its settings from pnpm_config_*. It still asks the registry for
# each package's metadata, to hold back releases younger than its, or the
# source's, minimumReleaseAge.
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

# pnpm's command, linked as a package manager installs it.
define Pnpm/Install
	mkdir -p $(PNPM_DIR)/bin
	tar -xzf $(DL_DIR)/pnpm-$(PNPM_VERSION).tgz -C $(PNPM_DIR)
	ln -s ../package/$(PNPM_BIN) $(PNPM_DIR)/bin/pnpm
endef
