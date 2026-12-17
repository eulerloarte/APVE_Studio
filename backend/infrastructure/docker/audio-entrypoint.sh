#!/bin/sh
set -eu

# Docker Desktop's Windows bind exposes Linux mode bits that NLTK rejects.
# Stage the existing tokenizer tables under private Linux ownership.
punkt=tokenizers/punkt_tab/spanish
source="/var/lib/apve/model-source/nltk/$punkt"
target="$APVE_AUDIO_MODELS_DIR/nltk"
umask 077
mkdir -p "$target/$punkt"
for table in abbrev_types.txt collocations.tab ortho_context.tab sent_starters.txt; do
    install -m 0600 "$source/$table" "$target/$punkt/$table"
done
umask 022

exec "$@"
