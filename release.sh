#!/bin/bash
# Cut a release: number it YYYY.M.BUILD, commit it on main, and publish it
# to the public mirror as one squashed, tagged commit.
#
# main is never pushed. The mirror is a
# separate lineage on the local branch `public`: each release adds one commit
# there whose tree is main's tree minus .cs/, under the public identity. BUILD
# counts releases within the month, from the tags already on the mirror, so
# the number never needs a hand.
#
#   ./release.sh "What changed, in one line" [notes.md]
#
# It ends with a GitHub release page carrying that line, the notes file's
# Markdown when one is given, and a compare link, made with gh. The summary
# and the page, as gh is given it, are checked for personal words as the
# public tree is, before anything is pushed.
#
# RELEASE_SCRUB, when set, is a space-separated list of words the public tree
# must not contain (names, hostnames); the release stops on a hit. The file
# .cs/local/release-scrub, when present, holds more of them, one per line, so
# a release never depends on remembering the list: .cs/ is never committed.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$repo"
source ./public-commit.sh
summary="${1:-}"
[ -n "$summary" ] || { echo "usage: ./release.sh \"one-line summary\" [notes.md]" >&2; exit 1; }
version_prefix='^ *v?[0-9]+[.][0-9]+'
if [[ $summary =~ $version_prefix ]]; then
  echo "error: the summary starts with a version number; release.sh puts the version before it itself" >&2
  exit 1
fi
notes_file="${2:-}"
details=""
if [ -n "$notes_file" ]; then
  [ -f "$notes_file" ] || { echo "error: no notes file at $notes_file" >&2; exit 1; }
  details="$(cat "$notes_file")"
fi

require_signing_key
require_no_grafts

[ "$(git branch --show-current)" = "main" ] || { echo "error: release from main" >&2; exit 1; }
[ -z "$(git status --porcelain -- . ':!.cs')" ] || { echo "error: uncommitted changes" >&2; exit 1; }
git rev-parse -q --verify public >/dev/null || { echo "error: no local branch 'public'" >&2; exit 1; }
require_one_destination

# The repository's owner and name, from a URL on github.com alone, where gh
# makes the release page: a tag pushed anywhere else would be released where
# its page is not. The page's links are made from them, never from the
# remote's URL, which can carry a user name or password. The @ of ssh's user
# is spelled [@], so the check for personal words finds no user name here.
repository="$(printf '%s\n' "$destination" \
  | sed -n -E 's#^(https://github\.com/|ssh://git[@]github\.com/|git[@]github\.com:)([[:alnum:]][[:alnum:]-]*/[[:alnum:]_.-]+)/?$#\2#p' \
  | sed -E 's#\.git$##')"
case "$repository" in
  ''|*/|*/.|*/..)
    echo "error: $remote must be a repository on github.com: https://github.com/<owner>/<name>, or git@github.com:<owner>/<name> with or without ssh://" >&2
    exit 1 ;;
esac
page="https://github.com/$repository"

# The public main as $remote has it. The release goes on top of that commit,
# and only while public is that commit: a commit on public that $remote's
# main lacks would go out with the push, never checked.
listed="$(git ls-remote "$destination" refs/heads/main)" \
  || { echo "error: could not ask $remote for its main" >&2; exit 1; }
remote_main="$(printf '%s\n' "$listed" | awk '$2 == "refs/heads/main" { print $1 }')"
[ -n "$remote_main" ] || { echo "error: $remote has no main to release onto" >&2; exit 1; }
if [ "$(git rev-parse public)" != "$remote_main" ]; then
  echo "error: public is $(git rev-parse public) but $remote's main is $remote_main; make public $remote's main and re-run" >&2
  exit 1
fi

# The number: this month's count of tags on the mirror, plus one. The month
# has no leading zero; tags before 2026.9.43 had one, so both are counted.
month="$(date +%Y).$(( 10#$(date +%m) ))"
padded="$(date +%Y.%m)"
last="$( { git tag -l "v$month.*" | sed "s/^v$month\.//"
          git tag -l "v$padded.*" | sed "s/^v$padded\.//"; } | sort -n | tail -1)"
version="$month.$(( ${last:-0} + 1 ))"

echo "release $version"

# Until the push lands, any exit (a failed step, a push the remote never
# took, Ctrl-C) takes everything back: the bump on main, public, the local
# tag, the check worktree. Otherwise a re-run counts the unpushed tag and skips a number.
public_before="$(git rev-parse public)"
bumped=0; published=0; pushing=0; check=""; tag_object=""
take_back() {
  [ "$published" = 1 ] && return
  unset GIT_INDEX_FILE
  # A push can land and still exit non-zero (a dropped connection). Once it
  # has started, the remote decides, by object id: this run's tag and commit
  # there are a public release, and a remote that cannot be asked, or holds
  # only one of them, may hold one, so none of these is taken back. Another
  # tag of this version there is another release's, which took the number.
  if [ "$pushing" = 1 ]; then
    found=0
    listed="$(git ls-remote "$destination" "refs/tags/v$version" refs/heads/main)" || found=$?
    if [ "$found" != 0 ]; then
      echo "could not check $remote for v$version (git ls-remote exit $found): kept the tag, public and the bump; check $remote before re-running" >&2
      return
    fi
    remote_tag="$(printf '%s\n' "$listed" | awk -v ref="refs/tags/v$version" '$2 == ref { print $1 }')"
    remote_head="$(printf '%s\n' "$listed" | awk '$2 == "refs/heads/main" { print $1 }')"
    if [ "$remote_tag" = "$tag_object" ] && [ "$remote_head" = "$commit" ]; then
      echo "v$version is on $remote although the push reported a failure: kept the tag, public and the bump; make the release page by hand" >&2
      return
    fi
    if [ "$remote_tag" = "$tag_object" ] || [ "$remote_head" = "$commit" ]; then
      echo "$remote holds part of v$version although the push was atomic: kept the tag, public and the bump; check $remote before re-running" >&2
      return
    fi
    if [ -n "$remote_tag" ]; then
      echo "v$version on $remote is another release's tag: two releases took this version; took back the tag, public and the bump; make public $remote's main and re-run" >&2
    fi
  fi
  if [ -n "$check" ]; then
    git worktree remove --force "$check" 2>/dev/null || true
    git branch -q -D "release-check-$version" 2>/dev/null || true
  fi
  git tag -d "v$version" >/dev/null 2>&1 || true
  git branch -q -f public "$public_before"
  if [ "$bumped" = 1 ]; then git reset -q --hard HEAD~1; fi
}
trap take_back EXIT
trap 'exit 130' INT TERM

# The bump on main.
echo "$version" > VERSION
python3 - "$version" <<'PY'
import json, sys
path = "plugin/.claude-plugin/plugin.json"
manifest = json.load(open(path))
manifest["version"] = sys.argv[1]
json.dump(manifest, open(path, "w"), indent=2)
open(path, "a").write("\n")
PY
git add VERSION plugin/.claude-plugin/plugin.json
git commit -q -m "Release $version

$summary"
bumped=1

make_public_tree main
# The release page: the summary, the notes, and what changed since the
# release before. It is checked exactly as gh will publish it.
previous="$(git describe --tags --abbrev=0 public)"
notes="$summary
${details:+
$details
}
**Full changelog**: $page/compare/$previous...v$version"
require_nothing_personal "the summary" "$summary" "the release page" "$notes"

# The squashed commit, signed first: the agent asks for approval now, while
# whoever started the release is still watching, not after the test runs.
sign_public_commit "$version: $summary" -p "$remote_main"
require_public_signature
# Tested on main, then as the mirror will see it.
python3 -m pytest -q
check="$(mktemp -d)"
git worktree add -q --detach "$check" "$commit"
git -C "$check" checkout -q -b "release-check-$version"
( cd "$check" && python3 -m pytest -q )
git worktree remove --force "$check"
git branch -q -D "release-check-$version"

check=""

git branch -f public "$commit"
GIT_COMMITTER_NAME="$public_name" GIT_COMMITTER_EMAIL="$public_email" git tag -a "v$version" -m "$summary" "$commit"
tag_object="$(git rev-parse "refs/tags/v$version")"
pushing=1
# The lease takes main only from the commit read above, so a main that moved
# meanwhile, or went, stops the push.
git push -q --atomic --no-follow-tags --force-with-lease="refs/heads/main:$remote_main" \
  "$destination" "$commit:refs/heads/main" "v$version"
published=1
echo "published $version as $(git rev-parse --short "$commit") -> $remote"

# The release page, made from the notes checked above. The tag is already
# public, so a page that fails says how to make it by hand.
gh release create "v$version" --repo "github.com/$repository" --verify-tag --title "$version" --notes "$notes" >/dev/null || {
  echo "error: v$version is pushed but has no release page; make it with:" >&2
  echo "  gh release create v$version --repo github.com/$repository --verify-tag --title $version --notes-file <notes>" >&2
  exit 1
}
echo "release page: $page/releases/tag/v$version"
