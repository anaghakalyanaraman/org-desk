# Finish checklist

Everything left, in order. The code is done; these steps need your accounts or your Mac.
Plan on an afternoon, plus about an hour for AWS.

## 1. Update your laptop copy (10 minutes)

- [ ] Unzip the new `org-desk.zip` next to your current folder and copy everything over,
      except your own `.env` and `config/customer.yaml`.
- [ ] Open the new `config/customer.yaml` from the zip. It has new sections
      (`drive_folder_id`, `limit_groups`, `group_source`, `slack_group_channels`). Copy your
      `users:` list and your three Drive folder IDs into it, then use it as your config.
- [ ] Add `ESCALATION_CHANNEL=people-ops` to `.env`.
- [ ] Run:

```bash
pip install -e ".[dev]"
orgdesk init-db          # adds one column for Slack groups; safe to run again
pytest -q                # 43 tests
```

## 2. Google Drive (finish what you started)

- [ ] Finish `docs/drive-setup.md`, set `DOCUMENTS_SOURCE=drive` in `.env`, then
      `orgdesk sync-drive` and `orgdesk ingest`.

## 3. Slack groups and escalation (20 minutes)

- [ ] Follow sections 4 and 4b of `docs/slack-setup.md`: update and reinstall the app from
      the new manifest, create the four private `#grp-` channels and `#people-ops`, invite
      Org Desk to each, set `group_source: slack_channels`, run `orgdesk sync-slack-groups`.
- [ ] Restart the bot (`python -m orgdesk.slack_bot`) and run the checks in section 5.

## 4. Eval set and first fixes (1 to 2 hours)

With Ollama running:

```bash
orgdesk eval             # 65 questions; writes evals/results/eval-latest.md
```

- [ ] Paste `evals/results/eval-latest.md` to me. I'll fix the three most common kinds of
      miss (case a29, the expense deadline, is the first). Then run `orgdesk eval` again.
- [ ] Optional: `orgdesk eval --judge` adds a model grader next to the keyword check.

## 5. Simulated pilot (30 to 60 minutes of waiting)

```bash
orgdesk pilot --n 200    # writes evals/results/pilot-latest.md
```

## 6. GitHub (10 minutes)

- [ ] Push to a public repo (the commands are in the first report on this task). Make sure
      `.env`, `secrets/` and `data/` aren't in `git status` before you commit.
- [ ] Open the Actions tab. Both jobs should pass. If one fails, paste me the log.

## 7. AWS (about an hour)

- [ ] Follow `docs/aws-deploy.md`. Stop the laptop bot before starting the server one.

## 8. Demo video (3 minutes) and write-up

While the AWS server runs, record:

1. One sentence: fictional customer, public GitLab handbook pages, all numbers from evals.
2. Nina asks about time off and gets an answer with a source link.
3. Cass (contractor) asks about parental leave and gets nothing from the blocked page.
4. Someone asks about the holiday party: "I don't know" and the post in `#people-ops`.
5. The eval table and the pilot table.
6. The architecture: the permission check in SQL before the model sees anything.

- [ ] Stop the EC2 instance.
- [ ] Fill in `docs/case-study.md` and the numbers in the README, and add the resume bullets
      from the plan doc with your real numbers.
