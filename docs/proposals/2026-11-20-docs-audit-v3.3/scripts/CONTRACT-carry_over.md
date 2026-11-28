# carry_over.py: contract and failure modes

Read-only helper for the docs audit's step 3b: it keeps the backlog of passages a run left unread and finds each one again on the next run. Standard library only. Its only child processes are read-only git commands (`rev-parse`, `cat-file`, `merge-base`, `show`, `diff`, `grep`), each with a 120-second timeout. No network, and it writes no file. On install this section is appended to the live `scripts/CONTRACT.md`.

## Contract

Preconditions
1. A backlog record is a JSON object with `name`, `search` (default: the name), `path` and `commit` as non-empty strings, `text` as a string and `line` as a positive integer (not a boolean). `path` is relative, has no `..` part, newline or NUL; `name`, `search` and `path` have no NUL and can be passed to git as file-system bytes; `commit` is 7 to 40 lowercase hex digits. A record that breaks this becomes an `error` item ("bad record"); the run goes on.
2. `--repo` is a git clone and `--target` names a commit in it.
3. `--report` is UTF-8 text with at most one block that opens with ```` ```json 3b-backlog ```` (indentation allowed) and holds a JSON array, and no other line that opens a fence naming `3b-backlog`; `--backlog` is UTF-8 text holding a JSON array of values Python can read (an integer of more than 4,300 digits is not).

Postconditions of `map`
1. Exit 2 if and only if precondition 2 or 3 fails. The error goes to stderr and nothing to stdout.
2. Otherwise stdout is one JSON object with `target` (the full commit), `items` and `check_order`. `items` has one entry per record, in the backlog's order, and each entry's `index` is its record's position.
3. An item's status is `mapped`, `changed`, `closed`, `resync` or `error`. A `mapped` item has exactly one location, a `changed` item one or more, and the other three none, but a reason.
4. `mapped`: git's diff from the record's commit to the target leaves the record's line unchanged, and the location is that same line at the target (its text equal to the line at the commit, character for character). Among identical lines it is the line the diff keeps in place, not another copy.
5. `changed`: the locations are exactly the lines at the target that contain the search text and that the diff since the record's commit adds, over the searched Markdown (`*.md` without `runs/`, `docs/reviews/`, `docs/audits/` and `TODO.md`). The likeliest successor comes first: the lines of the hunk that replaced the record's line, nearest its old offset; then the rest in path and line order. A file that is new at the target, or renamed and rewritten past git's rename threshold, counts as added in full. `closed`: there is no such line.
6. `check_order` lists the locations of the `mapped` items in backlog order, then those of the `changed` items round-robin (every item's first location, then every item's second, and so on), each `(name, path, line)` once, and each with its name, search text and the target's line text.
7. `resync`: the record cannot be checked against its commit, because the commit is not in the clone or not an ancestor of the target, the path or line does not exist at that commit, or the line there does not contain the search text or does not start with the saved text, or the path is not one of the searched Markdown files at that commit (as `git grep` with the search text names them). A failing `cat-file`, `merge-base` or `show` while answering one of these questions also gives `resync`: the name is searched again, so nothing is lost. `error`: a git command failed for that record, or the diff's mapping disagreed with the target's text. Neither is ever reported as `mapped`, `changed` or `closed`.
8. Exit 1 if and only if at least one item is `error`; otherwise exit 0.
9. The same inputs give the same output, as ASCII-only JSON. The user's git configuration (colour, `grep.column`, `diff.relative`, `diff.renames`, `diff.algorithm`, `diff.interHunkContext`, an external diff, textconv) does not change it, nor do the environment variables that point git elsewhere or change pathspec matching (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_*_PATHSPECS` and the like; they are removed for git's child processes).

Postconditions of `record`
10. Exit 0: stdout is a JSON array with one record per location, in order, each meeting precondition 1, with the full commit and the first 80 characters of the line at that commit. Exit 2, with nothing on stdout, when a location is not `PATH:LINE`, does not exist at the commit, or its line does not contain the search text.

Progress (what step 3b relies on)
11. With no commit between two runs, every record that `record` made at the current commit comes back `mapped` to its own line. So a run that reads `check_order` up to its cap reads only passages it has not read before, and a backlog of n passages under a cap c is read in full in ceil(n / c) runs, also when all n lines are identical. When commits change carried lines, each changed passage's likeliest successor is read first; the backlog stays bounded by the name's hits, but need not shrink while those lines keep changing (tested: 45 rows, cap 20, every row rewritten each week, all read within three runs).

When `CONTRACT_CHECKS=1`, the script asserts postconditions 2, 3 and 6, that every `check_order` text is the target's line and contains the search text, that every `changed` location contains the search text, and precondition 1 for `record`'s output. The rest of 4 and 5 ("the line the diff keeps", "exactly the lines the diff adds") and 11 cannot be seen by a running script; the test suite checks them against git on throwaway repositories: hand-picked cases check "exactly", and generated edits check that a passage still naming its text is never missing.

## Failure modes

| Input or resource | Failure | What the script does |
|---|---|---|
| Backlog file | Missing, unreadable or not UTF-8 | Exit 2 |
| Backlog file | Not JSON, not an array, nested too deep, or an integer too long for Python | Exit 2 |
| Report | No `3b-backlog` block (a v3.2.1 report, or a run with nothing left unread) | Empty backlog; exit 0 |
| Report | Two or more blocks | Exit 2 |
| Report | Block indented (inside a list item) | Read like any other |
| Report | A line that opens a fence naming `3b-backlog` the script cannot read (four backticks, tildes, `JSON`, inside a quote) | Exit 2, so step 3b keeps every record |
| A record | Not an object, a field missing or of the wrong type, `line` 0 or a boolean, an absolute path or `..`, a commit that is not hex | That item `error` ("bad record"); the others are still mapped; exit 1 |
| Repository or target | Not a clone, or the target is not a commit | Exit 2 |
| Saved commit | Not in the clone (shallow clone, garbage-collected) | `resync` |
| Saved commit | Not an ancestor of the target (main was rewritten) | `resync` |
| Saved path or line | Missing at that commit | `resync` |
| Saved text | Not the start of the line at that commit (a hand-edited report) | `resync` |
| Saved path | Outside the searched Markdown (`TODO.md`, `runs/`, `./README.md`), so the diff never lists it | `resync`, never mapped by its unchanged line number |
| A record | A name, search text or path with a NUL, or one git cannot be given (a lone surrogate) | `error` ("bad record") |
| A git command | Fails, takes over 120 seconds, or git is missing | That item `error`; exit 1 (for the target check: exit 2) |
| `git diff --name-status` output | An entry it does not know, or cut short | That item `error` |
| `git grep` output | Not `commit:path NUL line NUL text` | That item `error` |
| Diff mapping | Disagrees with the target's text | `error`, never `mapped` |
| Tracked file | Renamed, and git pairs the rename | The line is mapped through the rename's hunks |
| Tracked file | Renamed and rewritten, so git does not pair it | Its lines at the new path count as added: `changed` |
| Tracked file | Deleted, or moved into an excluded path | `closed`, unless a line added elsewhere names the text |
| Tracked file | Becomes binary | No hunks, and `git grep -I` skips it: `closed`, unless named elsewhere |
| Line endings | File converted to CRLF | Every line is changed: `changed`, with every hit in the file |
| Identical lines | Many lines with the same text | Mapped by position through the diff, not by text |
| Churn | A commit rewrites every carried line each week (a generated table) | Each passage's likeliest new line first, round-robin across passages: every line is read within a few runs |
| A name that starts with `-` | Such as `--config` | Pass `--name=--config` and put `--` before the locations |
| Paths with spaces or non-ASCII | | Handled (`-z`, `core.quotePath=false`) |
| A Markdown file that is not valid UTF-8 | | Read with `surrogateescape`; the JSON output escapes every non-ASCII character, so it stays valid and the next run reads back the same text |
| User git configuration | `color.*`, `grep.column`, `diff.relative`, `diff.renames`, `diff.algorithm`, `diff.interHunkContext`, `diff.external`, textconv | Overridden on the command line; tested |
| Environment | `GIT_DIR`, `GIT_WORK_TREE`, `GIT_LITERAL_PATHSPECS` and the like | Removed for git's child processes; tested |
| Target is a merge commit | | The diff is tree to tree, so a merge is no different |

Existing tools considered first (rule 23): `git blame --reverse` gives the last commit at which a line still existed, not where it is now, and works one file at a time; `git log -L` follows a range within a file but not into other files. `git diff -U0` hunks give exact positions, so the script uses them. No maintained Python package (GitPython, PyDriller) adds line tracking across files.
