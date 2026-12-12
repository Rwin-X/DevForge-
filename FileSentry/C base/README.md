
# FileSentry (C edition)

File integrity monitor for Linux with a terminal interface. No external libraries.

## Build and run
    make
    ./filesentry

Keys: `a` add, `r` remove, `b` baseline, `s` start/stop, `i` interval, `t` light/dark theme, `Tab` monitor/alerts, `c` clear, `q` quit.

## Commands
    ./filesentry add /etc/passwd /etc/ssh
    ./filesentry baseline
    ./filesentry check      # exit 0 clean, 1 deviations, 2 error
    ./filesentry watch 10

Data directory: `~/.filesentry-c` (override with `FILESENTRY_HOME`). Not compatible with other editions.
Desktop notifications use `notify-send` when present.

## Limits
The baseline is not signed, the tool does not identify who changed a file, and changes reverted between two scans can be missed.
