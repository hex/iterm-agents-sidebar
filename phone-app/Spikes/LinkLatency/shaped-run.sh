#!/bin/bash
# ABOUTME: The in-flight cap runbook on one Mac with no phone: sender and the app's Link (LinkCheck) over loopback, the
# ABOUTME: downlink shaped by dummynet as Network Link Conditioner shapes it. Run as root: sudo ./shaped-run.sh <user> <work dir>.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" = 0 ] || { echo "shaped-run.sh: run it with sudo; dnctl and pfctl need root" >&2; exit 2; }
[ $# = 2 ] || { echo "usage: sudo ./shaped-run.sh <user> <work dir holding python, link-check and Streams/>" >&2; exit 2; }
user="$1"
work="$2"
python="$work/python"
link_check="$work/link-check"
for f in "$python" "$link_check" "$work/Streams/pane-phone-stream.json"; do
  [ -e "$f" ] || { echo "shaped-run.sh: $f is missing" >&2; exit 2; }
done
day="${DAY:-$(date +%F)}"
port=47123
pipe=47123
anchor=com.apple/linklatency
lo0_mtu="$(ifconfig lo0 | awk '/mtu/ {print $NF; exit}')"
token=""
restore() {
  pfctl -a "$anchor" -F all 2> /dev/null || true
  dnctl pipe delete "$pipe" 2> /dev/null || true
  if [ -n "$token" ]; then pfctl -X "$token" 2> /dev/null || true; fi
  ifconfig lo0 mtu "$lo0_mtu"
  chown "$user" "$work"/link-check-*.log 2> /dev/null || true
  echo "shaped-run.sh: restored lo0 mtu $lo0_mtu, removed pipe $pipe and anchor $anchor"
}
trap restore EXIT
# Loopback's 16 KB MTU would send a keyframe in a handful of packets; Wi-Fi sends 1500-byte ones.
ifconfig lo0 mtu 1500
token="$(pfctl -E 2>&1 | awk '/Token/ {print $3}')"
[ -n "$token" ] || { echo "shaped-run.sh: pfctl -E gave no token" >&2; exit 1; }
# Only the sender's data, from its port to the receiver, goes through the pipe: the downlink of the conditioner's profiles.
dnctl pipe "$pipe" config bw 0 delay 0
echo "dummynet out quick on lo0 proto tcp from any port $port to any pipe $pipe" | pfctl -q -a "$anchor" -f -
pfctl -a "$anchor" -s dummynet

shape() {  # bandwidth in Kbit/s (0 for none), delay in ms
  if [ "$1" = 0 ]; then
    dnctl pipe "$pipe" config bw 0 delay "$2"
  else
    dnctl pipe "$pipe" config bw "$1Kbit/s" delay "$2" queue "${QUEUE:-512Kbytes}"
  fi
  echo "shaped-run.sh: pipe $(dnctl pipe show "$pipe" | head -1)"
}

run() {  # label, mode, sender options
  local label="$1" mode="$2"
  shift 2
  local out="$here/results/$label.json"
  [ ! -e "$out" ] || { echo "shaped-run.sh: $out exists" >&2; exit 1; }
  local run_token port_file
  run_token="$(openssl rand -hex 16)"
  port_file="$(sudo -u "$user" mktemp "${TMPDIR:-/tmp}/link-latency-port.XXXXXX")"
  sudo -u "$user" env LINK_TOKEN="$run_token" PYTHONDONTWRITEBYTECODE=1 "$python" "$here/sender.py" --host 127.0.0.1 \
    --port "$port" --port-file "$port_file" --mode "$mode" --streams "$work/Streams" --out "$out" "$@" &
  local sender=$!
  for _ in $(seq 100); do grep -q . "$port_file" && break; sleep 0.1; done
  sudo -u "$user" "$link_check" -host 127.0.0.1 -port "$port" -token "$run_token" > "$work/link-check-$label.log" 2>&1 &
  local phone=$!
  local status=0
  wait "$sender" || status=$?
  wait "$phone" || true
  rm -f "$port_file"
  echo "shaped-run.sh: $label exit $status"
}

# A short shaped run first: a pipe that shapes nothing would make every run below read as an unthrottled one.
shape 500 0
run "mac-$day-shape-check" video --write gated --lowat 16384 --seconds 10
# The rate the receiver got: echoed bytes over the time from the first unit taken to the last echo. Bytes taken for the
# socket would overstate it, since the pipe's queue holds up to half a megabyte of a 10 s run.
rate="$(sudo -u "$user" "$python" -c 'import json,sys; r=json.load(open(sys.argv[1])); u=[x for x in r["units"] if "echo_arrived" in x]; print(int(sum(x["bytes"] for x in u)*8/((max(x["echo_arrived"] for x in u)-min(x["taken"] for x in u))/1e9)/1000))' "$here/results/mac-$day-shape-check.json")"
echo "shaped-run.sh: shape check delivered $rate kbit/s through a 500 kbit/s pipe"
[ "$rate" -le 600 ] || { echo "shaped-run.sh: the pipe did not shape the sender's data; stopping" >&2; exit 1; }

arms=(gated-a sndbuf budget budget128 gated-b)
options() {
  case "$1" in
    gated-a|gated-b) echo "--write gated --lowat 16384";;
    sndbuf) echo "--write gated --lowat 16384 --sndbuf 32768";;
    budget) echo "--write gated --lowat 16384 --budget 32768";;
    budget128) echo "--write gated --lowat 16384 --budget 131072";;
  esac
}
for profile in ${PROFILES:-none dl1000-d0 dl1000-d50 dl500-d0 dl500-d50}; do
  case "$profile" in
    none) bw=0 delay=0;;
    dl1000-d0) bw=1000 delay=0;;
    dl1000-d50) bw=1000 delay=50;;
    dl500-d0) bw=500 delay=0;;
    dl500-d50) bw=500 delay=50;;
    *) echo "shaped-run.sh: unknown profile $profile" >&2; exit 2;;
  esac
  shape 0 0
  run "mac-$day-$profile-rtt-before" rtt
  shape "$bw" "$delay"
  for arm in "${arms[@]}"; do
    # shellcheck disable=SC2046  # the options are words
    run "mac-$day-$profile-$arm" video $(options "$arm") --seconds "${SECONDS_PER_RUN:-60}"
  done
  shape 0 0
  run "mac-$day-$profile-rtt-after" rtt
done
