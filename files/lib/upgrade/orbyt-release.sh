# Require every upgrade image to carry a valid signature from /etc/usign/keys
# (installed by orbyt-keyring). sysupgrade verifies the signature via ucert and
# rejects unsigned or tampered images even when forced (-F), as orbyt-ab's image
# check marks them broken.
# shellcheck shell=sh disable=SC2034 # read by fwtool_check_signature
REQUIRE_IMAGE_SIGNATURE=1
