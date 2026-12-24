#!/usr/bin/env bash
# ctl.sh - looks at and stops the engine started by start-wsl.sh.
#   ctl.sh id <port>     process number if it is running, nothing if not
#   ctl.sh token <port>  the secret it was started with, for helpers started again
#   ctl.sh stop <port>   asks it to stop and waits; after 15 seconds it is killed
# There are no files to keep in order: its processes are known by the RX3_WSL_PORT variable they inherit.
PORT="${2:?usage: $0 id|token|stop <port>}"
all() { for p in /proc/[0-9]*; do { tr '\0' '\n' < "$p/environ"; } 2>/dev/null | grep -qx "RX3_WSL_PORT=$PORT" && echo "${p#/proc/}"; done | sort -n; }
first=$(all | head -1)
case "$1" in
  id)   echo "$first" ;;
  token) [[ -z $first ]] || tr "\0" "\n" < "/proc/$first/environ" | sed -n "s/^RX3_PC_TOKEN=//p" ;;
  stop) [[ -n $first ]] || exit 0
        kill -TERM $(all) 2>/dev/null
        for _ in $(seq 150); do [[ -n $(all) ]] || exit 0; sleep .1; done
        kill -KILL $(all) 2>/dev/null; exit 0 ;;
esac
