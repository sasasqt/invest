#### Reviewer 2 exact reviewed ranges

Commit `1d06cd49704ccb706a9994dae0589154694de1bc`, tree `d51a60b103dbe0d20eabf25d265854abedef30b7`. Ranges are inclusive. Paths refer to this commit.

| Source | Lines or evidence |
|---|---|
| `.github/workflows/ci.yml` | 1–81, including jobs 12–30, 32–57 and 59–81 |
| `.github/workflows/audit-runtime.yml` | 1–19, 53–82, 119–167 for workflow scope |
| `pyproject.toml` | 1–26, 58–67 |
| `data-pipeline/data-preparation/pyproject.toml` | 1–15 |
| `data-mining-framework/pyproject.toml` | 1–19 |
| `strategy-evaluation/pyproject.toml` | 1–19 |
| `tests/test_pipeline.py` | 1–79, 110–654 |
| `scripts/synthetic_workflow.sh` | 1–37 |
| `scripts/historical_workflow.sh` | 1–233 |
| `scripts/save_run.py` | 1–59, 106–152 and matching lines 86, 145–147 and 181 in remaining material |
| `strategy-evaluation/src/invest_evaluation/cli.py` | 1–77; `rg` matches for provenance writes at 279, 297–298, 343 and 358–359 |
| `strategy-evaluation/tests/test_stats_and_cli.py` | 461–505 |
| `strategy-evaluation/tests/conftest.py` | 1–19 |
| `data-mining-framework/tests/conftest.py` | 1–33 |
| `tests/test_save_run.py` | 227–276 |
| `.gitignore` | 1–41 |
| `README.md` | 107, 118, 122–128, 141 from repository text search |
| `CI_CD_GUIDELINES.md` | 1–80 |
| `PYTHON_GUIDELINES.md` | matching line 36 and 111–153 |
| Exact-head push `CI` run 49475065589 | Job outcomes, install/test steps, Python versions, checkout Git version, result counts, and wheel pipeline warning lines read from log excerpts for job IDs 152304529229, 152304529221, 152304528911, 152304529249, 152304529298 and 152304529268 |

#### Crossover additions

| Source | Lines or evidence |
|---|---|
| `tests/test_pipeline.py` | 75–113 read to close the first-pass line gap; cumulative 1–654 |
| `strategy-evaluation/src/invest_evaluation/cli.py` | 270–305, 335–365, including each child manifest assignment |
| `PYTHON_GUIDELINES.md` | 23–46, including dependency and subprocess-path policies |
| `scripts/check_dist_license.py` | 50–130, including specific read headers at 89–93 |
| `uv.lock` | Relevant marker matches at 110, 203, 485–488, 505–507, 525–527 and 827–828; package records at 818–820, 960–962, 1044–1046, 1128–1130, 1137–1142, 1311–1313 and 1372–1374 |
| `data-mining-framework/src/invest_mining/expressions.py` | 33, 735, 738 from pinned GitHub text |
| `strategy-evaluation/src/invest_evaluation/engine.py` | 41, 353 from pinned GitHub text |
| `data-pipeline/data-preparation/README.md` | 3, 27, 43 from pinned GitHub text |
| `docs/audits/open-bugs.md` | 39–42, especially the prior mixed-revision finding at 41 |
| `TODO.md` and PR #61 | Pinned main 90–98; PR #61 open/unmerged and its proposed `REVIEW-65` in `TODO.md:94` at head `a547a793ec90aea87692d549671909d627ea8fbf` |
| Reviewer 1 initial and delivery worksheet | Entire `reviewer1-initial.md` and `delivery-reference.json` after independent notes saved |
| Prior published audit | 18 December report lines 3–7, `GA-2026-12-18-1` |
| Exact-head push `CI` run 49475065589 | Raw historical versions for six jobs extracted by matching installation receipt lines. Pinned checkout SHA corroborated in wheel, evaluation and both checks logs. |
| Local source compared to connector blobs | `.github/workflows/ci.yml`, `tests/test_pipeline.py`, `scripts/historical_workflow.sh`, `scripts/save_run.py`, `CI_CD_GUIDELINES.md` and `PYTHON_GUIDELINES.md` matched at pinned ref |
