# Tracking sheet columns

Create a tab named `Clients` with this header row (order doesn't matter, names do):

| Column | Written by | Notes |
|---|---|---|
| Email | workflow 1 | Unique key used by both workflows to find the client |
| First Name | workflow 1 | |
| Last Name | workflow 1 | |
| Meeting Date | workflow 1 | |
| Folder ID | workflow 1 | The client's Drive folder |
| Signed Folder ID | workflow 1 | Where workflow 2 saves the signed PDFs |
| Status | both | `Invited`, then `Completed` |
| Invited At | workflow 1 | |
| Completed At | workflow 2 | |
| Date of Birth, Phone, Address, Occupation, Annual Income, Risk Profile | workflow 2 | Form answers, see `FIELD_MAP` |
