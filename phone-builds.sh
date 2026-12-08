#!/bin/bash
# Publish main's public tree to the branch phone-builds of the public repo,
# where Xcode Cloud builds the phone app for TestFlight. No release: no
# version bump, no tag, no release page, and main, public and the public
# repo's main stay as they are.
#
#   ./phone-builds.sh
#
# The tree, the check for personal words, the signature and the identity are
# a release's (public-commit.sh). Each run adds one commit on top of the
# branch's tip as the public repo has it; the first has no parent, so the
# branch shares no history with the public repo's main, and a tip that shares
# any is refused. A tree the branch
# already carries adds nothing, so Xcode Cloud spends no build on it. The
# tests do not run: Xcode Cloud builds only the app, and the tests run
# elsewhere.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$repo"
source ./public-commit.sh
branch="phone-builds"

require_signing_key
require_no_grafts
[ "$(git branch --show-current)" = "main" ] || { echo "error: run from main" >&2; exit 1; }
[ -z "$(git status --porcelain -- . ':!.cs')" ] || { echo "error: uncommitted changes" >&2; exit 1; }
git rev-parse -q --verify public >/dev/null || { echo "error: no local branch 'public'" >&2; exit 1; }
require_one_destination

message="Phone build of main $(git rev-parse --short=12 main)"
make_public_tree main
require_nothing_personal "the commit message" "$message"

# The tip as the public repo has it: a local branch could lag behind a push
# that landed though it reported a failure, and every push after it would
# then be refused.
found=0
git ls-remote --exit-code "$destination" "refs/heads/$branch" >/dev/null || found=$?
tip=""
if [ "$found" = 0 ]; then
  git fetch -q --no-tags "$destination" "+refs/heads/$branch:refs/remotes/$remote/$branch" "+refs/heads/main:refs/remotes/$remote/main"
  tip="$(git rev-parse "refs/remotes/$remote/$branch")"
  # No tag comes with it: release.sh numbers a release from the local tags.
  # A tip that shares any history with the public main could carry unreleased
  # code into it by a fast-forward, so it is refused, even when it already
  # carries this tree. A shallow repository lacks the history that would show
  # it, so it is refused before the comparison.
  shallow="$(git rev-parse --is-shallow-repository)"
  if [ "$shallow" != false ]; then
    echo "error: this repository is shallow, so it cannot tell what $branch on $remote shares with $remote's main; run git fetch --unshallow and re-run" >&2
    exit 1
  fi
  shared=0
  git merge-base "$tip" "refs/remotes/$remote/main" >/dev/null || shared=$?
  case "$shared" in
    0) echo "error: $branch on $remote shares history with $remote's main; remove the branch there and re-run" >&2
       exit 1 ;;
    1) ;;
    *) echo "error: could not compare $branch with $remote's main (git merge-base exit $shared)" >&2
       exit 1 ;;
  esac
  if [ "$(git rev-parse "$tip^{tree}")" = "$tree" ]; then
    echo "$branch already carries main's public tree at $(git rev-parse --short "$tip"); nothing pushed"
    exit 0
  fi
elif [ "$found" != 2 ]; then
  echo "error: could not ask $remote for $branch (git ls-remote exit $found)" >&2
  exit 1
fi

if [ -n "$tip" ]; then sign_public_commit "$message" -p "$tip"; else sign_public_commit "$message"; fi
require_public_signature
git push -q --no-follow-tags "$destination" "$commit:refs/heads/$branch"
echo "pushed $(git rev-parse --short "$commit") to $branch on $remote"
