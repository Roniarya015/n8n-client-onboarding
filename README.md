# Client onboarding automation (n8n)

Two n8n workflows that take a new client from "just filled in a form" to "signed paperwork, filed and recorded", with nobody copying files or retyping answers by hand.

This is a generic version of an automation I built at work (together with a colleague) for a financial-advisory client. There, it replaced a manual process that took several days: creating folders by hand, emailing forms, chasing signatures and typing answers into a spreadsheet. The client's names, templates, IDs and wording are not in this repository; everything here is a placeholder you replace with your own.

## How it works

```mermaid
flowchart LR
    A[Intake form or CRM] -->|webhook| B(1. Client onboarding)
    B --> C[Drive: client folder + subfolders]
    B --> D[Terms of business copied in]
    B --> E[DocuSeal signing link]
    E --> F[Welcome email to client]
    B --> G[(Tracking sheet: Invited)]
    F -.->|client fills in and signs| H[DocuSeal]
    H -->|form.completed webhook| I(2. Signed form sync)
    I --> J[(Tracking sheet: answers + Completed)]
    I --> K[Drive: signed PDFs + audit log]
    I --> L[Email to the team]
```

**Workflow 1: client onboarding** (`workflows/1-client-onboarding.json`)
1. A webhook receives `first_name`, `last_name`, `email` and `meeting_date`.
2. The input is validated (required fields, email format) **before** anything is created.
3. If the client is already in the tracking sheet, the run stops. This way, a form submitted twice can't create two sets of folders.
4. It creates a Drive folder `Surname, First name` with the subfolders *Compliance*, *ID*, *Signed Documents* and *General*, and copies the terms of business into *Compliance*.
5. It creates a DocuSeal signing request, pre-filled with the client's details.
6. It emails the client the signing link.
7. It records the client in the tracking sheet, including the folder IDs that workflow 2 needs later.

**Workflow 2: signed form sync** (`workflows/2-signed-form-sync.json`)
1. DocuSeal calls the webhook when a client finishes signing (`form.completed`).
2. The form's answers are mapped onto the sheet's column names.
3. If the client is already marked *Completed*, the run stops. DocuSeal can deliver the same webhook more than once.
4. It writes the answers to the tracking sheet and sets the status to *Completed*.
5. It downloads each signed PDF and the signature audit log, and saves them in the client's *Signed Documents* folder.
6. It emails the team.

## Design decisions

- **Idempotency.** Both workflows check the tracking sheet before acting. Webhooks get retried and forms get submitted twice; without the check, you get duplicate folders and double emails.
- **Validate first, then act.** Bad input stops the run before the first folder exists, so there's nothing half-created to clean up.
- **Store IDs, don't search by name.** Workflow 1 saves the folder IDs in the sheet. Workflow 2 uses them directly instead of searching Drive for "Surname, First name", which breaks for two clients with the same name or a renamed folder.
- **One field map.** Form fields are mapped to sheet columns in one place (`FIELD_MAP` in *Map form fields*), so the form and the sheet can each be renamed without breaking the other.
- **Run once where it matters.** Folder creation produces one item per subfolder. The steps after it are set to *execute once*, so the client gets one email, not four.

## Setup

You need an n8n instance, a Google account (Drive, Sheets, Gmail) and a [DocuSeal](https://www.docuseal.com/) account.

1. **Create the tracking sheet** with the columns listed in [`examples/sheet_columns.md`](examples/sheet_columns.md).
2. **Create a DocuSeal template** with fields named `Client Name`, `Email` and `Meeting Date`, plus the questions you want to ask. Then adjust `FIELD_MAP` in workflow 2 to match.
3. **Import** both JSON files into n8n (*Workflows → Import from file*).
4. **Replace the placeholders** in the nodes:

   | Placeholder | Where |
   |---|---|
   | `YOUR_CLIENTS_FOLDER_ID` | *Create client folder*: the Drive folder that holds all client folders |
   | `YOUR_TERMS_PDF_FILE_ID` | *Copy terms of business* |
   | `YOUR_GOOGLE_SHEET_ID` | every Google Sheets node |
   | `template_id: 0` | *Create signing request*: your DocuSeal template ID |
   | `team@example.com`, `Example Advisory Ltd` | the email nodes |

5. **Add credentials:** Google (Drive, Sheets, Gmail), and a *Header Auth* credential for DocuSeal with the name `X-Auth-Token` and your API key as the value.
6. **Register the webhook in DocuSeal:** Settings → Webhooks → the production URL of workflow 2, with the event `form.completed`.
7. **Activate** both workflows.

## Test it

Start workflow 1 with a sample client (see [`examples/new_client.json`](examples/new_client.json)):

```bash
curl -X POST https://YOUR-N8N-HOST/webhook/client-onboarding \
  -H "Content-Type: application/json" \
  -d @examples/new_client.json
```

Send the same request again: the second run should stop at *Already invited?* without creating anything.

## Editing the workflows

The JSON is generated by [`build_workflows.py`](build_workflows.py). Editing the Python and running `python3 build_workflows.py` keeps changes readable in Git. You can also edit in n8n and export.

## Copyright

© 2026 Rohan Arya Arasikere Rajesh. All rights reserved. Shared so you can read it and see how it works. Please don't reuse or redistribute it without permission.
