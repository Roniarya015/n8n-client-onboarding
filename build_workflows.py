"""Generates the two n8n workflow files in workflows/.

The workflows are written as Python so the logic is easy to review and diff; n8n itself only needs the JSON.
    python3 build_workflows.py
"""
import json
import uuid
from pathlib import Path

OUT = Path(__file__).parent / "workflows"

# Placeholders you replace after importing (see README, "Setup").
CLIENTS_FOLDER_ID = "YOUR_CLIENTS_FOLDER_ID"        # Google Drive folder that holds one folder per client
TERMS_FILE_ID = "YOUR_TERMS_PDF_FILE_ID"             # Terms of business PDF to copy into each client folder
SHEET_ID = "YOUR_GOOGLE_SHEET_ID"                    # Tracking sheet, one row per client (see examples/sheet_columns.md)
SHEET_TAB = "Clients"
DOCUSEAL_TEMPLATE_ID = 0                             # DocuSeal template: onboarding form + signature
FIRM = "Example Advisory Ltd"
TEAM_EMAIL = "team@example.com"

MY_DRIVE = {"__rl": True, "value": "My Drive", "mode": "list", "cachedResultName": "My Drive"}
SHEET = {"documentId": {"__rl": True, "value": SHEET_ID, "mode": "id"},
         "sheetName": {"__rl": True, "value": SHEET_TAB, "mode": "name"}}


def rid(v):
    return {"__rl": True, "value": v, "mode": "id"}


class Workflow:
    def __init__(self, name):
        self.name, self.nodes, self.connections, self.x = name, [], {}, 0

    def add(self, name, type_, version, params, y=0, after=None, output=0, **extra):
        self.x += 240
        self.nodes.append({"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, self.name + name)),
                           "name": name, "type": f"n8n-nodes-base.{type_}", "typeVersion": version,
                           "position": [self.x, y], **extra})
        if after:
            self.link(after, name, output)
        return name

    def link(self, src, dst, output=0):
        outs = self.connections.setdefault(src, {"main": []})["main"]
        while len(outs) <= output:
            outs.append([])
        outs[output].append({"node": dst, "type": "main", "index": 0})

    def note(self, text, x, y, w=420, h=180):
        self.nodes.append({"parameters": {"content": text, "width": w, "height": h},
                           "id": str(uuid.uuid5(uuid.NAMESPACE_URL, self.name + text[:30])),
                           "name": f"Note {len(self.nodes)}", "type": "n8n-nodes-base.stickyNote",
                           "typeVersion": 1, "position": [x, y]})

    def save(self, filename):
        OUT.mkdir(exist_ok=True)
        wf = {"name": self.name, "nodes": self.nodes, "connections": self.connections,
              "settings": {"executionOrder": "v1"}, "pinData": {}}
        (OUT / filename).write_text(json.dumps(wf, indent=2, ensure_ascii=False))
        # sanity checks: every connection points at an existing node, names are unique
        names = [n["name"] for n in self.nodes]
        assert len(names) == len(set(names)), "duplicate node names"
        for src, c in self.connections.items():
            assert src in names, src
            for out in c["main"]:
                for t in out:
                    assert t["node"] in names, t["node"]
        print(f"wrote workflows/{filename} ({len(self.nodes)} nodes)")


def if_node(left, op_type, operation, right=None):
    cond = {"id": "c1", "leftValue": left, "operator": {"type": op_type, "operation": operation}}
    if right is not None:
        cond["rightValue"] = right
    if operation in ("exists", "notExists", "empty", "notEmpty"):
        cond["operator"]["singleValue"] = True
    return {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                           "conditions": [cond], "combinator": "and"}, "options": {}}


# ─────────────────────────────────────────────────────────────────────────────
# Workflow 1: new client -> folders, terms, signing link, welcome email, tracking row
# ─────────────────────────────────────────────────────────────────────────────
def onboarding():
    w = Workflow("Client onboarding: folders, documents and welcome email")
    w.add("New client (webhook)", "webhook", 2, {"httpMethod": "POST", "path": "client-onboarding",
                                                  "responseMode": "lastNode", "options": {}})
    w.add("Validate and format", "code", 2, {"jsCode": """// Check the incoming data before anything is created, and build the folder name.
const b = $input.first().json.body || {};
const first = String(b.first_name || '').trim();
const last  = String(b.last_name  || '').trim();
const email = String(b.email      || '').trim().toLowerCase();
const missing = ['first_name', 'last_name', 'email'].filter(k => !String(b[k] || '').trim());
if (missing.length) throw new Error(`Missing fields: ${missing.join(', ')}`);
if (!/^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$/.test(email)) throw new Error(`Invalid email: ${email}`);

return [{ json: {
  first_name: first,
  last_name: last,
  email,
  meeting_date: b.meeting_date || '',
  folder_name: `${last}, ${first}`,          // sorts by surname in Drive
}}];"""}, after="New client (webhook)")
    w.add("Look up client", "googleSheets", 4.5, {**SHEET, "filtersUI": {"values": [
        {"lookupColumn": "Email", "lookupValue": "={{ $json.email }}"}]}, "options": {}},
        after="Validate and format", alwaysOutputData=True)
    w.add("Already invited?", "if", 2, if_node("={{ $json.Status }}", "string", "notEmpty"), after="Look up client")
    w.add("Skip duplicate", "set", 3.4, {"mode": "raw", "jsonOutput":
        '={{ { "skipped": true, "reason": "client already in the sheet", "email": $(\'Validate and format\').first().json.email } }}',
        "options": {}}, y=-200, after="Already invited?", output=0)
    w.x -= 240
    w.add("Create client folder", "googleDrive", 3, {"resource": "folder",
        "name": "={{ $('Validate and format').first().json.folder_name }}",
        "driveId": MY_DRIVE, "folderId": rid(CLIENTS_FOLDER_ID), "options": {}},
        y=100, after="Already invited?", output=1)
    w.add("List subfolders", "code", 2, {"jsCode": """// One item per subfolder; the next node runs once per item.
const parentId = $input.first().json.id;
return ['Compliance', 'ID', 'Signed Documents', 'General']
  .map(name => ({ json: { name, parentId } }));"""}, y=100, after="Create client folder")
    w.add("Create subfolders", "googleDrive", 3, {"resource": "folder", "name": "={{ $json.name }}",
        "driveId": MY_DRIVE, "folderId": rid("={{ $json.parentId }}"), "options": {}},
        y=100, after="List subfolders")
    w.add("Copy terms of business", "googleDrive", 3, {"operation": "copy", "fileId": rid(TERMS_FILE_ID),
        "name": f"Terms of Business - {FIRM}.pdf", "sameFolder": False, "driveId": MY_DRIVE,
        "folderId": rid("={{ $('Create subfolders').all().find(i => i.json.name === 'Compliance').json.id }}"),
        "options": {}}, y=100, after="Create subfolders", executeOnce=True)
    c = "$('Validate and format').first().json"
    w.add("Create signing request", "httpRequest", 4.2, {
        "method": "POST", "url": "https://api.docuseal.com/submissions",
        "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
        "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify({\n"
        f"  template_id: {DOCUSEAL_TEMPLATE_ID},\n"
        "  send_email: false,\n"
        "  submitters: [{\n"
        "    role: 'First Party',\n"
        f"    email: {c}.email,\n"
        f"    external_id: {c}.email,\n"
        "    fields: [\n"
        f"      {{ name: 'Client Name', default_value: {c}.first_name + ' ' + {c}.last_name }},\n"
        f"      {{ name: 'Email', default_value: {c}.email }},\n"
        f"      {{ name: 'Meeting Date', default_value: {c}.meeting_date }}\n"
        "    ]\n"
        "  }]\n"
        "}) }}", "options": {}}, y=100, after="Copy terms of business", executeOnce=True)
    w.add("Send welcome email", "gmail", 2.1, {"sendTo": f"={{{{ {c}.email }}}}",
        "subject": f"Welcome to {FIRM}: please complete your onboarding form",
        "emailType": "html", "message": f"""=Dear {{{{ {c}.first_name }}}},<br><br>
Thank you for choosing {FIRM}. To get started, please complete and sign your onboarding form:<br><br>
<a href="{{{{ $json.embed_src }}}}">Open your onboarding form</a><br><br>
It takes about 15 minutes. Our terms of business are attached to the form for you to read before signing.<br><br>
Kind regards,<br>{FIRM}""", "options": {"appendAttribution": False}},
        y=100, after="Create signing request", executeOnce=True)
    w.add("Add to tracking sheet", "googleSheets", 4.5, {"operation": "appendOrUpdate", **SHEET,
        "columns": {"mappingMode": "defineBelow", "value": {
            "Email": f"={{{{ {c}.email }}}}",
            "First Name": f"={{{{ {c}.first_name }}}}",
            "Last Name": f"={{{{ {c}.last_name }}}}",
            "Meeting Date": f"={{{{ {c}.meeting_date }}}}",
            "Folder ID": "={{ $('Create client folder').first().json.id }}",
            "Signed Folder ID": "={{ $('Create subfolders').all().find(i => i.json.name === 'Signed Documents').json.id }}",
            "Status": "Invited",
            "Invited At": "={{ $now.toISO() }}"},
            "matchingColumns": ["Email"], "schema": []}, "options": {}},
        y=100, after="Send welcome email", executeOnce=True)
    w.note("## Client onboarding\nPOST `first_name`, `last_name`, `email`, `meeting_date` to the webhook.\n\n"
           "Creates the client's Drive folders, copies the terms of business, creates a DocuSeal signing "
           "link, emails it and records the client in the tracking sheet. A client already in the sheet is "
           "skipped, so a resent form can't create duplicate folders.", 240, -460, 520, 200)
    w.save("1-client-onboarding.json")


# ─────────────────────────────────────────────────────────────────────────────
# Workflow 2: DocuSeal form.completed -> sheet update, signed PDFs filed, confirmation
# ─────────────────────────────────────────────────────────────────────────────
def signed_form():
    w = Workflow("Signed form: sync answers and file documents")
    w.add("Form completed (DocuSeal webhook)", "webhook", 2, {"httpMethod": "POST", "path": "docuseal-form-completed",
                                                                "options": {}})
    w.add("Is form.completed?", "if", 2, if_node("={{ $json.body.event_type }}", "string", "equals", "form.completed"),
          after="Form completed (DocuSeal webhook)")
    w.add("Map form fields", "code", 2, {"jsCode": """// DocuSeal sends answers as [{ field, value }]. Map them onto the sheet's column names,
// so the form and the sheet can be renamed independently.
const FIELD_MAP = {
  'Date of Birth': 'Date of Birth',
  'Phone':         'Phone',
  'Address':       'Address',
  'Occupation':    'Occupation',
  'Annual Income': 'Annual Income',
  'Risk Profile':  'Risk Profile',
};
const d = $input.first().json.body.data;
const values = Object.fromEntries((d.values || []).map(v => [v.field, v.value]));
const row = {};
for (const [formField, column] of Object.entries(FIELD_MAP)) row[column] = values[formField] ?? '';

return [{ json: {
  email: String(d.email || '').toLowerCase(),
  row,
  documents: (d.documents || []).map(doc => ({ name: doc.name, url: doc.url })),
  audit_log_url: d.audit_log_url || null,
}}];"""}, after="Is form.completed?")
    w.add("Look up client", "googleSheets", 4.5, {**SHEET, "filtersUI": {"values": [
        {"lookupColumn": "Email", "lookupValue": "={{ $json.email }}"}]}, "options": {}},
        after="Map form fields", alwaysOutputData=True)
    w.add("Already completed?", "if", 2, if_node("={{ $json.Status }}", "string", "equals", "Completed"),
          after="Look up client")
    w.add("Skip repeat webhook", "set", 3.4, {"mode": "raw", "jsonOutput":
        '={{ { "skipped": true, "reason": "already processed (DocuSeal retries webhooks)" } }}', "options": {}},
        y=-200, after="Already completed?", output=0)
    w.x -= 240
    # a flat object (sheet column -> value), so the sheet node can map it automatically
    w.add("Prepare row", "set", 3.4, {"mode": "raw", "jsonOutput":
        "={{ { Email: $('Map form fields').first().json.email, ...$('Map form fields').first().json.row, "
        "Status: 'Completed', 'Completed At': $now.toISO() } }}", "options": {}},
        y=100, after="Already completed?", output=1)
    w.add("Update tracking sheet", "googleSheets", 4.5, {"operation": "appendOrUpdate", **SHEET,
        "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": ["Email"], "schema": []},
        "options": {}}, y=100, after="Prepare row")
    w.add("List documents", "code", 2, {"jsCode": """// One item per signed PDF (plus the audit log), each with the folder to save into.
const m = $('Map form fields').first().json;
const folderId = $('Look up client').first().json['Signed Folder ID'];
if (!folderId) throw new Error(`No Signed Folder ID in the sheet for ${m.email}`);
const files = m.documents.map(d => ({ url: d.url, fileName: `${d.name}.pdf` }));
if (m.audit_log_url) files.push({ url: m.audit_log_url, fileName: 'Signature audit log.pdf' });
return files.map(f => ({ json: { ...f, folderId } }));"""}, y=100, after="Update tracking sheet")
    w.add("Download signed PDF", "httpRequest", 4.2, {"url": "={{ $json.url }}",
        "options": {"response": {"response": {"responseFormat": "file"}}}}, y=100, after="List documents")
    w.add("Save to client folder", "googleDrive", 3, {"name": "={{ $('List documents').item.json.fileName }}",
        "driveId": MY_DRIVE, "folderId": rid("={{ $('List documents').item.json.folderId }}"), "options": {}},
        y=100, after="Download signed PDF")
    w.add("Notify team", "gmail", 2.1, {"sendTo": TEAM_EMAIL,
        "subject": "=Onboarding form signed: {{ $('Look up client').first().json['First Name'] }} "
                   "{{ $('Look up client').first().json['Last Name'] }}",
        "emailType": "html", "message": "=The onboarding form has been signed.<br><br>"
        "Answers are in the tracking sheet, and {{ $('List documents').all().length }} document(s) were saved "
        "to the client's Signed Documents folder.", "options": {"appendAttribution": False}},
        y=100, after="Save to client folder", executeOnce=True)
    w.note("## Signed form\nRegister this webhook in DocuSeal (Settings → Webhooks, event `form.completed`).\n\n"
           "Maps the answers onto the tracking sheet, saves the signed PDFs and the audit log into the "
           "client's Signed Documents folder, and tells the team. A client already marked Completed is "
           "skipped, because DocuSeal can deliver the same webhook more than once.", 240, -460, 520, 200)
    w.save("2-signed-form-sync.json")


if __name__ == "__main__":
    onboarding()
    signed_form()
