#!/bin/bash
# Compare HEAD with the upstream master and keep one issue up to date about it.
# Needs GH_TOKEN, GH_REPO and UPSTREAM (owner/name).
set -euo pipefail

TITLE="Novità dal progetto originale"
MAX=50

git fetch --quiet --no-tags "${UPSTREAM_URL:-https://github.com/$UPSTREAM.git}" master
new=$(git rev-parse FETCH_HEAD)
count=$(git rev-list --count --no-merges "HEAD..$new")

# The issue is recognized by its title and by having been opened by this workflow.
issue=$(gh api "repos/$GH_REPO/issues?state=open&creator=github-actions%5Bbot%5D&per_page=100" \
  --jq "[.[] | select(.title == \"$TITLE\" and .pull_request == null)][0].number // empty")

if [ "$count" -eq 0 ]; then
  echo "Nothing new upstream."
  if [ -n "$issue" ]; then
    gh api -X POST "repos/$GH_REPO/issues/$issue/comments" \
      -f body="Il fork ora contiene tutte le novità: chiudo la segnalazione." --silent
    gh api -X PATCH "repos/$GH_REPO/issues/$issue" -f state=closed --silent
  fi
  exit 0
fi

body=$(mktemp)
{
  echo "Il progetto originale ha **$count** commit che questo fork non ha ancora."
  echo
  # In a code block, so names and #numbers in the subjects notify nobody.
  echo '~~~text'
  git log --no-merges --max-count="$MAX" --date=short --format='%ad  %h  %s' "HEAD..$new" | sed 's/~~~/~ ~ ~/g'
  echo '~~~'
  if [ "$count" -gt "$MAX" ]; then
    echo
    echo "Sono elencati i $MAX più recenti."
  fi
  echo
  # Dry run of the merge: it writes no commit and changes no file.
  if conflicts=$(git merge-tree --write-tree --name-only --no-messages HEAD "$new"); then
    echo "Prova di unione: **nessun conflitto**. Va comunque provata con i test."
  else
    status=$?
    [ "$status" -eq 1 ] || exit "$status"
    echo "Prova di unione: **conflitti da valutare a mano** in:"
    echo
    echo '~~~text'
    echo "$conflicts" | tail -n +2 | sort -u
    echo '~~~'
  fi
  echo
  echo "Ultimo commit dell'originale: \`$new\`. Niente è stato unito in automatico."
} > "$body"

if [ -z "$issue" ]; then
  gh api -X POST "repos/$GH_REPO/issues" -f title="$TITLE" -F body=@"$body" --jq .html_url
elif known=$(gh api "repos/$GH_REPO/issues/$issue" --jq '.body // ""') && [[ "$known" == *"$new"* ]]; then
  echo "Issue #$issue already covers $new."
else
  gh api -X PATCH "repos/$GH_REPO/issues/$issue" -F body=@"$body" --silent
  # An edit notifies nobody, a comment does.
  gh api -X POST "repos/$GH_REPO/issues/$issue/comments" \
    -f body="Ci sono altre novità: ora i commit mancanti sono $count. Ho aggiornato l'elenco qui sopra." --silent
fi
