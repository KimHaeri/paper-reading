#!/bin/zsh
# Start, stop or check the local Reading Desk (serve.py) in the background.
#   _desk/desk.sh            start it (if needed) and open it in the browser
#   _desk/desk.sh stop       stop it
#   _desk/desk.sh restart    stop, then start
#   _desk/desk.sh status     say whether it is running, and the address and passcode for other devices
#   _desk/desk.sh lid on     macOS only: keep the Mac awake with the lid closed (asks for your password)
#   _desk/desk.sh lid off    macOS only: let it sleep on lid close again
# Runs on Linux (including WSL2) and macOS. On WSL2 the page opens in the Windows browser.
# Settings live in _desk/local/desk.env (DESK_HOST=0.0.0.0 opens it to other devices; DESK_PORT).
# Output goes to _desk/local/server.log. On macOS, caffeinate stops idle sleep while the server runs.

DESK="${0:A:h}"
ROOT="${DESK:h}"
[[ -f "$DESK/local/desk.env" ]] && source "$DESK/local/desk.env"
PORT="${DESK_PORT:-8765}"
HOST="${DESK_HOST:-127.0.0.1}"
URL="http://localhost:$PORT"
LOG="$DESK/local/server.log"
OS="$(uname -s)"
WSL=""; [[ "$OS" == Linux ]] && grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null && WSL=1

# PIDs listening on the port: lsof if present, else ss (iproute2)
listeners() {
  if command -v lsof >/dev/null; then
    lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null
  else
    ss -ltnpH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2
  fi
}
running() { [[ -n "$(listeners)" ]] }
pid() { listeners | head -n 1 }

lan_ip() {
  if [[ "$OS" == Darwin ]]; then
    ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null
  else
    hostname -I 2>/dev/null | awk '{print $1}'
  fi
}

others() {
  [[ "$HOST" == 127.0.0.1 || "$HOST" == localhost ]] && return
  echo "Other devices on this network: http://$(lan_ip || echo '<this machine IP>'):$PORT"
  [[ -n "$WSL" ]] && echo "(WSL2: other devices need Windows port forwarding or mirrored networking to reach this address.)"
  echo "Passcode: $(cat "$DESK/local/passcode" 2>/dev/null)"
}

open_url() {
  if [[ "$OS" == Darwin ]]; then open "$1"
  elif command -v wslview >/dev/null; then wslview "$1"
  elif [[ -n "$WSL" ]]; then cmd.exe /c start "" "$1" >/dev/null 2>&1 || explorer.exe "$1"
  elif command -v xdg-open >/dev/null; then xdg-open "$1" >/dev/null 2>&1
  else echo "Open $1 in your browser."
  fi
}

start() {
  if running; then
    echo "Reading Desk is already running: $URL"
  else
    mkdir -p "$DESK/local"
    cd "$ROOT" && DESK_HOST="$HOST" DESK_PORT="$PORT" nohup python3 _desk/serve.py >"$LOG" 2>&1 &
    for i in {1..20}; do running && break; sleep 0.25; done
    if ! running; then
      echo "The Reading Desk didn't start. Last lines of $LOG:" >&2
      tail -n 20 "$LOG" >&2
      exit 1
    fi
    # macOS: no idle sleep while the server runs (caffeinate exits with it); a closed lid still sleeps unless "lid on"
    if [[ "$OS" == Darwin ]] && command -v caffeinate >/dev/null; then
      nohup caffeinate -i -s -w "$(pid)" >/dev/null 2>&1 &
    fi
    echo "Reading Desk started: $URL"
  fi
  others
  if [[ -z "$DESK_NO_OPEN" ]]; then open_url "$URL"; fi
}

stop() {
  if running; then
    pkill -f "_desk/serve.py"
    for i in {1..20}; do running || break; sleep 0.25; done
    echo "Reading Desk stopped."
  else
    echo "Reading Desk isn't running."
  fi
}

lid() {
  if [[ "$OS" != Darwin ]]; then
    [[ -n "$1" ]] && echo "'lid on/off' is macOS only; nothing to do on this machine."
    return
  fi
  case "$1" in
    on)  sudo pmset -a disablesleep 1 && echo "The Mac now stays awake with the lid closed. Run '$0 lid off' to undo." ;;
    off) sudo pmset -a disablesleep 0 && echo "The Mac sleeps on lid close again." ;;
    *)   pmset -g | grep -qi 'SleepDisabled *1' && echo "Lid: stays awake when closed." || echo "Lid: sleeps when closed." ;;
  esac
}


# warn when another program listens on the desk's port (it can steal localhost requests)
clash() {
  command -v lsof >/dev/null || return 0
  local other
  other=$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | awk 'NR>1 && tolower($1) !~ /^python/ {print $1" (pid "$2") on "$9}' | sort -u)
  [ -n "$other" ] && printf 'WARNING: another program also listens on port %s and may take localhost requests:\n%s\n' "$PORT" "$other"
  return 0
}
case "${1:-start}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) if running; then echo "Running: $URL"; others; else echo "Not running."; fi; lid; clash ;;
  lid) lid "$2" ;;
  *) echo "Usage: $0 [start|stop|restart|status|lid on|lid off]" >&2; exit 2 ;;
esac
