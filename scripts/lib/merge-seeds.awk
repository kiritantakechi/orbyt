# merge-seeds: merge seed files in order, retaining only the final line that
# sets each option (CONFIG_X=... or "# CONFIG_X is not set") in place. A line
# CONFIG_X+="text" appends text to an existing quoted string value, emitting
# CONFIG_X="value text"; appending to an unset or non-string option is an error.
# Only quoted values append, so package names containing "+" (CONFIG_PACKAGE_g++=y)
# remain plain assignments. Comments and blank lines are preserved
# (scripts/lib/seeds.sh: merge_seeds).

function appends(text) {
	return text ~ /^CONFIG_[^= ]+\+="/
}

function option(text) {
	if (appends(text)) { sub(/\+=".*/, "", text); return text }
	if (text ~ /^CONFIG_[^= ]+=/) { sub(/=.*/, "", text); return text }
	if (text ~ /^# CONFIG_[^ ]+ is not set$/) { split(text, word, " "); return word[2] }
	return ""
}

function quoted(text) {
	return text ~ /^".*"$/
}

{
	line[NR] = $0
	name = option($0)
	if (name == "") next
	if (appends($0)) {
		appended = substr($0, index($0, "+=\"") + 2)
		if (!quoted(value[name]) || !quoted(appended)) {
			printf "merge-seeds: %s: %s appends to no string value\n", FILENAME, name >"/dev/stderr"
			failed = 1
			exit 1
		}
		line[NR] = name "=" substr(value[name], 1, length(value[name]) - 1) substr(appended, 2)
	}
	value[name] = $0 ~ /^#/ ? "" : substr(line[NR], index(line[NR], "=") + 1)
	last[name] = NR
}

END {
	if (failed) exit 1
	for (i = 1; i <= NR; i++) {
		name = option(line[i])
		if (name == "" || last[name] == i) print line[i]
	}
}
