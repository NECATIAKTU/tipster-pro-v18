#!/usr/bin/env bash
set -euo pipefail
ROOT="$PWD"
cp banko.html site/
for attempt in 1 2 3; do
  git fetch origin main
  WT="$RUNNER_TEMP/banko-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}-$attempt"
  git worktree add --detach "$WT" origin/main
  if python "$WT/gunun_bankolari.py" --site "$ROOT/site" --archive "$WT/banko_arsivi.json"; then
    git -C "$WT" add banko_arsivi.json
    if git -C "$WT" diff --cached --quiet || { git -C "$WT" -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m 'Gunun bankolari arsiv guncellemesi' && git -C "$WT" push origin HEAD:main; }; then
      cp "$WT/banko_arsivi.json" site/
      git worktree remove --force "$WT"
      exit 0
    fi
  fi
  git worktree remove --force "$WT"
done
rm -f site/banko_arsivi.json
git fetch origin main
if ! git show origin/main:banko_arsivi.json > site/banko_arsivi.json; then
  rm -f site/banko_arsivi.json
fi
exit 1
