# images: the images that a Pod's declaration names for its containers, one a
# line, so that orbyt-containers pulls them before it replaces the Pod. It reads
# the block style that declarations are written in; an image it does not see, as
# one in flow style, is pulled when podman plays the Pod.

# word(text): a scalar without its quotes and its comment, or nothing when it is
# more than one word.
function word(text) {
	sub(/[[:space:]]+(#.*)?$/, "", text)
	if (text ~ /^"[^"[:space:]]+"$/ || text ~ /^'[^'[:space:]]+'$/)
		return substr(text, 2, length(text) - 2)
	return text ~ /^["']|[[:space:]]/ ? "" : text
}

BEGIN { block = edge = -1 }

/^[[:space:]]*$/ { next }

{
	match($0, /^ */)
	start = column = RLENGTH
	text = substr($0, start + 1)
}

# The lines of a block scalar are deeper than its key.
block >= 0 && start > block { next }

{ block = -1 }

text ~ /^#/ { next }

# An item's first key stands after its dash.
{ item = match(text, /^-([[:space:]]+|$)/) }

item {
	column += RLENGTH
	text = substr(text, RLENGTH + 1)
}

text ~ /(^|:[[:space:]]+)[|>][-+0-9]*([[:space:]]+#.*)?$/ {
	block = text ~ /^[|>]/ ? start : column
}

# A list of containers, its dashes at the column `edge`, ends at a line before
# them, or beside them without one.
edge >= 0 && (start < edge || (start == edge && !item)) { edge = -1 }

edge < 0 && text ~ /^(containers|initContainers|ephemeralContainers):[[:space:]]*(#.*)?$/ {
	edge = column
	first = 1
	next
}

edge >= 0 && item && (first || start == edge) {
	edge = start
	first = 0
	key = -1
}

# A container's keys stand at the column of its first.
edge >= 0 && key < 0 && text !~ /^(#|$)/ { key = column }

edge >= 0 && column == key && block < 0 && sub(/^image:[[:space:]]+/, "", text) {
	image = word(text)
	if (image != "") print image
}
