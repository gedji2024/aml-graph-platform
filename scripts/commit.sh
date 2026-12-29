#!/usr/bin/env bash
# Commit staged changes with the project's AI-assistance trailer.
set -euo pipefail
git commit -q -m "$1" -m "Co-authored-by: Perplexity <noreply@perplexity.ai>"
git log --oneline -1
