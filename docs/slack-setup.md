# Slack setup checklist

Everything here is free. Each account below is yours to create, and every token stays in
your `.env` file, which git ignores.

## 1. Workspace

- [ ] Create a free workspace at slack.com, named something like "Kestrel Ridge (demo)".
- [ ] Create a channel `#ask-orgdesk` for testing and `#people-ops` for escalations later.

## 2. The app

- [ ] Go to api.slack.com/apps, choose Create New App, then From a manifest, pick the
      workspace and paste `slack/manifest.yaml`.
- [ ] Basic Information, App-Level Tokens: Generate Token with the `connections:write`
      scope. Put the `xapp-` token in `.env` as `SLACK_APP_TOKEN`.
- [ ] Install App: install to the workspace. Put the `xoxb-` token in `.env` as
      `SLACK_BOT_TOKEN`.
- [ ] Run `python -m orgdesk.slack_bot`, then `/invite @Org Desk` in `#ask-orgdesk`.

## 3. Six test users

Each one needs its own email address. If your mail service supports plus addresses (Gmail
does), `you+newhire@gmail.com` and so on all arrive in your own inbox. Use a separate
browser profile or a private window for each user so you can switch between them.

| User | Persona | Groups in `config/customer.yaml` |
|---|---|---|
| Nina New | New hire | employees |
| Marco Manager | Manager | employees, managers |
| Fay Finance | Finance analyst | employees, finance |
| Leo Legal | Legal counsel | employees, legal |
| Cass Contractor | Contractor | contractors |
| Ivan IT | IT admin | employees |

- [ ] Invite the six addresses from the workspace menu, accept each invite and set the name.
- [ ] Copy each member ID (profile, the three dots, Copy member ID) into `users:` in
      `config/customer.yaml` with the groups above, then run `orgdesk ingest`.

## 4. The four groups (managers, finance, legal, contractors)

Slack user groups are only on paid plans, so Org Desk reads private channels instead.

- [ ] Create four **private** channels: `#grp-managers`, `#grp-finance`, `#grp-legal`,
      `#grp-contractors`. Add the right test users to each, and `/invite @Org Desk` in each.
      Public channels don't count, since anyone can join one and give themselves access.
- [ ] If you created the app before Dec 19, update it from the new `slack/manifest.yaml`
      (App Manifest page, paste, Save), then reinstall it from Install App. The new
      `groups:read` and `channels:read` scopes need the reinstall. The tokens stay the same.
- [ ] In `config/customer.yaml`, set `group_source: slack_channels`, then run
      `orgdesk init-db` once (it adds a column) and `orgdesk sync-slack-groups`.
- [ ] Everyone else in the workspace becomes `employees`, except members of
      `#grp-contractors`. People still listed under `users:` keep their listed groups, so
      remove your test users from `users:` once the channels are set up.

## 4b. Escalation channel

- [ ] Create `#people-ops` (public is fine) and `/invite @Org Desk` there.
- [ ] Set `ESCALATION_CHANNEL=people-ops` in `.env`. When Org Desk doesn't know an answer,
      it posts the question there and tells the asker that someone will follow up.

## 5. Check it works

- [ ] As Nina, DM Org Desk "How much notice do I give before taking time off?" You should
      get an answer with Company sources.
- [ ] As Nina, ask "How do I request an NDA with a vendor?" No Legal page may appear
      in the sources.
- [ ] As Leo, ask the same question. Legal pages can now appear.
- [ ] As Cass (contractor), ask "How long is paid parental leave?" No page may appear,
      because contractors only see the six Company pages Legal allows.
- [ ] As anyone, ask "Where is this year's holiday party?" You should get "I don't know." and
      a post in `#people-ops`.
