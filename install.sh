#!/bin/bash
# ABOUTME: Installs the panel, its phone gateway, integrations and command from this checkout.
# ABOUTME: Starts its iTerm2 daemon when the application is running, and the gateway under launchd.
# Install the sidebar as an iTerm2 AutoLaunch script.
#
# Drops a stub into AutoLaunch/ that loads sidebar.py from this repo, rather
# than symlinking or copying. A copy goes stale the moment you edit the repo,
# and whether iTerm2 follows a symlink there was never established. The stub
# works either way, and editing sidebar.py needs no reinstall.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
statusline=1; codex=auto; omp=auto
for arg in "$@"; do
  case "$arg" in
    --no-statusline) statusline=0 ;;
    --statusline) statusline=1 ;;
    --codex) codex=1 ;;
    --no-codex) codex=0 ;;
    --omp) omp=1 ;;
    --no-omp) omp=0 ;;
    *) echo "usage: ./install.sh [--no-statusline] [--codex | --no-codex] [--omp | --no-omp]" >&2; exit 1 ;;
  esac
done

tilde() {
  case "$1" in
    "$HOME"|"$HOME"/*) printf '~%s' "${1#"$HOME"}" ;;
    *) printf '%s' "$1" ;;
  esac
}

# omp is here when it is on PATH or its agent directory exists. Asked for by
# name and missing, nothing is installed at all: decided before any write.
omp_agent_dir="$(bash "$repo/omp-extension.sh" --where 2>/dev/null || true)"
omp_here=0
if command -v omp >/dev/null 2>&1 || { [ -n "$omp_agent_dir" ] && [ -d "$omp_agent_dir" ]; }; then omp_here=1; fi
if [ "$omp" = 1 ] && [ "$omp_here" = 0 ]; then
  where="the agent directory omp would read"
  [ -n "$omp_agent_dir" ] && where="$(tilde "$omp_agent_dir")"
  echo "error: --omp, but omp is not on PATH and $where does not exist; nothing installed." >&2
  exit 1
fi
omp_insisted=0
[ "$omp" = 1 ] && omp_insisted=1
[ "$omp" = auto ] && omp=$omp_here
autolaunch="$HOME/Library/Application Support/iTerm2/Scripts/AutoLaunch"
stub="$autolaunch/agents_sidebar.py"

# One line per component, the details gathered under Next and Undo at the end.
# Colour only on a terminal: a log or a curl | bash transcript stays plain.
if [ -t 1 ]; then green=$'\e[32m'; yellow=$'\e[33m'; dim=$'\e[2m'; off=$'\e[0m'; else green=""; yellow=""; dim=""; off=""; fi
line() { printf '  %s %s%-11s%s %s\n' "$1" "$dim" "$2" "$off" "$3"; }
ok()   { line "${green}✓${off}" "$1" "$2"; }
skip() { line "${dim}-${off}" "$1" "$2"; }
warn() { line "${yellow}!${off}" "$1" "$2" >&2; }
more() { printf '    %s%s%s\n' "$dim" "$1" "$off"; }
next=(); undo=()

printf '\n%sAgents sidebar%s %s\n\n' "$off" "$dim" "$(cat "$repo/VERSION" 2>/dev/null || echo "unreleased checkout")$off"

# The phone gateway: its own process, so the panel daemon never holds a phone's
# connection. launchd keeps it running from login on, on a Python of its own:
# python-build-standalone's CPython, fetched from the URL gateway-runtime.pin
# lists and checked against its sha256. The gateway runs from a copy of its
# modules named by their content, so a later pull never changes the files of a
# running gateway; it stops when `current` moves on, and launchd starts it on
# the new copy. Each copy holds a link, `python`, to the runtime it was
# checked on, so moving `current` moves code and runtime in one rename.
# Runtime and copy are fetched, checked and put in place here, before
# anything else is written: a failed fetch, the likeliest failure of an
# install, fails it with the panel that was installed untouched. Nothing uses
# a folder named by its content until `current` leads to it, and `current`
# moves, and launchd starts the gateway, near the end.
share_dir="$HOME/.local/share/agents-sidebar"
gateway_label="${AGENTS_SIDEBAR_GATEWAY_LABEL:-com.hexul.agents-sidebar.gateway}"
gateway_plist="$HOME/Library/LaunchAgents/$gateway_label.plist"
gateway_log="$HOME/.claude/agents-sidebar-status/gateway.log"
gateway_sock="$share_dir/link/gateway.sock"
# The curl that asks gateway.sock for /hello: the system's, never a shim on PATH; the script tests name their own.
gateway_curl="${AGENTS_SIDEBAR_GATEWAY_CURL:-/usr/bin/curl}"
# Every module phone_gateway.py reaches through its imports, and VERSION.
gateway_files=(VERSION http_wire.py phone.py phone_bonjour.py phone_gateway.py phone_identity.py phone_link.py
               phone_network.py phone_pairing.py phone_photo.py phone_ports.py phone_push_records.py
               phone_push_sender.py phone_qr.py phone_records.py phone_runtime.py phone_tailnet.py
               phone_terminal.py phone_voice.py phone_voice_records.py phone_watch.py tailscale_cli.py)
gateway_stages=()
gateway_failed() {
  # bash 3.2 calls an empty array unbound under set -u.
  rm -rf ${gateway_stages[@]+"${gateway_stages[@]}"}
  echo "error: gateway: $1" >&2
  exit 1
}
xml() { local text="${1//&/&amp;}"; text="${text//</&lt;}"; printf '%s' "${text//>/&gt;}"; }
# Prints curl's exit asking gateway.sock for /hello, within 3 s: 0 when a
# gateway answered, 7 when nothing listens there (no socket, or a stale one,
# both measured), anything else when the install cannot tell. -q comes first
# so that no ~/.curlrc changes the request.
gateway_hello() {
  local status=0
  "$gateway_curl" -q -sf --max-time 3 --unix-socket "$gateway_sock" -o /dev/null http://localhost/hello || status=$?
  echo "$status"
}
# Moves the link $1/current to $2 in one rename. BSD mv onto a link to a
# folder would move the new link into that folder; -h renames over the link.
point_current() { ln -s "$2" "$1/.current.$$" && mv -h "$1/.current.$$" "$1/current"; }
# What the gateway needs of its Python (spec section 1), checked on copy $1
# through its own python link, the path launchd runs: every file in place,
# each module imported from the copy. -B leaves no bytecode in the copy.
gateway_check() {
  "$1/python/bin/python3.12" -E -s -B -c '
import os, ssl, sys
assert ssl.HAS_TLSv1_3, "no TLS 1.3"
assert ssl.OPENSSL_VERSION_INFO >= (3,), ssl.OPENSSL_VERSION + ", not OpenSSL 3"
folder, names = sys.argv[1], sys.argv[2:]
missing = [name for name in names if not os.path.isfile(os.path.join(folder, name))]
assert not missing, folder + " lacks " + " ".join(missing)
sys.path[0] = folder
for name in names:
    if name.endswith(".py"):
        module = __import__(name[:-3])
        assert os.path.dirname(module.__file__) == folder, module.__file__
' "$1" "${gateway_files[@]}" 2>&1
}
# The name of a copy of the gateway's files in folder $1 on the runtime of
# sha256 $2.
digest_of() {
  (cd "$1" && { shasum -a 256 "${gateway_files[@]}"; echo "runtime $2"; }) | shasum -a 256 | cut -d' ' -f1
}
# Keeps current, what it leads to, the one before ($2) and the one the
# running gateway names in .running, which may be older still when releases
# came with no restart between them. Called only when current moved, so an
# install of the same content again keeps the one before too.
prune_copies() {
  local entry running
  running=$(cat "$1/.running" 2>/dev/null || true)
  for entry in "$1"/*; do
    case "${entry##*/}" in current|"$(readlink "$1/current")"|"$2"|"$running") ;; *) rm -rf "$entry" ;; esac
  done
}
# Keeps each runtime a copy still leads to, and only those.
prune_runtimes() {
  local entry kept=" "
  for entry in "$share_dir/gateway"/*/python; do
    [ -L "$entry" ] && kept="$kept$(readlink "$entry") "
  done
  for entry in "$share_dir/python"/*; do
    case "$kept" in *" ../../python/${entry##*/} "*) ;; *) rm -rf "$entry" ;; esac
  done
}

# The hardware's architecture: uname -m answers x86_64 under Rosetta. An
# Intel Mac may not know the key at all, and sysctl then exits 1.
gateway_wanted=0
if arm64=$(sysctl -n hw.optional.arm64 2>/dev/null) && [ "$arm64" = 1 ]; then
  gateway_wanted=1
  runtime_url=""; runtime_sha256=""
  while read -r key value; do
    case "$key" in url) runtime_url="$value" ;; sha256) runtime_sha256="$value" ;; esac
  done < "${AGENTS_SIDEBAR_RUNTIME_PIN:-$repo/gateway-runtime.pin}"
  [[ "$runtime_sha256" =~ ^[0-9a-f]{64}$ ]] && [ -n "$runtime_url" ] \
    || gateway_failed "the runtime pin names no url and sha256"
  mkdir -p "$share_dir/python" "$share_dir/gateway"
  # Left by an install that was killed part way.
  rm -rf "$share_dir/python"/.staging.* "$share_dir/gateway"/.staging.* "$share_dir/gateway"/.current.*

  gateway_runtime="$share_dir/python/$runtime_sha256"
  fetched=0
  if [ ! -x "$gateway_runtime/bin/python3.12" ]; then
    stage="$share_dir/python/.staging.$$"
    gateway_stages+=("$stage")
    mkdir "$stage"
    # file:// only for a pin the tests give, which name a tarball on disk.
    protocols="=https"
    if [ -n "${AGENTS_SIDEBAR_RUNTIME_PIN:-}" ]; then protocols="=https,file"; fi
    curl_said=$(curl -fsSL --proto "$protocols" --proto-redir =https --connect-timeout 15 --max-time 80 \
                     -o "$stage/python.tar.gz" "$runtime_url" 2>&1) \
      || gateway_failed "could not fetch $runtime_url: $curl_said"
    got=$(shasum -a 256 "$stage/python.tar.gz" | cut -d' ' -f1)
    [ "$got" = "$runtime_sha256" ] || gateway_failed "$runtime_url has sha256 $got, not $runtime_sha256"
    mkdir "$stage/unpacked"
    tar -xzf "$stage/python.tar.gz" -C "$stage/unpacked" || gateway_failed "could not unpack $runtime_url"
    [ -x "$stage/unpacked/python/bin/python3.12" ] || gateway_failed "$runtime_url holds no python/bin/python3.12"
    rm -rf "$gateway_runtime"
    mv "$stage/unpacked/python" "$gateway_runtime"
    rm -rf "$stage"
    # One fetched now goes again should the gateway fail its check on it.
    gateway_stages=("$gateway_runtime")
    fetched=1
  fi

  copy_digest=$(digest_of "$repo" "$runtime_sha256")
  copy="$share_dir/gateway/$copy_digest"
  # A copy already there is trusted only while its files and the runtime its
  # python link leads to still give its name, and it passes the check: one
  # changed since its install would run other code than its name says, and one
  # damaged would fail every start launchd makes.
  copy_runtime=$(readlink "$copy/python" 2>/dev/null || true)
  if ! { [ "$(digest_of "$copy" "${copy_runtime#../../python/}" 2>/dev/null)" = "$copy_digest" ] \
         && gateway_check "$copy" >/dev/null; }; then
    staged_copy="$share_dir/gateway/.staging.$$"
    gateway_stages+=("$staged_copy")
    mkdir "$staged_copy"
    (cd "$repo" && cp "${gateway_files[@]}" "$staged_copy/")
    ln -s "../../python/$runtime_sha256" "$staged_copy/python"
    checked=$(gateway_check "$staged_copy") \
      || gateway_failed "the gateway's Python failed its check: $(printf '%s\n' "$checked" | tail -1)"
    if [ -d "$copy" ]; then mv "$copy" "$share_dir/gateway/.staging.$$.damaged"; fi
    mv "$staged_copy" "$copy"
    rm -rf "$share_dir/gateway/.staging.$$.damaged"
  fi
  gateway_stages=()
fi

for folder in "$HOME"/.claude/agents-sidebar-{status,subagents,tasks}; do
  if [ ! -L "$folder" ] && [ -d "$folder" ] && [ -O "$folder" ]; then
    chmod 700 "$folder"
  fi
done
# A save writes the settings file 0600; this covers one no save has written that way.
settings_file="$HOME/.claude/agents-sidebar-settings.json"
if [ ! -L "$settings_file" ] && [ -f "$settings_file" ] && [ -O "$settings_file" ]; then
  chmod 600 "$settings_file"
fi

# iTerm2 makes this folder the first time you create a Python script; on a
# machine that never has, it reads what we put there just the same.
mkdir -p "$autolaunch"

# The shebang is what iTerm2 parses to choose an interpreter: it resolves
# iterm2env-3.10 from "python3.10". Both files carry it.
cat > "$stub" <<STUB
#!/usr/bin/env python3.10
"""Generated by install.sh. Loads the real script from the repo."""
import runpy

runpy.run_path("$repo/sidebar.py", run_name="__main__")
STUB

ok script "$(tilde "$stub")"
more "loads $(tilde "$repo")/sidebar.py"

# iTerm2 keeps its Python in a uv venv under ~/.config since 3.5.x, and in
# iterm2env under Application Support before that. Either serves python3.10.
runtime=""
for candidate in "$HOME/.config/iterm2/AppSupport/uv/venvs/3.10/bin/python" \
                 "$HOME/Library/Application Support/iTerm2/iterm2env-3.10/versions"/3.10.*/bin/python3; do
  if [ -x "$candidate" ]; then runtime="$candidate"; break; fi
done
if [ -n "$runtime" ]; then
  case "$runtime" in */uv/*) where="iTerm2's uv venv" ;; *) where="iterm2env" ;; esac
  ok runtime "$("$runtime" --version), $where"
else
  warn runtime "no iTerm2 Python 3.10 found; iTerm2 offers to download it when the script first runs"
fi
next+=("Open it:    View > Toolbelt > Agents (cmd-B shows the Toolbelt)")

# The state hook ships as a Claude Code plugin, NOT as an edit to
# ~/.claude/settings.json. Eight council providers agreed there is no safe way
# for a third-party tool to co-edit that file: no hooks.d, no lock, no owner
# field, and other tools here (cs among them) rewrite it from templates. A plugin
# touches nothing shared, and uninstall is one command.
plugin_dir="$HOME/.claude/skills/agents-sidebar"
if [ -d "$repo/plugin" ]; then
  # Running sessions call their hooks from this folder on every event, so the
  # copy is unpacked beside it and each file renamed in whole: a hook never
  # reads one half-written. Unpacked outside skills/, where Claude Code would
  # read it as a plugin.
  stage="$HOME/.claude/.agents-sidebar.staging.$$"; old="$HOME/.claude/.agents-sidebar.old.$$"
  rm -rf "$stage" "$old"
  mkdir -p "$stage" "$(dirname "$plugin_dir")"
  # --exclude keeps __pycache__ out; the tests import the handler directly.
  # omp's extension is written into omp's own directory below, not here.
  (cd "$repo/plugin" && /usr/bin/tar cf - --exclude __pycache__ --exclude ./omp .) | (cd "$stage" && tar xf -)
  # Claude Code reloads the hooks module when this folder is replaced or the
  # module's content changes, and a tool call in that moment finds no hook to
  # answer it. So the installed folder stays, only a file whose content or mode
  # changed is renamed in, and a file the checkout no longer ships goes.
  if [ -L "$plugin_dir" ] || { [ -e "$plugin_dir" ] && [ ! -d "$plugin_dir" ]; }; then
    mv "$plugin_dir" "$old"
  fi
  if [ -d "$plugin_dir" ]; then
    (cd "$plugin_dir" && find . -type f) | while IFS= read -r file; do
      [ -f "$stage/$file" ] || rm -f "$plugin_dir/$file"
    done
    find "$plugin_dir" -mindepth 1 -type d -empty -delete
    (cd "$stage" && find . -type f) | while IFS= read -r file; do
      if ! cmp -s "$stage/$file" "$plugin_dir/$file" \
          || [ "$(stat -f %Lp "$stage/$file")" != "$(stat -f %Lp "$plugin_dir/$file")" ]; then
        mkdir -p "$(dirname "$plugin_dir/$file")"
        mv "$stage/$file" "$plugin_dir/$file"
      fi
    done
    rm -rf "$stage"
  else
    mv "$stage" "$plugin_dir"
  fi
  rm -rf "$old"
  ok hook "$(tilde "$plugin_dir")"
  next+=("Hooks load in sessions started from now on; /reload-plugins for a running one.")
  undo+=("hook        claude plugin disable agents-sidebar@skills-dir")
fi
# Linked cards: the panel drops a link's ask or delivery in each session's own
# folder under here, so only you may read or write it.
install -d -m 700 "$HOME/.claude/agents-sidebar-links"

# The command a script lists agents and waits on one with. A link, so editing
# the checkout needs no reinstall, as with the stub; a file by that name that
# is not a link belongs to something else and stays.
bin_dir="$HOME/.local/bin"
command_link="$bin_dir/agents-sidebar"
mkdir -p "$bin_dir"
if [ -e "$command_link" ] && [ ! -L "$command_link" ]; then
  warn command "$(tilde "$command_link") is not ours; left alone"
else
  ln -sfn "$repo/agents-sidebar" "$command_link"
  ok command "$(tilde "$command_link")"
  case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) more "$(tilde "$bin_dir") is not on your PATH; add it to run agents-sidebar by name" ;;
  esac
fi

# The context figure on a card comes only from the statusline payload, so
# the bridge goes in by default; --no-statusline keeps settings.json untouched.
if [ "$statusline" = 1 ]; then
  settings="$HOME/.claude/settings.json"
  status_dir="$HOME/.claude/agents-sidebar-status"
  bridge="$repo/plugin/statusline-bridge.sh"
  # The panel's Install button runs the same step, so it lives in one place.
  result=$(python3 "$repo/statusline.py" "$settings" "$bridge" "$status_dir")
  if [ "$result" = already ]; then
    ok statusline "already installed"
  else
    displaced=$(printf '%s\n' "$result" | sed -n 2p)
    ok statusline "bridge set in $(tilde "$settings")"
    [ -n "$displaced" ] && more "your statusline, $displaced, runs inside it; kept in $(tilde "$status_dir")/original-statusline"
  fi
  undo+=("statusline  cp $(tilde "$settings").before-agents-sidebar $(tilde "$settings")   (or --no-statusline next time)")
  # An apiKeyHelper an earlier version put in to run sessions on API credits
  # names a script this checkout no longer has, and Claude Code fails every
  # turn on a helper that does not run: it comes out, with the status files
  # that went with it. Only the panel's own command; another tool's stays.
  said=$(python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import statusline
status, said = statusline.take_out_panel_key_helper(*sys.argv[2:])
print(said)
sys.exit(status)
' "$repo" "$settings" "$repo" "$HOME/.config/agents-sidebar/accounts.json" "$status_dir/api-fallback.json" 2>&1) \
    && outcome=0 || outcome=$?
  case "$outcome" in
    0) ok "api key" "$said" ;;
    3) ;;
    *) warn "api key" "$said" ;;
  esac
  if [ "$outcome" = 0 ] || [ "$outcome" = 3 ]; then
    rm -rf "$status_dir/api-fallback.json" "$status_dir/api-fallback-orphaned" "$status_dir/api-key-fetches"
  fi
else
  skip statusline "left alone (--no-statusline)"
fi

# Codex sessions as panel rows: on when Codex is here (its directory or its
# binary), so a machine without it sees nothing about it. --codex installs
# anyway, creating ~/.codex; --no-codex leaves Codex's files alone. Two files
# change: ~/.codex/hooks.json, which other tools write too (some register
# their own entries there), so only our entries move; and config.toml, where
# Codex's sandbox learns the task directory and Codex finds the task tools'
# server. Codex asks once to trust the hooks.
if [ "$codex" = auto ]; then
  if [ -d "$HOME/.codex" ] || command -v codex >/dev/null 2>&1; then codex=1; else codex=0; fi
fi
if [ "$codex" = 1 ]; then
  codex_hooks="$HOME/.codex/hooks.json"
  mkdir -p "$HOME/.codex"
  # The first copy is the one worth keeping: a re-run must not replace the
  # file as it was before us with the file as we left it.
  [ -f "$codex_hooks" ] && [ ! -f "$codex_hooks.before-agents-sidebar" ] \
    && cp "$codex_hooks" "$codex_hooks.before-agents-sidebar"
  bash "$repo/codex-hooks.sh" "$codex_hooks" "$plugin_dir/hooks-handlers/emit-state.py"
  # Codex's sandbox writes only inside the workspace, so the task note the
  # agent keeps about its own work needs its directory opened up.
  tasks_dir="$HOME/.claude/agents-sidebar-tasks"
  (umask 077; mkdir -p "$tasks_dir")
  if python3 "$repo/codex-sandbox.py" "$HOME/.codex/config.toml" "$tasks_dir" 2>"$tasks_dir/.sandbox.err"; then
    ok codex "hooks and sandbox in ~/.codex"
  else
    ok codex "hooks in ~/.codex"
    warn codex "sandbox not opened, so the task line will not reach Codex cards: $(tr '\n' ' ' < "$tasks_dir/.sandbox.err")"
  fi
  rm -f "$tasks_dir/.sandbox.err"
  # The task line's tools: an MCP server Codex starts beside each session, so
  # a report is a tool call, never a command that waits on an approval or
  # rides along with another. Codex's own CLI writes the entry and keeps the
  # rest of config.toml as it was; adding it again replaces it. CODEX_HOME is
  # named so the entry lands beside the hooks above, whatever the shell sets.
  if ! command -v codex >/dev/null 2>&1; then
    warn codex "codex is not on PATH, so its task tools are not registered; Codex sessions report through task.py commands"
  elif added=$(CODEX_HOME="$HOME/.codex" codex mcp add agents-sidebar -- python3 "$plugin_dir/hooks-handlers/codex-task-tools.py" 2>&1); then
    ok codex "task tools in ~/.codex/config.toml as the agents-sidebar MCP server"
    next+=("Codex sessions started from now on report their task line through its tools.")
  else
    warn codex "task tools not registered, so Codex sessions report through task.py commands: $(printf '%s' "$added" | tr '\n' ' ')"
  fi
  next+=("Codex asks once to trust its hooks.")
  [ -f "$codex_hooks.before-agents-sidebar" ] && undo+=("codex       cp $(tilde "$codex_hooks").before-agents-sidebar $(tilde "$codex_hooks")   (or --no-codex next time)")
else
  skip codex "not here"
fi

# omp sessions report their turns: an extension omp loads into its own
# process, which runs the same state hook. On when omp is here; the title
# omp writes stays the fallback for a session without it. The file is ours
# alone, and one of that name we did not write is left as it is. Not written,
# --omp fails the install; found on its own, omp is a warning.
if [ "$omp" = 1 ]; then
  if written=$(bash "$repo/omp-extension.sh" "$repo/plugin/omp/agents-sidebar.ts" \
                 "$plugin_dir/hooks-handlers/emit-state.py" "$(command -v python3)" 2>&1); then
    ok omp "$(tilde "$written")"
    next+=("omp sessions started from now on report their turns.")
    undo+=("omp         rm $(tilde "$written")   (or --no-omp next time)")
  elif [ "$omp_insisted" = 1 ]; then
    echo "error: --omp, but ${written#error: }" >&2
    exit 1
  else
    warn omp "${written#error: }"
  fi
else
  skip omp "not here"
fi

# The macOS notice for a finished turn or a question. A notification wears its
# SENDER's icon and name and nothing the poster passes changes that, and
# UNUserNotificationCenter refuses to run outside a bundle, so the panel posts
# through a small app of its own: assets/notifier.swift compiled by swiftc,
# our icon, our bundle id, an ad-hoc signature. Assembled in a staging
# directory and moved into place whole, so a failed build leaves the previous
# bundle standing. Rebuilt only when the source or the icon has changed:
# re-signing an unchanged bundle can make macOS ask for notification
# permission again, and this script runs after every plugin edit.
notifier_dest="$HOME/.local/share/agents-sidebar/Agents.app"
if ! command -v swiftc >/dev/null 2>&1; then
  warn notifier "off: swiftc not found; xcode-select --install, then ./install.sh again"
else
  icon="$repo/assets/notifier-icon.png"
  source="$repo/assets/notifier.swift"
  bundle_id="com.hexul.agents-sidebar.notifier"
  stamp="$(shasum -a 256 "$source" "$icon" | cut -d' ' -f1 | tr '\n' ' ')$bundle_id"
  if [ "$(cat "$notifier_dest/Contents/Resources/agents-sidebar-source.sha256" 2>/dev/null)" = "$stamp" ]; then
    ok notifier "$(tilde "$notifier_dest"), unchanged"
  else
    stage="$notifier_dest.staging.$$"; iconset="$notifier_dest.$$.iconset"
    rm -rf "$stage" "$iconset"
    mkdir -p "$stage/Contents/MacOS" "$stage/Contents/Resources" "$iconset"
    if ! swiftc -O -o "$stage/Contents/MacOS/agents-notifier" "$source" 2>"$stage.log"; then
      warn notifier "did not compile; keeping what is installed"
      sed 's/^/      /' "$stage.log" >&2
      rm -rf "$stage" "$stage.log" "$iconset"
    else
      rm -f "$stage.log"
      # The banner shows the icon at a few dozen points; 256 covers it at 2x
      # without shipping a megabyte of upscaled 1024s.
      for size in 16 32 64 128 256; do
        sips -z "$size" "$size" "$icon" --out "$iconset/icon_${size}x${size}.png" >/dev/null
      done
      cp "$iconset/icon_32x32.png" "$iconset/icon_16x16@2x.png"
      cp "$iconset/icon_64x64.png" "$iconset/icon_32x32@2x.png"
      cp "$iconset/icon_256x256.png" "$iconset/icon_128x128@2x.png"
      rm "$iconset/icon_64x64.png"
      iconutil -c icns "$iconset" -o "$stage/Contents/Resources/Agents.icns"
      rm -rf "$iconset"
      cat > "$stage/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>$bundle_id</string>
  <key>CFBundleName</key><string>Agents</string>
  <key>CFBundleDisplayName</key><string>Agents</string>
  <key>CFBundleExecutable</key><string>agents-notifier</string>
  <key>CFBundleIconFile</key><string>Agents</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
      echo "$stamp" > "$stage/Contents/Resources/agents-sidebar-source.sha256"
      codesign --force -s - "$stage" 2>/dev/null
      # An executable that cannot run here still passes the -x test the
      # daemon makes, and every notice would then be lost silently.
      if "$stage/Contents/MacOS/agents-notifier" </dev/null >/dev/null 2>&1; [ $? -eq 2 ]; then
        rm -rf "$notifier_dest"
        mv "$stage" "$notifier_dest"
        /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$notifier_dest" >/dev/null 2>&1 || true
        ok notifier "$(tilde "$notifier_dest")"
        next+=("macOS asks once to allow notifications from Agents.")
      else
        rm -rf "$stage"
        warn notifier "the assembled bundle does not run here; keeping what is installed"
      fi
    fi
  fi
fi

push_dest="$share_dir/agents-push"
push_source="$repo/assets/agents-push.swift"
push_digest=$(shasum -a 256 "$push_source" | cut -d' ' -f1)
if [ -x "$push_dest" ] && [ "$(cat "$push_dest.sha256" 2>/dev/null)" = "$push_digest" ]; then
  ok agents-push "$(tilde "$push_dest"), unchanged"
elif ! command -v swiftc >/dev/null 2>&1; then
  warn agents-push "swiftc not found; keeping what is installed"
else
  mkdir -p "$share_dir"
  stage=$(mktemp -d "$share_dir/.agents-push.XXXXXX")
  if swiftc -O -target "$(uname -m)-apple-macosx14.0" -o "$stage/agents-push" "$push_source" 2>"$stage/build.log"; then
    printf '%s\n' "$push_digest" > "$stage/agents-push.sha256"
    mv -f "$stage/agents-push" "$push_dest"
    mv -f "$stage/agents-push.sha256" "$push_dest.sha256"
    ok agents-push "$(tilde "$push_dest")"
  else
    warn agents-push "did not compile; keeping what is installed"
    sed 's/^/      /' "$stage/build.log" >&2
  fi
  rm -rf "$stage"
fi

if [ "$gateway_wanted" = 0 ]; then
  skip gateway "no pinned Python for an Intel Mac, so no phone access on this Mac"
else
  (umask 077; mkdir -p "$(dirname "$gateway_log")")
  mkdir -p "$(dirname "$gateway_plist")"
  previous_copy=$(readlink "$share_dir/gateway/current" || true)
  plist_text=$(cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$(xml "$gateway_label")</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(xml "$share_dir/gateway/current/python/bin/python3.12")</string>
    <string>-E</string>
    <string>-s</string>
    <string>$(xml "$share_dir/gateway/current/phone_gateway.py")</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key><string>$(xml "$HOME")</string>
    <key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>SHLVL</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ExitTimeOut</key><integer>5</integer>
  <key>StandardOutPath</key><string>$(xml "$gateway_log")</string>
  <key>StandardErrorPath</key><string>$(xml "$gateway_log")</string>
</dict>
</plist>
PLIST
)
  # Only renames and the bootstrap come between a bootout and the bootstrap
  # that replaces it: the plist is written and the one before kept first, and
  # a failure puts back the copy, plist and job that were there.
  gateway_target="gui/$UID/$gateway_label"
  was_loaded=0; gateway_started="started"
  if launchctl print "$gateway_target" >/dev/null 2>&1; then
    was_loaded=1; gateway_started="restarted"
    if [ "$(cat "$gateway_plist" 2>/dev/null)" = "$plist_text" ]; then gateway_started=""; fi
  fi
  if [ -n "$gateway_started" ]; then
    new_plist="$share_dir/gateway/.staging.$$.plist"
    previous_plist=""
    gateway_stages=("$new_plist")
    printf '%s\n' "$plist_text" > "$new_plist"
    if [ -f "$gateway_plist" ]; then
      previous_plist="$share_dir/gateway/.staging.$$.previous.plist"
      gateway_stages+=("$previous_plist")
      cp -p "$gateway_plist" "$previous_plist"
    fi
  fi
  if [ "$gateway_started" = restarted ]; then
    launchctl bootout "$gateway_target" 2>/dev/null || true
    # bootout returns at once; the job is gone, and can be bootstrapped
    # again, once its 2 s stop has run.
    gone=0
    for _ in $(seq 100); do
      if ! launchctl print "$gateway_target" >/dev/null 2>&1; then gone=1; break; fi
      sleep 0.1
    done
    if [ "$gone" = 0 ]; then
      # While it stops launchd still names its process; a slow bootout alone may have left none.
      still="no gateway is running"
      [[ "$(launchctl print "$gateway_target" 2>/dev/null || true)" =~ pid\ =\ [0-9]+ ]] \
        && still="the gateway that ran before is still running"
      gateway_failed "$gateway_label was still loaded 10 s after its bootout; $still"
    fi
  fi
  # Puts back what ran before this install, then fails it with $1.
  gateway_restore() {
    if [ -n "$previous_copy" ]; then point_current "$share_dir/gateway" "$previous_copy"
    else rm -f "$share_dir/gateway/current"; fi
    if [ -n "$previous_plist" ]; then mv "$previous_plist" "$gateway_plist"; else rm -f "$gateway_plist"; fi
    if [ "$was_loaded" = 1 ] && ! again=$(launchctl bootstrap "gui/$UID" "$gateway_plist" 2>&1); then
      gateway_failed "$1; nor did the gateway that ran before start again: $again; no gateway runs until ./install.sh succeeds"
    fi
    gateway_failed "$1"
  }
  if [ -n "$gateway_started" ]; then
    point_current "$share_dir/gateway" "$copy_digest" || gateway_restore "could not move $share_dir/gateway/current"
    mv "$new_plist" "$gateway_plist" || gateway_restore "could not write $gateway_plist"
    bootstrap_said=$(launchctl bootstrap "gui/$UID" "$gateway_plist" 2>&1) \
      || gateway_restore "launchctl bootstrap $gateway_label: $bootstrap_said"
    [ -z "$previous_plist" ] || rm -f "$previous_plist"
    gateway_stages=()
    ok gateway "$gateway_started by launchd as $gateway_label"
  else
    # The job is loaded with this plist already. With nothing listening on
    # gateway.sock, as when the gateway waits after a start it could not make,
    # the job is restarted, so an install after a repair brings it back. An
    # answer from any gateway, one a checkout runs included, or a probe that
    # cannot tell, leaves it be.
    hello=$(gateway_hello)
    # A link that failed to move leaves nothing to put back, and nothing restarted.
    point_current "$share_dir/gateway" "$copy_digest" || gateway_failed "could not move $share_dir/gateway/current"
    if [ "$hello" = 7 ]; then
      kickstart_said=$(launchctl kickstart -k "$gateway_target" 2>&1) \
        || gateway_failed "launchctl kickstart -k $gateway_label: $kickstart_said"
      # The new process runs by the time kickstart returns, and binds gateway.sock a moment after.
      for _ in $(seq 20); do
        hello=$(gateway_hello)
        [ "$hello" = 7 ] || break
        sleep 0.25
      done
      if [ "$hello" = 0 ]; then
        ok gateway "restarted by launchd: it did not answer on $(tilde "$gateway_sock")"
      else
        warn gateway "restarted by launchd, and it still does not answer on $(tilde "$gateway_sock") (curl exit $hello); $(tilde "$gateway_log") says why"
      fi
    elif [ "$hello" != 0 ]; then
      warn gateway "left as it runs: asking $(tilde "$gateway_sock") for /hello ended in curl exit $hello, so whether it answers is unknown"
    elif [ "$previous_copy" != "$copy_digest" ]; then
      ok gateway "running; it moves to this copy when the panel next starts, or within 30 s while no panel runs"
    else
      ok gateway "already running"
    fi
  fi
  # Only once the gateway that runs is the one current leads to, or will be.
  if [ "$previous_copy" != "$copy_digest" ]; then
    prune_copies "$share_dir/gateway" "$previous_copy"
    prune_runtimes
  fi
  [ "$fetched" = 1 ] && more "Python fetched into $(tilde "$gateway_runtime")"
  undo+=("gateway     launchctl bootout gui/$UID/$gateway_label; rm $(tilde "$gateway_plist")")
fi

# A daemon of this HOME's install, found as uninstall.sh and restart-daemon.sh
# find it.
source "$repo/daemon-pids.sh"
# Include ancestors (-a) because iTerm2 starts both the pane's shell and the daemon.
if [ -f "$stub" ] && pgrep -a -x iTerm2 >/dev/null; then
  pids=$(daemon_pids "$repo") || {
    pgrep_status=$?
    warn daemon "pgrep exited with status $pgrep_status"
    exit "$pgrep_status"
  }
  if [ -n "$pids" ]; then
    skip daemon "already running"
    next+=("Restart it: $(tilde "$repo/restart-daemon.sh")")
  else
    if launch_message=$(osascript -e 'tell application "iTerm2" to launch API script named "agents_sidebar"' 2>&1); then
      ok daemon "started in iTerm2"
    else
      warn daemon "$launch_message"
      next+=("Start it:   Scripts > AutoLaunch > agents_sidebar")
    fi
  fi
else
  next+=("Start it:   Scripts > AutoLaunch > agents_sidebar")
fi

printf '\nNext\n'
for item in "${next[@]}"; do printf '  %s\n' "$item"; done
if [ ${#undo[@]} -gt 0 ]; then
  printf '\nUndo\n'
  for item in "${undo[@]}"; do printf '  %s\n' "$item"; done
fi
