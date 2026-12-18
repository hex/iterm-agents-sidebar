#!/bin/bash
# Xcode Cloud runs this after it clones the repository, before it builds the
# app: it lets SwiftTerm's build plugin run, and names the team to sign with.
set -euo pipefail

# The defaults write below changes Xcode's settings for the whole Mac.
[ "${CI_XCODE_CLOUD:-}" = "TRUE" ] || {
  echo "ci_post_clone.sh: runs only on Xcode Cloud, where CI_XCODE_CLOUD is TRUE" >&2
  exit 1
}
[ -n "${DEVELOPMENT_TEAM_ID:-}" ] || { echo "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not set; add it to the workflow's environment in App Store Connect" >&2; exit 1; }
[[ "$DEVELOPMENT_TEAM_ID" =~ ^[A-Z0-9]{10}$ ]] || {
  # The counts say what the value holds instead, without printing it.
  capitals="${DEVELOPMENT_TEAM_ID//[^[:upper:][:digit:]]/}"
  lowercase="${DEVELOPMENT_TEAM_ID//[^[:lower:]]/}"
  spaces="${DEVELOPMENT_TEAM_ID//[^[:space:]]/}"
  others=$(( ${#DEVELOPMENT_TEAM_ID} - ${#capitals} - ${#lowercase} - ${#spaces} ))
  echo "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not a team id (10 capital letters and digits); its ${#DEVELOPMENT_TEAM_ID} characters are" \
    "${#capitals} capital letters or digits, ${#lowercase} lowercase letters, ${#spaces} spaces or line ends and $others others" >&2
  exit 1
}

# The app carries the sidebar's version, read from the repository's VERSION.
phone_app="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$phone_app/../VERSION" ] || { echo "ci_post_clone.sh: the repository has no VERSION file" >&2; exit 1; }
version="$(cat "$phone_app/../VERSION")"
[[ "$version" =~ ^[0-9]{4}\.[0-9]{1,2}\.[0-9]+$ ]] || {
  echo "ci_post_clone.sh: VERSION is not a sidebar version (year.month.number): ${version//$'\n'/ }" >&2
  exit 1
}

# SwiftTerm runs a build-tool plugin, which Xcode runs on a build machine only
# with this set; a command-line build passes -skipPackagePluginValidation
# instead. The key is spelled as Xcode spells it.
defaults write com.apple.dt.Xcode IDESkipPackagePluginFingerprintValidatation -bool YES

# App.xcconfig includes the git-ignored Local.xcconfig for the signing team
# and the version.
printf 'DEVELOPMENT_TEAM = %s\nMARKETING_VERSION = %s\n' "$DEVELOPMENT_TEAM_ID" "$version" > "$phone_app/Local.xcconfig"
