# Acceptance report

**Team:** Harinesh Muthu Kumar (solo run). **Date:** 2026-11-26. **Run by / reviewer:** Harinesh Muthu Kumar.
**Application commit:** `14e4e5b` (`feat: API, worker, Kafka stream, interface and tests`). **API/web digests:** not built yet (local/pre-Docker run).
**Deployment context and configuration commit:** Local Windows laptop host with `.venv`, PostgreSQL, and browser UI at `127.0.0.1:8080`; configuration commit `14e4e5b` (pending acceptance doc commit).


## 1. Execution conditions

- **Host & environment:** Windows laptop in VS Code / PowerShell with Python virtual environment `(.venv)` active and browser UI accessed at `http://127.0.0.1:8080`.
- **Databases:** Dedicated PostgreSQL databases (`campus` for app/worker/UI testing and `campus_test` ending with `_test` for `pytest` integration tests). No passwords, full DSNs, secrets, or kubeconfigs are recorded here.
- **Test DB cleaning & protection:** Integration tests run against `campus_test` with `DATABASE_URL` explicitly targeting `campus_test` before running `pytest`, keeping test isolation separate from the `campus` runtime database.
- **Starting data & preconditions:** Pre-existing test/sample datasets in the UI (`Building A`, `Try invalid-header.csv 2949`, `Try measurements-with-errors.csv 4707`, `Sensor stream (Kafka)`, and earlier test entries), plus sample CSV files under `data/`.


## 2. Results per requirement

| Reference ID | **Preconditions** | Action / command | Expected | Observed | Evidence | Result |
|---|---|---|---|---|---|---|
| Lint & unit/integration tests | `.venv` active; `DATABASE_URL` set to `campus_test` | `python -m ruff check api` and `python -m pytest -q` | Ruff passes with no issues; all pytest tests pass | `ruff` printed `All checks passed!`; `pytest` reported `21 passed, 1 warning in 2.60s` (`StarletteDeprecationWarning` in `fastapi/testclient.py`) | Terminal output in `documents/acceptance.md` / session log | passed |
| CSV deduplication & room indicators | Dataset with 63 measurements (`Building A`) present in UI | Re-uploaded duplicate CSV and ran worker | Duplicate rows not inserted twice; room indicators shown in UI | Re-upload reported 0 accepted and 63 duplicates; room indicators (`A101`, `A102`, `B201`) displayed in UI | Browser UI screenshots & worker runs | passed |
| Invalid header & worker retry | Dataset with failed `invalid-header.csv` upload (`144689bc-6510-4a3f-ae5e-e7b5ff4f7e72`) | Clicked `Retry` in UI and ran `python -m app.worker --once` in `api/` | Worker reprocesses upload and reports `Invalid header` cleanly | Worker logged `failed (Invalid header)` (`1 upload(s) processed`); UI showed `Status: failed - Invalid header` and `File refused: Invalid header` | Browser screenshot & PowerShell worker log (`2026-11-26 12:36:51`) | passed |
| API outage & recovery | UI open at `http://127.0.0.1:8080` with API running | Stopped API (`Ctrl + C`), clicked `Create`, then restarted API and created `ParisRoomRent` | Error shown when API is down; `Create` stays usable; recovery succeeds | Stopping API showed `Error 502: Bad Gateway` while `Create` stayed enabled; after restarting API, creating `ParisRoomRent` showed `Dataset "ParisRoomRent" created.` | Browser screenshots (`Error 502: Bad Gateway` & `ParisRoomRent (0 measurements)`) | passed |
| Compose persistence | Compose stack running | Not run yet | Persistent volume keeps data across recreation | Not run yet (pre-Docker stage) | `documents/acceptance.md` (pending S3/Docker run) | not run |
| API reconciliation | Kubernetes/cluster running | Not run yet | Replacement Pod reaches ready state | Not run yet | `documents/acceptance.md` | not run |
| Database failure | Stack running with DB | Not run yet | Liveness/readiness and recovery behave per spec | Not run yet | `documents/acceptance.md` | not run |
| Cloud deployment | Cloud/VM environment ready | Not run yet | Consistent version, VM context, and image refs | Not run yet | `documents/acceptance.md` | not run |
| Rollback | Newer release deployed | Not run yet | Previous API and web release restored | Not run yet | `documents/acceptance.md` | not run |
| Restore | Backup available | Not run yet | Separate target DB restored with expected data | Not run yet | `documents/acceptance.md` | not run |


## 3. Example of how to write a case

**Method example to run, not a result already obtained:**

- **Precondition:** dataset created, file `data/room-measurements-2026-10-05.csv` already ingested (63 measurements).
- **Action:** upload the same file a second time, then run the worker.
- **Expected:** upload `succeeded` with 0 accepted and 63 duplicates; `measurement_count` **still equal to 63 when read back**.
- **Observed:** to complete after running.
- **Evidence:** request, response and the following read in the same environment.
- **Conclusion:** to complete; an assertion on the `succeeded` status alone is not enough.


## 4. Deployment and recovery experiments

None of the container/cluster/cloud/rollback/restore experiments below have been executed yet at commit `14e4e5b` (currently completing pre-Docker verification):

- **Compose persistence:** not run yet.
- **API reconciliation:** not run yet.
- **Database failure:** not run yet.
- **Cloud:** not run yet.
- **Rollback:** not run yet.
- **Restore:** not run yet.


## 5. Known anomalies

| ID | Minimal reproduction | Expected/observed | Impact | Priority | Fix or workaround | State |
|---|---|---|---|---|---|---|
| ANO-1 | Run `python -m pytest -q` in `.venv` | Expected clean test output without framework deprecation warning; observed `1 warning` (`StarletteDeprecationWarning` from `fastapi/testclient.py` regarding `httpx` / `httpx2`) | Low / cosmetic; tests still pass (`21 passed`) | Low | Keep as-is unless dependency versions are upgraded in a later task | Open |
| ANO-2 | Stage/commit files on Windows in `campusdata-starter-en` | Expected silent staging; Git warns that `LF` will be replaced by `CRLF` on checkout/touch | Low / cosmetic on Windows | Low | Add `.gitattributes` if cross-platform LF enforcement is desired later | Open |


## 6. Submission summary

- **Passed criteria (at commit `14e4e5b`):** Ruff linting (`All checks passed!`), pytest suite (`21 passed`), duplicate CSV handling, invalid header reporting and worker retry (`python -m app.worker --once`), and API outage (`Error 502: Bad Gateway`) + recovery (`ParisRoomRent` created).
- **Remaining gaps & operations not run:** Compose persistence, API reconciliation, database failure, cloud deployment, rollback, and restore experiments have not been run yet.
- **Limits:** Solo verification run on a single Windows workstation; external/team reviewer pass was not performed separately.
- **Evidence location & version to assess:** Evidence is summarized in `documents/acceptance.md` and session outputs (no files placed in `proofs/` yet; any private dumps stay out of Git). Version to assess for completed pre-Docker work: commit `14e4e5b`.


## How to annotate evidence

When saving evidence files in future sessions, use the shared `proofs/sN-topic.ext` naming convention (for example `proofs/s3-persistance.txt` or `proofs/s4-reconciliation.txt`), place private/unredacted outputs only in `proofs/private/` (ignored by Git), state what the reader must check, and record actual observed values without copying course examples or leaking secrets.