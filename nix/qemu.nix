# The emulator: QEMU for aarch64 guests only, without the display, audio and
# storage backends the tests never use, and with the fixes in patches/qemu
# (sdhci-pci lost its BAR on loadvm, which the tests do between every two).
{ pkgs }:
(pkgs.qemu.override {
  minimal = true;
  enableTools = true;
  # option ROMs, which PCI devices such as virtio-net-pci load
  enableBlobs = true;
  hostCpuTargets = [ "aarch64-softmmu" ];
}).overrideAttrs
  (old: {
    patches = (old.patches or [ ]) ++ pkgs.lib.filesystem.listFilesRecursive ../patches/qemu;
  })
