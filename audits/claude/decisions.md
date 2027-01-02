# Decisions of the user on the weekly repo audit

Written by the audit's owner thread with the date and the user's own words or card pick. Every run reads and follows this file and never edits it.

## 2027-01-01 10:56 UTC: nothing folds, everything stays weekly

- **Question** (decision card in the thread "Assess feedback loops for routines"): "Choose how often the repo audit runs its heavy checks". The options were "Heavy checks monthly", "The audit's own Nov 8 plan" (the fold proposal of the 2026-11-08 report) and "Keep as is".
- **The user's pick:** "Keep as is". The card said beside it: "Everything stays weekly, and the audit keeps measuring the overlap."
- **For the runs:** the fold proposal of 2026-11-08 is answered. Do not list it under Decisions needed again. Every check stays in this audit, weekly, and `overlap.csv` is still written.

## 2027-01-02 07:28 UTC: accepted recommendations

- **Where:** the user's replies in the thread "List everything pending on me", 2027-01-02 07:12:53 and 07:28:27 UTC.
- **The user's words:**
  - "ok" to "Yes (my pick): the bug fix does them after its high and medium bugs. Only tests and docs change." (five repo-audit items)
  - "ok" to "Make tests fail when code opens a text file without naming its encoding. Pick: yes, together with the Windows clean-up (BUILD-03), because about 300 places need fixing first".
- **Accepted for the daily bug fix**, after its high and medium bugs:
  - RA-2026-11-01-3 with its recommendation RA-2026-11-01-8;
  - RA-2026-11-08-7, narrowed to one documentation line saying that the 13 figures are only in `metrics.json`; they are not printed in the report. Finding RA-2026-11-08-3 (no evaluation window in `report.md`) is not part of this answer and stays as it is;
  - RA-2026-11-15-3;
  - RA-2026-11-15-6;
  - RA-2026-11-22-1.
- **Accepted for the BUILD-03 clean-up:** RA-2026-11-08-6, in the same change as the sweep RA-2026-11-01-11.
- **For the runs:** these rows need no GPT verdict and no further question to the user. The next run updates their Route and Status in `recommendations.md` and `findings.md` and stops listing them under `[needs you]`. Both receiving threads were told on 2027-01-02.
