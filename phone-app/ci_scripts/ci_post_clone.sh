#!/bin/bash
# Xcode Cloud runs this after it clones the repository, before it builds the
# app: it lets SwiftTerm's build plugin run, and names the team to sign with.
set -euo pipefail

# The defaults write below changes Xcode's settings for the whole Mac.
[ "${CI_XCODE_CLOUD:-}" = "TRUE" ] || {
  echo "ci_post_clone.sh: runs only on Xcode Cloud, where CI_XCODE_CLOUD is TRUE" >&2
  exit 1
}
[ -n "${CI_TEAM_ID:-}" ] || { echo "ci_post_clone.sh: CI_TEAM_ID is not set" >&2; exit 1; }
[[ "$CI_TEAM_ID" =~ ^[A-Z0-9]{10}$ ]] || {
  echo "ci_post_clone.sh: CI_TEAM_ID is not a team id (10 capital letters and digits)" >&2
  exit 1
}

# SwiftTerm runs a build-tool plugin, which Xcode runs on a build machine only
# with this set; a command-line build passes -skipPackagePluginValidation
# instead. The key is spelled as Xcode spells it.
defaults write com.apple.dt.Xcode IDESkipPackagePluginFingerprintValidatation -bool YES

# App.xcconfig includes the git-ignored Local.xcconfig for the signing team.
echo "DEVELOPMENT_TEAM = $CI_TEAM_ID" > "$(cd "$(dirname "$0")/.." && pwd)/Local.xcconfig"
