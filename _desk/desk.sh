#!/bin/zsh
# Start, stop or check the local Reading Desk (serve.py) in the background.
#   _desk/desk.sh            start it (if needed) and open it in the browser
#   _desk/desk.sh stop       stop it
#   _desk/desk.sh restart    stop, then start
#   _desk/desk.sh status     say whether it is running, and the address and passcode for other devices
#   _desk/desk.sh lid on     keep the Mac awake with the lid closed (asks for your Mac password)
#   _desk/desk.sh lid off    let it sleep on lid close again
# Settings live in _desk/local/desk.env (DESK_HOST=0.0.0.0 opens it to other devices; DESK_PORT).
# Output goes to _desk/local/server.log. While the server runs, caffeinate stops idle sleep.

DESK="${0:A:h}"
ROOT="${DESK:h}"
[[ -f "$DESK/local/desk.env" ]] && source "$DESK/local/desk.env"
PORT="${DESK_PORT:-8765}"
HOST="${DESK_HOST:-127.0.0.1}"
URL="http://localhost:$PORT"
LOG="$DESK/local/server.log"

running() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1 }
pid() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -n 1 }

others() {
  [[ "$HOST" == 127.0.0.1 || "$HOST" == localhost ]] && return
  local ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)
  echo "Other devices on this network: http://${ip:-<this Mac IP>}:$PORT"
  echo "Passcode: $(cat "$DESK/local/passcode" 2>/dev/null)"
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
    # no idle sleep while the server runs (caffeinate exits with it); a closed lid still sleeps unless "lid on"
    nohup caffeinate -i -s -w "$(pid)" >/dev/null 2>&1 &
    echo "Reading Desk started: $URL"
  fi
  others
  if [[ -z "$DESK_NO_OPEN" ]]; then open "$URL"; fi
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
  case "$1" in
    on)  sudo pmset -a disablesleep 1 && echo "The Mac now stays awake with the lid closed. Run '$0 lid off' to undo." ;;
    off) sudo pmset -a disablesleep 0 && echo "The Mac sleeps on lid close again." ;;
    *)   pmset -g | grep -qi 'SleepDisabled *1' && echo "Lid: stays awake when closed." || echo "Lid: sleeps when closed." ;;
  esac
}


# warn when another program listens on the desk's port (it can steal localhost requests)
clash() {
  local other
  other=$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | awk 'NR>1 && $1 !~ /^Python/ {print $1" (pid "$2") on "$9}' | sort -u)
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
