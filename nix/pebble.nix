# The tests' ACME server: Pebble with the fixes in patches/pebble (at
# PEBBLE_AUTHZREUSE=0 it reused one valid authorization in 100, so an order went
# without its challenge; an ARI renewal of a certificate whose serial has its
# top bit set found no certificate to replace, so one renewal in 256 failed).
{ pkgs }:
pkgs.pebble.overrideAttrs (old: {
  patches = (old.patches or [ ]) ++ pkgs.lib.filesystem.listFilesRecursive ../patches/pebble;
})
