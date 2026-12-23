

# AuthSight
Offline statistical analysis of login logs for defenders.

![AuthSight](docs/main.png)

    pip install -r requirements.txt
    python run.py

Input: sshd auth.log, or CSV with columns `time,ip,user,result` (ISO time, result `success` or `fail`).

## Method
- Robust z-score (median/MAD) of failures per source, and of failures per time bucket
- Coefficient of variation of the gaps between failures (low = machine-like)
- Rules: burst, password spray, success after 5+ failures within an hour

Findings are leads to investigate, not proof. z-scores mean little with only a few sources.

Python 3.11+. License: GPL-3.0 (PyQt6).
