# Step 3b backlog helper

`carry_over.py` keeps the docs audit's backlog of passages a run left unread (skill v3.3, step 3b) and finds each one again on the next run through git's diff, so a backlog shrinks with every run whose commits leave its lines as they were, also when many lines are identical, and a changed passage's likeliest new line is read first. [CONTRACT-carry_over.md](CONTRACT-carry_over.md) states what it guarantees and how each input can fail.

On install, `carry_over.py` goes into the skill's live `scripts/` folder next to `audit_paths.py` and `workflow_facts.py`, and the contract section is appended to the live `scripts/CONTRACT.md`. The tests stay here.

## Use

```bash
# a run that left passages unread records them, with one --search per spelling searched for the name
# (keep the "=" and the "--")
python3 -I carry_over.py record --repo REPO --commit origin/main --name='invest-mine confirm' \
  --search='invest-mine confirm' --search='`confirm' -- README.md:83 docs/x.md:12
# the next run finds them again; read check_order first
python3 -I carry_over.py map --repo REPO --target origin/main --report <previous report>
```

## Tests

Python 3.11 or later and git. The suite needs pytest and Hypothesis; the fuzz target needs Atheris.

```bash
pytest -p no:cacheprovider test_carry_over.py          # conftest.py sets CONTRACT_CHECKS=1
CARRY_EXAMPLES=300 pytest -p no:cacheprovider test_carry_over.py   # more generated examples
python fuzz_carry.py -atheris_runs=1000000 <corpus folder>         # the backlog and record parsers
```

What they cover: ChatGPT's case of 2026-11-28 (21 and 45 identical passages, cap 20, three runs with no merge), ChatGPT's case of 2026-11-29 (a passage rewritten from `invest-mine confirm` to `` `confirm ``, in place or moved into another file, with no full spelling left anywhere, against unchanged, same-literal, removed and unrecorded-spelling controls, and the rewritten passage kept through a run whose cap leaves it unread), spelling lists in records and on the command line, reports from skill v3.3 that lost their block, ChatGPT's case of 2026-11-30 (such a report's records rebuilt from its Health entries in the format the skill's report template gives: an unread passage written only as `` `confirm ``, a row respelled on the new target and a record kept from an older commit, all read once under the cap of 20; also an entry for a line from a CRLF file, and the fallback for an entry without commit and spellings), a location whose record could not be read back, a SHA-256 repository, shifted, edited, moved, renamed, rewritten, deleted and binary files, CRLF, merges, TODO-id prefixes, paths with spaces, hostile git configuration and environment, files that are not valid UTF-8, indented and unreadable backlog fences, paths outside the searched Markdown, rows rewritten every week, every exit code, and two generated properties: random edits (respelling included) never lose a passage that still holds one of its spellings, and a backlog of 1 to 70 identical passages under caps of 1 to 25 drains without reading a passage twice.

Coverage: 99% of branches (`coverage run --branch`); the three branches left are the copy-status path (`-M` never reports copies), an output that always ends in NUL, and the `__main__` line.

Mutation testing (mutmut 3, 1,305 mutants): 1,125 caught (86%; three of them by running into an endless loop), after seven more tests for survivors of the first run. Of the 180 that survive, 107 change only an error, help or reason text. Three drop the output capture of `git_ok`, which would print a commit id before the JSON: the command-line test catches each of them when applied by hand, but mutmut does not run its mutants in a child process. The other 70 cannot change what the script prints for any input it accepts: timeouts in the git wrappers; encoding names (`UTF-8` for `utf-8`, or the locale's default, UTF-8 here); JSON indentation; `rev-parse` flags on a commit already checked; git flags with no effect at the repository root or between two blobs (`--no-relative`, `--no-ext-diff`, `--no-color` for `--name-status`, `--no-textconv`, `--indent-heuristic`); the copy status, which `-M` never reports; assertions used only to narrow types; contract checks already implied by an earlier one (every `changed` location is also in `check_order`, which an earlier check compares in full); conditions already decided by an earlier branch (in `map_line`, a line inside a hunk returns before the shift test; in `record`, an empty path or a line 0 fails the record check anyway); a trailing empty line, which never holds a spelling; split limits on `git grep` text that cannot hold a NUL (`-I` skips binary files); the binary-file marker in `added_lines` (whose hits `git grep -I` skips anyway); and bounds in the ordering of changed passages that no input reaches (with `-U0`, a changed line right after a hunk belongs to that hunk).
