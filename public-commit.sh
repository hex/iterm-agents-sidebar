# The one way a commit for the public repo is made, sourced by release.sh and
# phone-builds.sh. Its tree is main's minus .cs/, with the mirror's own
# .gitignore; it carries nothing personal; it is signed with the release key
# under the public identity and checked against public's release-signers.
# Each function exits with an error on a refusal, so a caller's EXIT trap runs.

public_name="hex"
public_email="88922+hex@users.noreply.github.com"
remote="github"

# Git reads each object as stored, never through a local replacement
# (refs/replace/): a push sends the objects themselves, so a run judges what
# the remote will get.
export GIT_NO_REPLACE_OBJECTS=1

# The release key. Every commit on the mirror is signed with it, and the
# panel's Update takes only commits signed by a key in release-signers. The
# default is a public key, so git signs through the ssh-agent holding the
# private half (Bitwarden's; point SSH_AUTH_SOCK at it); a private key file
# works too.
signing_key="${RELEASE_SIGNING_KEY:-$HOME/.ssh/release-signing.pub}"

# Sets destination: the one URL of $remote, which a run reads and pushes alike.
# A push URL other than that URL, or a second URL, could take a push somewhere
# the run never read, so either stops it. So does a url.<base>.insteadOf or
# pushInsteadOf rule whose base starts that URL: git applies it to a URL given
# on its command line, as the run gives this one, and a push rule only to a
# push. The URLs are read from git config as written, since git remote get-url
# hands back a URL a rule has already rewritten.
require_one_destination() {
  local urls push_urls rules
  urls="$(configured "remote.$remote.url")" || exit 1
  push_urls="$(configured "remote.$remote.pushurl")" || exit 1
  case "$urls" in *$'\n'*) urls="" ;; esac
  if [ -z "$urls" ] || { [ -n "$push_urls" ] && [ "$push_urls" != "$urls" ]; }; then
    echo "error: $remote must have one URL, the same for fetch and push" >&2
    exit 1
  fi
  destination="$urls"
  # A line "rewritten" for each rule that matches, then git config's status,
  # which is 1 when there is no rule at all.
  rules="$(git config -z --get-regexp '^url\..*\.(push)?insteadof$' | rewriting_rules; echo "git config exit ${PIPESTATUS[0]}")"
  case "$rules" in
    *rewritten*)
      echo "error: a url.<base>.insteadOf or pushInsteadOf rule rewrites $remote's URL, so git could read or push elsewhere; remove the rule and re-run" >&2
      exit 1 ;;
    "git config exit 0"|"git config exit 1") ;;
    *) echo "error: could not read git's URL rules ($rules)" >&2
       exit 1 ;;
  esac
}

# Prints each value git config holds for the key $1, a line each; a key with
# none prints nothing, and git config failing otherwise fails.
configured() {
  local status=0
  git config --get-all "$1" || status=$?
  if [ "$status" != 0 ] && [ "$status" != 1 ]; then
    echo "error: could not read $1 (git config exit $status)" >&2
    return 1
  fi
}

# Prints "rewritten" for each url.<base>.insteadOf or pushInsteadOf rule, as
# git config -z prints them on stdin, whose base starts $destination.
rewriting_rules() {
  local entry
  while IFS= read -r -d '' entry; do
    case "$destination" in "${entry#*$'\n'}"*) echo rewritten ;; esac
  done
}

# Grafts change the parents git shows for a commit, and so the history a run
# judges, though a push never sends them, and GIT_NO_REPLACE_OBJECTS leaves
# them in force; a run stops while git would read any.
require_no_grafts() {
  local grafts
  grafts="$(git rev-parse --git-path info/grafts)" || exit 1
  if [ -e "$grafts" ] || [ -L "$grafts" ]; then
    echo "error: git reads grafts from $grafts, which change the history it shows; remove them and re-run" >&2
    exit 1
  fi
}

require_signing_key() {
  [ -f "$signing_key" ] || { echo "error: no release key at $signing_key (set RELEASE_SIGNING_KEY)" >&2; exit 1; }
}

# Sets tree: the public tree of the commit $1 names, main's minus the session
# files, with the mirror's own .gitignore (which ignores .cs/ rather than
# carrying it).
make_public_tree() {
  local index
  index="$(mktemp)"
  rm -f "$index"
  export GIT_INDEX_FILE="$index"
  git read-tree "$1"
  git rm -q --cached -r --ignore-unmatch .cs
  git update-index --cacheinfo "100644,$(git rev-parse public:.gitignore),.gitignore"
  tree="$(git write-tree)"
  unset GIT_INDEX_FILE
  rm -f "$index"
}

# Nothing personal leaves the machine. The check reads every file of $tree,
# binary ones as text, the target of each symbolic link, every path name in it, and each text given to it as a
# pair of arguments, a label and the text (a commit message, a release page),
# and it stops the run on any of these:
# - an email address, at any domain whose last label has a letter, in any
#   case. Its part before the @ is every ASCII letter, digit and mark an
#   address may hold there unquoted (RFC 5322's atext) and the dot. Each
#   address found is judged alone and whole, so one that passes hides nothing
#   beside it, and one that ends in an address that would pass does not. Only these pass: git@github.com (ssh's user, as in
#   git@github.com:owner/repo), an address at users.noreply.github.com
#   (GitHub's public stand-in for one), one at example.com or example.org
#   (fixtures), and an image's scale, as in icon_16x16@2x.png.
# - a URL with a user name or a password before its host, whether or not a
#   scheme comes before its two slashes.
# - a secret: a GitHub token (ghp_, gho_, ghu_, ghs_, ghr_ or github_pat_ and
#   at least 20 letters or digits), a Slack one (xoxa-, xoxb-, xoxp-, xoxr- or
#   xoxs- and at least 10), an AWS key id (AKIA or ASIA and 16 capitals or
#   digits), an API key (sk- and at least 20 letters, digits, - or _, as in
#   sk-ant-, after no letter, digit, - or _) or the line that starts a private
#   key (BEGIN, any words, PRIVATE KEY, after five dashes).
# - a scrub word: each word of RELEASE_SCRUB, split at spaces, and each line
#   of .cs/local/release-scrub, less one carriage return at its end, but
#   blank ones and those starting with #, matched as written, as a whole word in any case (fixtures use jane, john
#   and x, so home paths in them pass).
# A search that fails, or complains about what it read, stops the run too. The
# refusal names where each hit is and its kind, never the text it found.
address="[[:alnum:]!#\$%&'*+/=?^_\`{|}~.-]+@[[:alnum:]-]+(\.[[:alnum:]-]+)*\.[[:alnum:]-]*[[:alpha:]][[:alnum:]-]*"
address_passes='git@github\.com|[^@]+@users\.noreply\.github\.com|[^@]+@example\.(com|org)|[^@]+@[0-9]+x\.(png|jpe?g|gif|svg|pdf|heic|webp)'
credentials="([[:alpha:]][[:alnum:]+.-]*:)?//[[:alnum:]._~%!\$&'()*+,;=:-]+@[[:alnum:].-]*"
secret='gh[pousr]_[[:alnum:]]{20,}|github_pat_[[:alnum:]_]{20,}|xox[abprs]-[[:alnum:]-]{10,}|(AKIA|ASIA)[A-Z0-9]{16}|(^|[^[:alnum:]_-])sk-[[:alnum:]_-]{20,}|-----BEGIN [A-Z0-9 ]*PRIVATE KEY'

require_nothing_personal() {
  local scrub=() entry list hits names label text
  set -f
  for entry in ${RELEASE_SCRUB:-}; do scrub+=(-e "$entry"); done
  set +f
  if scrub_list_present; then
    list="$(cat .cs/local/release-scrub)" || { echo "error: could not read .cs/local/release-scrub" >&2; exit 1; }
    while IFS= read -r entry; do
      entry="${entry%$'\r'}"
      case "$entry" in ''|'#'*) ;; *) scrub+=(-e "$entry") ;; esac
    done <<EOF
$list
EOF
  fi
  links_as_files
  hits="$(personal "the public tree" in_tree)" || exit 1
  names="$(git ls-tree -r -z --name-only "$tree" | tr '\0' '\n')" || { echo "error: could not list $tree's path names" >&2; exit 1; }
  hits="$hits
$(personal "the public tree's path names" in_names)" || exit 1
  while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || { echo "error: require_nothing_personal takes a label and a text, $# left" >&2; exit 1; }
    label="$1" text="$2"
    shift 2
    hits="$hits
$(personal "$label" in_text)" || exit 1
  done
  hits="$(printf '%s\n' "$hits" | sed '/^$/d')"
  if [ -n "$hits" ]; then
    echo "error: something personal would be published; fix it and re-run:" >&2
    printf '%s\n' "$hits" >&2
    exit 1
  fi
}

# Succeeds when .cs/local/release-scrub is there, fails when it is not. A path
# the run cannot follow, a folder on it the run may not search or a link to
# nothing, stops the run: the list may hold words the run must not publish.
scrub_list_present() {
  local path="" part
  for part in .cs local release-scrub; do
    path="${path:+$path/}$part"
    if [ -L "$path" ] && [ ! -e "$path" ]; then
      echo "error: $path links to nothing" >&2
      exit 1
    fi
    [ -e "$path" ] || return 1
    if [ "$part" != release-scrub ] && { [ ! -d "$path" ] || [ ! -x "$path" ]; }; then
      echo "error: cannot search $path for .cs/local/release-scrub" >&2
      exit 1
    fi
  done
}

# Sets readable: $tree with each symbolic link made a file that holds the
# link's target, as git grep skips links. The target is read as written, never
# followed.
links_as_files() {
  local links index
  links="$(git ls-tree -r "$tree" | sed -n 's/^120000 /100644 /p')" || { echo "error: could not list $tree's links" >&2; exit 1; }
  readable="$tree"
  [ -n "$links" ] || return 0
  index="$(mktemp)" || { echo "error: could not read $tree's links: no file for an index" >&2; exit 1; }
  rm -f "$index"
  if ! GIT_INDEX_FILE="$index" git read-tree "$tree" \
     || ! printf '%s\n' "$links" | GIT_INDEX_FILE="$index" git update-index --index-info \
     || ! readable="$(GIT_INDEX_FILE="$index" git write-tree)"; then
    rm -f "$index"
    echo "error: could not read $tree's links" >&2
    exit 1
  fi
  rm -f "$index"
}

# Prints a line for each personal thing the search $2 finds in what $1 names:
# where it is, and its kind.
personal() {
  local what="$1" search="$2" found
  found="$(searched "$what" "$search" -i -E -e "$address")" || return 1
  judged "$found" "$address_passes" "an email address" || return 1
  found="$(searched "$what" "$search" -E -e "$credentials")" || return 1
  judged "$found" "" "a URL with a user name or password" || return 1
  found="$(searched "$what" "$search" -E -e "$secret")" || return 1
  judged "$found" "" "a secret" || return 1
  [ "${#scrub[@]}" != 0 ] || return 0
  found="$(searched "$what" "$search" -i -w -F "${scrub[@]}")" || return 1
  judged "$found" "" "a scrub word" || return 1
}

# Prints the records the search "$@" finds. Finding nothing is no failure; a
# search that fails, or says anything on stderr, fails, naming what it read:
# git grep exits 1, as for no match, on a file it cannot read.
searched() {
  local what="$1" errors status=0
  shift
  errors="$(mktemp)" || { echo "error: could not scan $what: no file for what the search says" >&2; return 1; }
  "$@" 2>"$errors" || status=$?
  if [ "$status" != 0 ] || [ -s "$errors" ]; then
    echo "error: could not scan $what:" >&2
    if [ -s "$errors" ]; then sed 's/^/  /' "$errors" >&2; else echo "  the search exited $status" >&2; fi
    rm -f "$errors"
    return 1
  fi
  rm -f "$errors"
}

# Prints where each record of $1 is, with the kind $3, but for those whose
# match, in lower case, the extended expression $2 matches whole.
judged() {
  passes="$2" kind="$3" LC_ALL=C awk '
    { n = index($0, "\t") }
    n > 0 && (ENVIRON["passes"] == "" || tolower(substr($0, n + 1)) !~ ("^(" ENVIRON["passes"] ")$")) {
      print "  " substr($0, 1, n - 1) ": " ENVIRON["kind"] }' <<EOF \
    || { echo "error: could not judge what the scan found" >&2; return 1; }
$1
EOF
}

# Succeeds when each step of the pipeline run just before, named in "$@" after
# the pipeline's statuses, $1, exited 0, but a grep exiting 1, for no match;
# names on stderr the step that did not.
steps_passed() {
  local statuses="$1" step status
  shift
  for status in $statuses; do
    step="$1"
    shift
    case "$step $status" in
      *" 0"|*"grep 1") ;;
      *) echo "$step exited $status" >&2
         return 1 ;;
    esac
  done
}

# The searches. Each takes grep's options and prints a record per match: where
# it is and the match, split by the first tab, as a match can hold a tab. in_tree reads $readable's files, in_names
# their paths, $names, a line each, and in_text $text, which $label names. A
# step of a search that fails fails the search.
in_tree() {
  LC_ALL=C git -c color.grep=never -c grep.column=false grep -z -a -n -o "$@" "$readable" -- . | tr '\0' '\t' \
    | tree="$readable" LC_ALL=C awk -F '\t' '{ where = substr($1, length(ENVIRON["tree"]) + 2) ":" $2
                                           sub(/^[^\t]*\t[^\t]*\t/, ""); print where "\t" $0 }'
  steps_passed "${PIPESTATUS[*]}" "git grep" tr awk
}
in_names() {
  printf '%s\n' "$names" | LC_ALL=C grep -a -n -o "$@" \
    | names="$names" LC_ALL=C awk 'BEGIN { split(ENVIRON["names"], name, "\n") }
                                   { n = index($0, ":"); print name[substr($0, 1, n - 1)] " (its name)\t" substr($0, n + 1) }'
  steps_passed "${PIPESTATUS[*]}" printf grep awk
}
in_text() {
  printf '%s\n' "$text" | LC_ALL=C grep -a -n -o "$@" \
    | label="$label" LC_ALL=C awk '{ n = index($0, ":"); print ENVIRON["label"] ":" substr($0, 1, n - 1) "\t" substr($0, n + 1) }'
  steps_passed "${PIPESTATUS[*]}" printf grep awk
}

# Sets commit: $tree signed under the public identity, with the message $1;
# any further arguments go to commit-tree, such as -p and a parent.
sign_public_commit() {
  local message="$1"
  shift
  commit="$(GIT_AUTHOR_NAME="$public_name" GIT_AUTHOR_EMAIL="$public_email" \
            GIT_COMMITTER_NAME="$public_name" GIT_COMMITTER_EMAIL="$public_email" \
            git -c gpg.format=ssh -c user.signingkey="$signing_key" \
            commit-tree -S "$tree" "$@" -m "$message")"
}

# Judges $commit as the panel will judge a release: by the lists in public,
# the commit before the release. The first signed release has no such
# commit, so it is checked against its own; every install takes that one
# through the unsigned update before it.
require_public_signature() {
  local lists=public verify
  git cat-file -e public:release-signers 2>/dev/null || lists="$tree"
  verify="$(mktemp -d)"
  git show "$lists:release-signers" > "$verify/signers"
  git show "$lists:release-revoked" > "$verify/revoked"
  git -c gpg.ssh.allowedSignersFile="$verify/signers" -c gpg.ssh.revocationFile="$verify/revoked" \
      verify-commit "$commit" 2>/dev/null || {
    rm -rf "$verify"
    echo "error: the signed commit does not verify against $lists's release-signers" >&2
    exit 1
  }
  rm -rf "$verify"
}
