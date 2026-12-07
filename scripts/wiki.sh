#!/bin/sh
# Print the current wikitext of a balatrowiki.org page, so rules are read from the source
# instead of from copies kept in docs/.   Usage: scripts/wiki.sh Castle   (or "The Pillar")
# curl is used because Python's urllib fails the site's TLS check on some machines.
set -eu
[ $# -ge 1 ] || { echo "usage: $0 <Page_Name>" >&2; exit 2; }
page=$(printf '%s' "$*" | sed 's/ /_/g')
exec curl -fsS "https://balatrowiki.org/w/${page}?action=raw"
