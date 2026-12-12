#!/usr/bin/env bash
# FileSentry (bash edition): small file integrity monitor for Linux.
# Requires bash 4.4+, GNU findutils and coreutils. Optional: inotify-tools, libnotify.
export LC_ALL=C.UTF-8
umask 077

DATA=${FILESENTRY_HOME:-$HOME/.filesentry-sh}
TARGETS=$DATA/targets BASEFILE=$DATA/baseline LOG=$DATA/events.jsonl TRIGGER=$DATA/inotify
declare -A BASE SNAP CUR ACTIVE
EVENTS=() FRESH=()
RUNNING=0 VIEW=monitor LAST=never MSG="" WATCHER=""

die() { printf 'filesentry: %s\n' "$*" >&2; exit 2; }
setting() { local v; v=$(cat "$DATA/$1" 2>/dev/null); printf '%s' "${v:-$2}"; }
clean() { printf '%s' "${1//[[:cntrl:]]/?}"; }
valid_interval() { [[ $1 =~ ^[1-9][0-9]{0,3}$ ]]; }

# File names are escaped so that one record always stays on one line.
escape() {
    local p=${1//\\/\\\\}
    p=${p//$'\n'/\\n}
    printf '%s' "${p//$'\t'/\\t}"
}

load_targets() { TARGET_LIST=(); [[ -f $TARGETS ]] && mapfile -d '' TARGET_LIST <"$TARGETS"; }

save_targets() {
    : >"$TARGETS"
    ((${#TARGET_LIST[@]})) && printf '%s\0' "${TARGET_LIST[@]}" >"$TARGETS"
    rm -f "$BASEFILE"; BASE=() ACTIVE=() CUR=(); stop_watch
}

add_target() {
    local p=${1/#\~/$HOME} t
    [[ -e $p || -L $p ]] || { MSG="Not found: $(clean "$p")"; return 1; }
    p=$(realpath -s -- "$p")
    for t in "${TARGET_LIST[@]}"; do [[ $t == "$p" ]] && return 0; done
    TARGET_LIST+=("$p"); save_targets
    MSG="Added. Build a new baseline."
}

remove_target() {
    local t keep=() found=1
    for t in "${TARGET_LIST[@]}"; do
        if [[ $t == "$1" ]]; then found=0; else keep+=("$t"); fi
    done
    ((found)) && { MSG="Not a watched target"; return 1; }
    TARGET_LIST=("${keep[@]}"); save_targets
    MSG="Removed. Build a new baseline."
}

# Fill SNAP: key -> "hash|size|mode|uid|gid". Unreadable paths get hash UNREADABLE.
snapshot() {
    SNAP=()
    local t type size mode uid gid link path hash err
    for t in "${TARGET_LIST[@]}"; do
        if [[ ! -e $t && ! -L $t ]]; then
            err=$(stat -- "$t" 2>&1 >/dev/null)
            [[ $err == *"Permission denied"* ]] && SNAP[$(escape "$t")]="UNREADABLE|0|-|0|0"
            continue
        fi
        while IFS= read -r -d '' type && IFS= read -r -d '' size && IFS= read -r -d '' mode &&
              IFS= read -r -d '' uid && IFS= read -r -d '' gid && IFS= read -r -d '' link &&
              IFS= read -r -d '' path; do
            case $type in
                l) hash=$(printf '%s' "$link" | sha256sum) ;;
                f) hash=$({ sha256sum <"$path"; } 2>/dev/null) || hash=UNREADABLE ;;
                d) hash=UNREADABLE ;;
            esac
            SNAP[$(escape "$path")]="${hash%% *}|$size|$mode|$uid|$gid"
        done < <(find "$t" -samefile "$DATA" -prune -o \
            \( \( -type f -o -type l \) -o \( -type d \( ! -readable -o ! -executable \) \) \) \
            -printf '%y\0%s\0%M\0%U\0%G\0%l\0%p\0' 2>/dev/null)
    done
}

save_baseline() {
    local key h s m u g
    for key in "${!SNAP[@]}"; do
        IFS='|' read -r h s m u g <<<"${SNAP[$key]}"
        [[ $h == UNREADABLE ]] && continue
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$h" "$s" "$m" "$u" "$g" "$key"
    done >"$BASEFILE.tmp" && mv -f "$BASEFILE.tmp" "$BASEFILE"
}

load_baseline() {
    BASE=()
    [[ -f $BASEFILE ]] || return 1
    local h s m u g key
    while IFS=$'\t' read -r h s m u g key; do BASE[$key]="$h|$s|$m|$u|$g"; done <"$BASEFILE"
}

baseline_id() {
    local h=none
    [[ -f $BASEFILE ]] && h=$(sha256sum <"$BASEFILE")
    printf '%s' "${h:0:16}"
}

build_baseline() {
    ((${#TARGET_LIST[@]})) || { MSG="Add at least one file or folder"; return 1; }
    stop_watch
    snapshot
    save_baseline || { MSG="Cannot write baseline"; return 1; }
    load_baseline; ACTIVE=() CUR=()
    local skipped=$((${#SNAP[@]} - ${#BASE[@]}))
    MSG="Baseline built: ${#BASE[@]} file(s), $skipped unreadable"
    LAST=$(date +%T)
}

under_unreadable() {
    local dir=$1
    while [[ $dir == */* ]]; do
        dir=${dir%/*}
        [[ -n $dir && ${SNAP[$dir]-} == UNREADABLE* ]] && return 0
    done
    return 1
}

# Keys are attacker-controlled file names: never use them in (( )) or [[ -v ]].
compare() {
    CUR=()
    local key old new oh os om ou og nh ns nm nu ng
    local -A seen=()
    for key in "${!BASE[@]}" "${!SNAP[@]}"; do
        [[ -n ${seen[$key]+x} ]] && continue
        seen[$key]=1
        old=${BASE[$key]-} new=${SNAP[$key]-}
        IFS='|' read -r oh os om ou og <<<"$old"
        IFS='|' read -r nh ns nm nu ng <<<"$new"
        if [[ $nh == UNREADABLE ]] || { [[ -z $new ]] && under_unreadable "$key"; }; then
            CUR[$key]="unreadable|critical|Cannot read"
        elif [[ -z $new ]]; then
            CUR[$key]="removed|critical|File no longer exists"
        elif [[ -z $old ]]; then
            CUR[$key]="added|warning|New file, $ns bytes (${nh:0:12})"
        elif [[ $oh != "$nh" ]]; then
            CUR[$key]="modified|critical|${oh:0:12} -> ${nh:0:12}, $os -> $ns bytes"
        elif [[ "$om $ou $og" != "$nm $nu $ng" ]]; then
            CUR[$key]="metadata|warning|$om $ou:$og -> $nm $nu:$ng"
        fi
    done
}

json() { local s=${1//\\/\\\\}; s=${s//\"/\\\"}; clean "$s"; }

record() { # kind severity detail key
    local stamp
    stamp=$(date '+%F %T')
    FRESH+=("$stamp  $2  $1  $(clean "$4")  $3")
    printf '{"time":"%s","kind":"%s","severity":"%s","path":"%s","detail":"%s"}\n' \
        "$stamp" "$1" "$2" "$(json "$4")" "$(json "$3")" >>"$LOG"
}

scan() {
    snapshot; compare
    FRESH=()
    local key kind sev detail
    for key in "${!CUR[@]}"; do
        # The detail holds the new hash, so a second edit alerts again.
        [[ ${ACTIVE[$key]-} == "${CUR[$key]}" ]] && continue
        IFS='|' read -r kind sev detail <<<"${CUR[$key]}"
        record "$kind" "$sev" "$detail" "$key"
    done
    for key in "${!ACTIVE[@]}"; do
        [[ -n ${CUR[$key]+x} ]] || record restored info "Matches baseline again" "$key"
    done
    ACTIVE=()
    for key in "${!CUR[@]}"; do ACTIVE[$key]=${CUR[$key]}; done
    LAST=$(date +%T)
    if ((${#FRESH[@]})); then
        EVENTS=("${FRESH[@]}" "${EVENTS[@]}"); EVENTS=("${EVENTS[@]:0:500}")
        printf '\a'
        command -v notify-send >/dev/null &&
            notify-send -u critical "FileSentry alert" "${#FRESH[@]} integrity event(s)" 2>/dev/null
        MSG="${#FRESH[@]} new integrity event(s)"
    fi
}

start_watch() {
    command -v inotifywait >/dev/null || return 0
    : >"$TRIGGER"
    local skip
    skip=$(realpath -- "$DATA" | sed 's/[][\.*^$+?(){}|]/\\&/g')
    inotifywait -m -q -r --exclude "^$skip" -e modify,create,delete,move,attrib \
        "${TARGET_LIST[@]}" >>"$TRIGGER" 2>/dev/null &
    WATCHER=$!
}

stop_watch() { [[ -n $WATCHER ]] && kill "$WATCHER" 2>/dev/null; WATCHER=""; RUNNING=0; }

set_theme() {
    local bg=255 fg=235 ac=29 bad=124
    [[ $THEME == dark ]] && { bg=234; fg=253; ac=79; bad=167; }
    N=$'\e[0m\e[48;5;'$bg$'m\e[38;5;'$fg'm' A=$'\e[38;5;'$ac'm' R=$'\e[38;5;'$bad'm' B=$'\e[1m'
}

line() { OUT+="$N ${2-}${1:0:COLS-2}$N"$'\e[K\n'; }

draw() {
    local rows=24 i e color dev=0 bad=0 state=Stopped
    read -r rows COLS < <(stty size 2>/dev/null) || COLS=80
    for e in "${CUR[@]}"; do if [[ $e == unreadable* ]]; then ((bad++)); else ((dev++)); fi; done
    ((RUNNING)) && state=Monitoring
    OUT=$'\e[H'
    line "FileSentry  |  $state  |  view: $VIEW" "$A$B"
    line ""
    line "Files in baseline: ${#BASE[@]}   Deviations: $dev   Unreadable: $bad   Last scan: $LAST"
    line "Baseline ID: $(baseline_id)   Full rescan every ${INTERVAL}s"
    line ""
    if [[ $VIEW == monitor ]]; then
        line "Watched files and folders" "$B"
        for ((i = 0; i < ${#TARGET_LIST[@]} && i < rows - 10; i++)); do
            line "$((i + 1)). $(clean "${TARGET_LIST[i]}")"
        done
        ((${#TARGET_LIST[@]})) || line "Nothing yet. Press a to add a file or folder."
    else
        line "Alerts (newest first)" "$B"
        for ((i = 0; i < ${#EVENTS[@]} && i < rows - 10; i++)); do
            color=""
            [[ ${EVENTS[i]} == *"  critical  "* ]] && color=$R
            line "${EVENTS[i]}" "$color"
        done
        ((${#EVENTS[@]})) || line "No alerts."
    fi
    line ""
    line "$MSG" "$A"
    line "[a]dd [r]emove [b]aseline [s]tart/stop [i]nterval [t]heme [Tab] view [c]lear [q]uit" "$A"
    printf '%s\e[J' "$OUT"
}

ask() { # prompt -> REPLY
    printf '%s\e[?25h\n' "$N"
    read -e -r -p "$1" || REPLY=""
    printf '\e[?25l\e[2J'
}

cleanup() { stop_watch; printf '\e[0m\e[?25h\e[?1049l'; }

ui() {
    [[ -t 0 && -t 1 ]] || die "the interface needs a terminal (use 'check' or 'watch')"
    trap cleanup EXIT
    trap 'exit 130' INT TERM
    trap 'printf "\e[2J"' WINCH
    set_theme
    printf '\e[?1049h\e[?25l%s\e[2J' "$N"
    local key next=0
    while true; do
        if ((RUNNING)) && { ((SECONDS >= next)) || [[ -s $TRIGGER ]]; }; then
            : >"$TRIGGER"
            scan
            next=$((SECONDS + INTERVAL))
        fi
        draw
        IFS= read -rsn1 -t 1 key || continue
        case $key in
            q) break ;;
            a) ask "Path to add: "; [[ -n $REPLY ]] && add_target "$REPLY" ;;
            r) ask "Number to remove: "
               if [[ $REPLY =~ ^[1-9][0-9]{0,3}$ ]] && ((REPLY <= ${#TARGET_LIST[@]})); then
                   remove_target "${TARGET_LIST[REPLY - 1]}"
               fi ;;
            b) if [[ -f $BASEFILE ]]; then ask "Trust current file states? [y/N] "; else REPLY=y; fi
               [[ $REPLY == [yY] ]] && build_baseline ;;
            s) if ((RUNNING)); then stop_watch; MSG=Stopped
               elif [[ -f $BASEFILE ]]; then RUNNING=1 next=0 MSG=""; start_watch
               else MSG="Build a baseline first"; fi ;;
            i) ask "Interval in seconds: "
               if valid_interval "$REPLY"; then INTERVAL=$REPLY; echo "$INTERVAL" >"$DATA/interval"; fi ;;
            t) [[ $THEME == light ]] && THEME=dark || THEME=light
               echo "$THEME" >"$DATA/theme"; set_theme; printf '%s\e[2J' "$N" ;;
            $'\t') [[ $VIEW == monitor ]] && VIEW=alerts || VIEW=monitor ;;
            c) EVENTS=() ;;
        esac
    done
}

usage() {
    cat <<'HELP'
Usage: filesentry.sh [command]
  (none) | ui          interactive terminal interface
  add PATH...          watch files or folders
  remove PATH...       stop watching
  list                 show targets
  baseline             trust the current state
  check                scan once; exit 0 clean, 1 deviations, 2 error
  watch [SECONDS]      monitor without the interface
Data directory: ~/.filesentry-sh (override with FILESENTRY_HOME)
HELP
}

mkdir -p "$DATA" || die "cannot create $DATA"
INTERVAL=$(setting interval 5); valid_interval "$INTERVAL" || INTERVAL=5
THEME=$(setting theme light)
load_targets
load_baseline

cmd=${1:-ui}
(($#)) && shift
case $cmd in
    ui) ui ;;
    add) for p; do add_target "$p" || die "$MSG"; done ;;
    remove) for p; do remove_target "$(realpath -s -m -- "$p")" || die "$MSG"; done ;;
    list) for p in "${TARGET_LIST[@]}"; do clean "$p"; echo; done ;;
    baseline) build_baseline || die "$MSG"; echo "$MSG. ID: $(baseline_id)" ;;
    check)
        [[ -f $BASEFILE ]] || die "build a baseline first"
        scan >/dev/null
        ((${#FRESH[@]})) && printf '%s\n' "${FRESH[@]}"
        ((${#CUR[@]} == 0)) ;;
    watch)
        [[ -f $BASEFILE ]] || die "build a baseline first"
        every=${1:-$INTERVAL}; valid_interval "$every" || die "invalid interval"
        trap stop_watch EXIT; trap 'exit 130' INT TERM
        start_watch
        while true; do
            : >"$TRIGGER"
            scan
            ((${#FRESH[@]})) && printf '%s\n' "${FRESH[@]}"
            for ((i = 0; i < every; i++)); do sleep 1; [[ -s $TRIGGER ]] && break; done
        done ;;
    help | -h | --help) usage ;;
    *) usage; exit 2 ;;
esac
