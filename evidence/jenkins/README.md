# Jenkins logs

The author name on the commits was corrected after these builds, which changed the commit hashes but not
the content or the dates. The logs are left as Jenkins wrote them.

| Log | Result | Hash in the log | Same content in this history |
|---|---|---|---|
| `01-first-build-failed.log` | FAILURE, sbt could not use a temp directory owned by another user | `0ac6ac7` | `a30d295` |
| `console.log` | SUCCESS | `562410d` | `e6d8ada` |

Later commits changed the chart script, the `venv` target and documentation. Jenkins did not build them;
the same tests were run by hand on a fresh clone.
