# System tests: emulator, image extraction, network sandbox peers (the emulated
# ISP and internet, the services' peers), and the shared libraries that
# uv-managed Python and manylinux wheels expect in an FHS layout. The test
# environment holds the build's packages as well (environments.nix).
{ pkgs, unstable }:
let
  # Custom derivations absent from public binary caches: built once in CI's host
  # stage and imported into every emulation job.
  own = [
    # System emulator (aarch64-softmmu only, with patches/qemu)
    (import ./qemu.nix { pkgs = unstable; })
    # Local ACME test server (Let's Encrypt Pebble, with patches/pebble)
    (import ./pebble.nix { inherit pkgs; })
    # Release signing tools shared between the sign job and test-key runs
    (import ./sign-tools.nix { inherit pkgs; })
  ];
in
{
  inherit own;
  packages =
    own
    ++ [
      unstable.uv
      unstable.dtc
      unstable.ubootTools
    ]
    ++ (with pkgs; [
      stdenv.cc.cc.lib
      # EROFS image extraction; must stay at least as new as the tree's mkfs.erofs
      # (1.9.4+) to unpack compressed fragments
      erofs-utils
      # YAML/TOML reader used by scripts/lib/runs.sh in release and cache tests
      yq-go
      # Boot partition inspection (debugfs) and network namespace sandbox tools
      e2fsprogs
      iproute2
      iputils
      procps
      tcpdump
      dnsmasq
      # DHCP client for emulated LAN hosts; wrap only udhcpc so busybox does not
      # shadow coreutils inside the FHS environment
      (writeShellScriptBin "udhcpc" ''exec ${busybox}/bin/busybox udhcpc "$@"'')
      # Emulated ISP: user-mode PPPoE, IPv6 router advertisements, and DHCPv6-PD
      rp-pppoe
      ppp
      radvd
      kea
      # Emulated internet: SOCKS5 upstream exit and throughput probe
      microsocks
      iperf3
      # Service test peers: OCI registry and image client, Tailscale control
      # server and client, WireGuard userspace tools, and SMB client
      distribution
      skopeo
      headscale
      tailscale
      wireguard-tools
      samba
      # Private configuration encryption and history secret scanning
      sops
      age
      gitleaks
      # Device ucode interpreter and UCI library for host-side config-push tests
      (import ./ucode.nix { inherit pkgs; })
      uci
      # Headless browser driven by Playwright for LuCI web tests
      chromium
    ])
    ++ import ./ssh.nix { inherit pkgs; };
}
