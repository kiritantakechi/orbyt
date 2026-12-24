# empty-kmods: of the packages a configuration selects, the kernel modules whose
# package is empty, each by the option line that selects it
# (scripts/lib/kmods.sh: empty_kmods). Its arguments: the built kernel's
# configuration, OpenWrt's package metadata (tmp/.packageinfo) and the
# configuration (.config).
# A kmod names in Kernel-Config the kernel's symbols it takes: a plain one, on
# when the kernel has it as a module or built in, and one with the value it asks
# for (CONFIG_X=y), which says nothing of the module. include/kernel.mk packs
# nothing when the kmod names plain symbols and none of them is on. A symbol may
# carry the kernel versions it is for (CONFIG_X@ge6.12).

FILENAME == ARGV[1] {
	if ($0 ~ /^CONFIG_[^=]+=[ym]$/)
		on[substr($0, 1, length($0) - 2)] = 1
	next
}

FILENAME == ARGV[2] {
	if (/^Package: /)
		name = $2
	else if (/^Kernel-Config: /) {
		plain = present = 0
		for (i = 2; i <= NF; i++) {
			if ($i ~ /=/) continue
			sub(/@.*/, "", $i)
			plain++
			if ($i in on) present++
		}
		if (plain && !present) empty[name] = 1
	}
	next
}

/^CONFIG_PACKAGE_[^=]+=[ym]$/ {
	package = substr($0, length("CONFIG_PACKAGE_") + 1)
	sub(/=[ym]$/, "", package)
	if (package in empty) print
}
