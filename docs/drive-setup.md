# Google Drive setup checklist

Everything here is free: a Google Cloud project with no billing account, and the Drive API.
Use the Google account that owns the project's Drive folders.

Org Desk reads Drive through a service account: a robot Google account that can only see
the folders you share with it, with read-only access. It never writes to Drive.

## 1. Google Cloud project and the Drive API

- [ ] Open console.cloud.google.com, signed in with the project's Google account. If it
      asks you to start a free trial or add billing, skip it. The Drive API doesn't need it.
- [ ] Create a project named `org-desk`.
- [ ] APIs & Services, Library: search for Google Drive API and press Enable.

## 2. The service account and its key

- [ ] IAM & Admin, Service Accounts, Create service account. Name it `org-desk-reader`.
      Skip the optional role and access steps, then press Done.
- [ ] Open `org-desk-reader`, go to Keys, Add key, Create new key, JSON. A file downloads.
- [ ] Make a `secrets` folder inside the repo and move the file there as
      `secrets/drive-service-account.json`. Git ignores `secrets/`, so the key never gets pushed.
- [ ] Copy the service account's email from the same page. It ends in
      `.iam.gserviceaccount.com`.

The key works like a password for that robot account. Don't paste it into chats or
commit it. If it ever leaks, delete the key on the Keys page and make a new one.

## 3. The Drive folders

- [ ] In Google Drive, make a folder `Kestrel Ridge` with three folders inside it:
      `Company`, `Finance` and `Legal`.
- [ ] Upload the pages. After `orgdesk fetch`, drag the files from `data/handbook/company`,
      `data/handbook/finance` and `data/handbook/legal` into the matching Drive folder.
      Google Docs and PDFs work too, so you can add a few of those to show it handles them.
- [ ] Share the `Kestrel Ridge` folder with the service account's email as Viewer, with
      "Notify people" unticked. The three folders inside get the same access.

## 4. Point Org Desk at the folders

- [ ] Open each of the three folders. The folder ID is the last part of the address, after
      `/folders/`. Put it in `config/customer.yaml` as that folder's `drive_folder_id`.
      Keep your own `users:` section as it is.
- [ ] In `.env`, set `DOCUMENTS_SOURCE=drive`.
- [ ] Run `pip install -e ".[dev]"` again for the new Google and PDF libraries.
- [ ] Run `orgdesk sync-drive`, then `orgdesk ingest`. The first ingest after the switch
      replaces the local pages with the Drive copies.
- [ ] To keep it in sync while you work, run `orgdesk sync --every 15` in its own terminal.
      It copies Drive changes and re-ingests every 15 minutes.

## 5. Check it works

- [ ] Ask as your contractor test user about expense reports. It should still say "I don't know."
- [ ] Ask as the finance test user. The source link should now open the file in Drive.
- [ ] Delete one page from the Drive `Company` folder, run `orgdesk sync` once, and check
      that its answers stop showing up.

If Google refuses to create the key with a message about an organization policy, the
account belongs to a company or school that blocks keys. Use a personal Gmail account instead.
