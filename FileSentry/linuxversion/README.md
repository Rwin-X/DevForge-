# FileSentry (bash edition)

Lightweight file integrity monitor for Linux with a terminal interface.

## Run
    chmod +x filesentry.sh
    ./filesentry.sh

Keys: `a` add, `r` remove, `b` baseline, `s` start/stop, `i` interval, `t` light/dark theme, `Tab` monitor/alerts, `c` clear, `q` quit.

## Without the interface
    ./filesentry.sh add /etc/passwd /etc/ssh
    ./filesentry.sh baseline
    ./filesentry.sh check      # exit 0 clean, 1 deviations, 2 error
    ./filesentry.sh watch 10

## Requirements
bash 4.4+, GNU findutils and coreutils.
Optional: `inotify-tools` (instant detection), `libnotify-bin` (desktop notifications).

Protected files such as `/etc/shadow` need root; with `sudo`, data goes to root's home.

## Limits
The baseline is not signed, the tool does not identify who changed a file, and changes reverted between two scans can be missed.
The data format is not compatible with the Python edition.
