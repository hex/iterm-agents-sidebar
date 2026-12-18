# ABOUTME: Finds the Python daemons running this HOME's AutoLaunch stub or this checkout after an Update.
# ABOUTME: Sourced by the install, uninstall and restart scripts under Bash 3.2.

# A daemon of this HOME's install. iTerm2 starts it through
# ~/.config/iterm2/AppSupport, a link to its Application Support folder, so the
# pattern is the part both paths share, and the script's path must be this
# HOME's stub by one of the two: a daemon of another HOME, or of a HOME inside
# this one, is not this install's. A daemon an Update restarted runs the
# checkout's sidebar.py instead, the file the stub runs: the restart execs the
# daemon's argv, and the stub's runpy put sidebar.py in the stub's place there;
# its path must end the arguments. Only the python process running the stub
# counts, never the wrapper iTerm2 put around it.
daemon_pids() {
  local checkout="$1" candidates status pid
  local stub="$HOME/Library/Application Support/iTerm2/Scripts/AutoLaunch/agents_sidebar.py"
  local linked_stub="$HOME/.config/iterm2/AppSupport/Scripts/AutoLaunch/agents_sidebar.py"

  # An Update can run the installer as the daemon's child. Include ancestors
  # and match bytes so unrelated non-UTF-8 arguments cannot abort the scan.
  candidates=$(LC_ALL=C pgrep -a -f 'AutoLaunch/agents_sidebar.py|/sidebar.py$') || {
    status=$?
    [ "$status" -eq 1 ] && return 0
    return "$status"
  }
  for pid in $candidates; do
    # iTerm2 starts the stub through its AppSupport link. After an Update,
    # runpy puts the checkout's sidebar.py last in the daemon's arguments.
    case "$(ps -o args= -p "$pid" 2>/dev/null)" in
      *it2_api_wrapper*) continue ;;
      *" $stub"*|*" $linked_stub"*|*" $checkout/sidebar.py") ;;
      *) continue ;;
    esac
    case "$(ps -o comm= -p "$pid" 2>/dev/null)" in
      *[Pp]ython*) printf '%s\n' "$pid" ;;
    esac
  done
}
