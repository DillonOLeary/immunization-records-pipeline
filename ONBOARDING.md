# Onboarding a district

One district = one GCP project = one `infra/districts/<name>.json` = one
instance of the district Terraform module.

**PHI rule:** real rosters and records never enter this repo (not
commits, issues, or logs). They live only in the district's bucket and
Drive folder.

## 1. AISR access [external]

The district enrolls with MDH for AISR bulk-query access (its MIIC contact
usually starts this; allow days to weeks). You get an AISR username and
password.

## 2. Platform bootstrap [terminal, once ever]

Already done if any district is live.

1. Apply `infra/bootstrap/` (Workload Identity pool and deployer service
   account; no keys exist anywhere). A fork must set `github_repo` first.
2. Set GitHub repository **Variables**: `GCP_WIF_PROVIDER` and
   `GCP_DEPLOYER_SA` (bootstrap outputs), `GCP_PROJECT`, `GCP_REGION`.

## 3. Declare the district [terminal]

1. Copy `infra/districts/sandbox.json.example` to
   `infra/districts/<name>.json`; new districts set `create_project: true`
   and a billing account.
2. `terraform plan` in `infra/`, read the whole diff, apply. Humans apply
   Terraform; CI only validates.

`schedule` is the run cadence (cron, in `time_zone`) and `period_format`
its period: monthly runs keep `%Y-%m`; twice a month (ISD 197: the 13th
and 28th) uses `%Y-%m-{half}`, so a retry inside a half never resends a
roster. `canary_schedule`
defaults to every Monday plus the day before, `tick_schedule` to every
3 hours. Choose the cadence with the district: every
run emails its nurses.

## 4. Secrets [terminal]

Terraform creates empty shells. Fill the MIIC ones, the account that
logs into AISR (values never touch Terraform state):

```sh
printf '%s' '<value>' | gcloud secrets versions add miic-username --project <project> --data-file=-
printf '%s' '<value>' | gcloud secrets versions add miic-password --project <project> --data-file=-
```

With Infinite Campus rosters (step 6), fill `infinite-campus-username`
and `infinite-campus-password` the same way: an IC account that can run
the district's MIIC ad hoc filter in Data Export. MIIC passwords expire
every 60 days; update `miic-password` when they do, or the next weekly
canary fails.

## 5. Drive folder [console]

1. Create an OAuth 2.0 Client ID (Desktop app) in the GCP console and
   download its JSON.
2. Run `uv run infra/scripts/setup_google_drive_oauth.py credentials.json
   --project <project>`; it stores the three `drive-*` secrets. Then delete
   the JSON.
3. Optional, the import-queue emails: put who gets them in the
   `notification-recipients` secret (nurses come from AISR by themselves).
   Change it the same way any time; no deploy:

   ```sh
   printf '%s' '{"importers": ["..."], "escalation": ["..."], "also_cleared": []}' \
     | gcloud secrets versions add notification-recipients --project <project> --data-file=-
   ```
4. Create the folder in that account's Drive, share it with the district's
   health staff, set `google_drive_folder_id` in the district JSON, and
   re-apply.

## 6. Rosters [terminal]

The schools are the ones AISR lists for the account; a new one is included
by itself. Either:

- set `infinite_campus` in the district JSON (its base URL, login app name,
  and the saved ad hoc filter that produces MIIC's layout), and runs export
  every school's active calendars fresh. `exclude_calendars` keeps some out
  (`VPK-PK` for `26-27VPK-PK`; correct it if the code changes). Re-apply; or
- upload each school's roster CSV to
  `gs://<data-bucket>/rosters/<school_id>.csv` by hand.

A school AISR stops listing stays in the bucket's `schools.json`, and fails
loudly, until that file is deleted (the next run rebuilds it).

## 7. Verify [terminal]

```sh
gcloud run jobs execute pipeline-job --args=canary,--trigger,manual \
  --region <region> --project <project>
uv run mn-immunization status --bucket <data-bucket>   # canary -> RunCompleted
```

**Never run `run` as a rehearsal**: it emails every nurse. The first real
run should be the scheduled one, with the district told to expect it.

## Operations

| Task | When | How |
|---|---|---|
| Canary, run, ticks | per schedule | automatic; failures email |
| Import a delivered diff, then delete it from Drive | per delivery | school health staff (the deletion is the acknowledgment) |
| Refresh rosters | before each run | automatic with `infinite_campus`; otherwise export from IC and upload |
| Respond to an alert | on email | `uv run mn-immunization status --bucket <data-bucket>`; a failed period stays closed until `--args=run,--trigger,manual` reopens it |
| Merge Dependabot PRs | weekly-ish | by hand: merging to `main` deploys |
| Rotate a credential | as needed | add a secret version (steps 4, 5) |
| Drive out of sync, or cache lost | as needed | `gcloud run jobs execute pipeline-job --args=refresh,--trigger,manual` |

## Stuck roster claims

A run claims `ledger/claims/<period>_query_<school_id>` just before each
upload and records QuerySubmitted after it. A claim with no record means
the upload may or may not have happened, so runs skip that school rather
than risk emailing every nurse twice, and end failed naming it in
`stuck_schools`. (A failure before the upload began releases the claim
by itself; the next run submits that school.)

`status` lists stuck claims with the exact release command. For each:

1. Ask whether MIIC got that school's roster this period (the nurse got
   the MIIC email; AISR's web app lists the upload).
2. **No:** release the claim with the printed `gcloud storage rm`, then
   `gcloud run jobs execute pipeline-job --args=run,--trigger,manual`.
   Only that school is submitted.
3. **Yes:** leave it. Its results still flow; runs that period keep
   flagging it, which is harmless.

Never release a claim without step 1: releasing one whose roster went out
emails every nurse again.

## Known limits

- Deploys update one district (`GCP_PROJECT`); a second needs the deploy
  to loop over `infra/districts/*.json`.
- All districts' Terraform state lives in the first district's project.
