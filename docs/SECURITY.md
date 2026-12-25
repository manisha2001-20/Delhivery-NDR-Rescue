# Security and privacy

How access, customer data and incidents are handled. Limits are at the end; read them before using this with real customers.

## 1. Who may do what
Rights are checked by the server on every request (`backend/app/api/access.py`). The console only hides what would be refused.

| Role | Rights |
|---|---|
| Visitor (no account) | Depends on `PUBLIC_DASHBOARD`, see section 2 |
| viewer | Reads everything, customers masked. No action |
| agent | Customer details; takes over, replies, books a re-attempt, corrects an address, converts to prepaid, customer chat |
| supervisor | Also: return to origin, sync, sandbox NDRs, brand settings, evaluation runs, audit log, system logs. Takes a conversation from an agent or hands it back |
| admin | Also: accounts, erasure and retention of customer data |
| shared desk token (`OPS_TOKEN`) | A supervisor's rights, and it may open the first administrator's account. Cannot name a person |

- **Passwords:** at least 12 characters, common ones refused, stored as salted scrypt hashes. A temporary password is shown once, works for 72 hours, and opens only the page that replaces it. Hand it over in person or by phone, not together with the username.
- **Lockout:** 10 wrong attempts close an account for 15 minutes, and an address for 5 minutes. The answer never says whether the name exists.
- **Sessions:** a random 256-bit token; the database holds only its hash. It ends after 60 minutes without use and after 12 hours in any case (`SESSION_IDLE_MINUTES`, `SESSION_MAX_HOURS`), at sign-out, on a password reset, and when the account is closed. The console renews it half-way; using a renewed token again after a minute ends the session for both holders.
- **Where the token is kept:** in the browser's `localStorage`, sent in the `Authorization` header. No cookie is set, so another site cannot act for a signed-in person (CSRF). A cookie hidden from scripts would need the console and the API under one domain.
- **One person per conversation:** who takes a conversation over owns it until they hand it back. A colleague's reply, action, call or hand-back is refused (409); a supervisor may take it over or hand it back; a closed account keeps nothing. A takeover waits until the answer under way is finished, so that neither overwrites the other. Taken over with the shared token, a conversation belongs to nobody in particular.
- **Audit log:** sign-ins, account and role changes, every action with its result, refusals (a refused page once in 10 minutes), who opened which customer's details, a customer's STOP or "no calls", and what the AI and the recovery job wrote to the TMS and how it ended (`done`, `pending`, `refused`, `blocked`, `withdrawn`). The entry for a person is written before the action; if it cannot be written, the action does not happen. It holds no messages, passwords, tokens or customer details.
- **Nobody rewrites it:** there is no endpoint for it, and since migration 0004 the database refuses to change, delete or empty entries, for every user of the database. The owner of the database can remove that protection on purpose; a copy outside the database would be the next step.
- **Two kinds of access.** Accounts of this app (above) never open the hosting. The platform owner (the Render, Vercel and GitHub accounts) sees the server's own log, the settings and the database, and needs no account here. The server's log is masked but not shown in the app; "System Logs" in the console are only the calls to the TMS, for a supervisor. Protect the hosting accounts with two-factor sign-in and give nobody a shared one.

**Moving from the shared token to accounts** (do this before `PUBLIC_DASHBOARD=off`: the closed console has no field for the shared token)
1. Settings: unlock with `OPS_TOKEN`. Team & Audit: add your own account as admin. Sign in with it and choose a password. (Or from any computer with this repository and the `DATABASE_URL`: `python scripts/staff.py create-admin <username>`.)
2. Add one account per person, with the smallest role that does.
3. When everybody has signed in once, and at least two administrators have chosen their own password, set `LEGACY_DESK_TOKEN=false`. The old token then opens nothing. If no administrator is ready, the server says so in its log at start; `LEGACY_DESK_TOKEN=true` brings the token back.
4. If the last administrator is locked out: `python scripts/staff.py reset-password <username>`, the same way.

## 2. What a visitor sees
| `PUBLIC_DASHBOARD` | Without an account |
|---|---|
| `demo` (default in production) | The jury view, labelled as such: metrics, shipments, simulated, evaluation and demo conversations, brands. Customers masked. No customer conversations, logs, sync status, integration details or actions |
| `masked` (default elsewhere) | Every page but the system logs, the audit log and the accounts; customers masked. For development |
| `off` | The sign-in only. `/docs` is off too |

In production, with any TMS other than the test sandbox, nothing is public whatever this setting says. The evaluation API stays open: it needs the caller's own TMS key, then the conversation's secret.

## 3. Customer data: what is kept, and for how long
| Data | Kept | Afterwards |
|---|---|---|
| Name, phone, address, pay link, messages and what was read from them, courier remarks | `RETENTION_DAYS` after the last activity of a closed case. Proposal: 180 | Erased. The desk's record stays: reason, states, dates, outcome, write-backs, city |
| Open cases, unconfirmed TMS writes, cases with the desk | Until closed, however old: a case the TMS never closes is never erased automatically. Look at `kept` in the count | Then as above |
| STOP | For good, as a hash of the phone number; asked before every message, reminder, call and repeated write, also in the customer's other open conversations | Needed to keep respecting it |
| Audit log | Not deleted by the app. Proposal: at least 1 year, then archived by the owner of the database | Holds AWBs and staff names, no customer details. Confirm the period with your legal advisers |
| TMS call log, ended sessions | `LOG_RETENTION_DAYS` (90), 30 days | Deleted with the same job |
| Simulations, demo records (separate tenant) | Not touched; removed by hand with `scripts/import_demo.py --remove` | No real customers. Delete them before real customers are taken on |
| Gold and other evaluation sets | Files, never customers' records. The private ones stay out of Git | Kept unchanged, so that scores stay comparable |
| Backups | Proposal: 30 days, never longer than `RETENTION_DAYS` | A backup brings erased people back: repeat the erasures after a restore |

- **Off by default.** `RETENTION_DAYS=0` erases nothing. Choose the period with whoever is responsible for privacy, check the numbers with `POST /api/privacy/retention` (it only counts unless `"apply": true`), then set it. The job runs once a day.
- **A customer asks for erasure:** `POST /api/privacy/erase {"awb": "..."}` as admin says whether it is possible; with `"apply": true` it is done. The answer lists the customer's other parcels, which need the same. An open case is refused until it is closed.
- **Erased stays erased:** a later sync, refresh or repeated webhook does not bring the data back. A *new* failed delivery of the same parcel does, because the customer has to be contacted.
- **Not covered:** the TMS's own copy, WhatsApp's copy, and database backups. After restoring a backup, run the erasures again: the audit log lists their AWBs.
- **Masking** covers phone, card, Aadhaar and account numbers in any script and most spellings (also spoken digits in English, Hindi, Hinglish and Tamil), UPI ids, e-mail, PAN, OTP and CVV, pay links, pincodes, the customer's own name and address. It works by pattern: somebody else's name typed into a chat stays visible. The same filter covers log lines and exception texts.

## 4. Database
- **Three database users.** The owner changes the schema and nothing else; `scripts/db_roles.sql` creates the other two.

  | User | Used by | May | May not |
  |---|---|---|---|
  | owner | `scripts/migrate.py`, `import_demo.py --remove`, restores | Everything in this database | |
  | `ndr_app` | The API and its background jobs | Read, add and change records; delete only customers (erasure), old call logs, old sessions and a refused TMS key | Change the schema, create users, change or delete audit entries, delete shipments, messages or STOP requests |
  | `ndr_backup` | `scripts/backup_db.py` | Read everything | Change anything |

  Needs migration 0003 (0004 changes nothing here). Order: `scripts/migrate.py` as the owner, `scripts/db_roles.sql` as the owner, then `DATABASE_URL` with `ndr_app` and `RUN_MIGRATIONS=false`, then `PROD_DATABASE_URL` with `ndr_backup`. From then on every release with a migration needs the first two steps before the new version starts; it refuses to start otherwise. Way back: the owner's address again.
- **Encryption in transit.** A database host on the public internet must offer TLS or the app does not connect. For a private host the driver encrypts if the server offers it. `DATABASE_SSLMODE=verify-full` also checks the certificate. `/api/health`, signed in, shows `tls: true/false` for the connection in use.
- **Encryption at rest** is the host's job. TMS API keys are also encrypted by the app (`SECRET_KEY`); names and phone numbers are not.
- **Backup:** `python scripts/backup_db.py --pg-bin <PostgreSQL's bin folder>`. It reads the address from `PROD_DATABASE_URL` in `.env` (never as `DATABASE_URL`, or the local app would open production), connects read-only, encrypted and with the server's certificate checked, saves an AES-256 encrypted file with its checksum to `~/ndr-backups`, restores the file into a throwaway server on this computer, compares every table, and rehearses the migration on that copy. `--check` only reports version, encryption and rights. The key is `~/.ndr-backup.key`: keep a copy in a password manager, without it the backups are lost. `--verify <file>` proves an old backup again; `--restore <file>` is for a real recovery. Its `pg_dump` must be at least as new as the server and support TLS. Daily with real customers; a second copy somewhere else; keep files no longer than `RETENTION_DAYS`.
- **Restore:** into a new, empty database, never over the old one: its address as `RESTORE_DATABASE_URL`, then `python scripts/backup_db.py --pg-bin <folder> --restore <file.dump.enc>`. It compares the result with the backup. Then `scripts/db_roles.sql` if used, repeat erasures, change `DATABASE_URL`. Practise it every quarter. A plain `pg_restore` of a dump from Render stops on any other server at `pg_attver`, an internal setting of Render's PostgreSQL; the script leaves out exactly that.

- **Going back to the version before accounts.** Migration 0003 only adds, but the older version refuses to start on a database it does not know, also when a sleeping server wakes up. The full way back removes both migrations after exporting accounts and audit log: "Going back" in [DEPLOYMENT.md](DEPLOYMENT.md). A quicker way only changes the version marker and leaves the new tables in place: with the owner's `DATABASE_URL`, in `backend/`, `python -m alembic stamp 0002`, then start the older version. Before returning to this version: `python -m alembic stamp 0003`; the start then runs 0004 again, which is harmless. `alembic downgrade 0002` deletes the accounts, the audit log and the marks of erased customers, hence the export. Do not go back once a customer has been erased: the older version does not know the mark and fetches the data again. An upgrade that fails half-way leaves the database as it was.

**On Render** (from [its documentation](https://render.com/docs/postgresql-creating-connecting), read on 24 December 2026)
- Encrypted at rest with AES-256. Connections from outside must be encrypted. Inside its network encryption is optional and the certificate self-signed: set `DATABASE_SSLMODE=require`; `verify-full` cannot work there.
- From outside, any address may try to connect until the allow list (default `0.0.0.0/0`) is narrowed. The API uses the internal address and is not affected.
- The free plan has [no backups and no recovery](https://render.com/docs/free), expires after 30 days and is deleted 14 days later.
- **Allow list.** Nothing but backups and maintenance comes from outside, so it can stay empty and get one address (`x.x.x.x/32`) for the time of a backup. Vercel never talks to the database.
- **A new credential** made in the dashboard acts as the owner whatever its name is, and becomes the default at once. `DATABASE_URL` follows it at the next Blueprint sync, not before. Order: save the old `DATABASE_URL`, create, sync, deploy, check that no session uses the old login, twice; delete the old one last. A rollback to an earlier deploy brings back that deploy's `DATABASE_URL`, so it needs the old login.
- **`ndr_app` on Render:** users made with SQL are not shown in the dashboard and do not become the default. While `render.yaml` takes `DATABASE_URL` from the database, the next sync would put the owner back: change that entry to `sync: false` first.
- `scripts/db_roles.sql` needs the right to create users. `backup_db.py --check` shows whether the owner has it.

## 5. Settings for real customers
| Setting | Value |
|---|---|
| `APP_ENV` | `production` |
| `SECRET_KEY` | Long and random. Changing it makes stored TMS keys unreadable |
| `LEGACY_DESK_TOKEN` | `false` |
| `PUBLIC_DASHBOARD` | `off` |
| `RETENTION_DAYS`, `LOG_RETENTION_DAYS` | The agreed period (proposal: 180), 90. In the sandbox demo `0`: it has no real customers |
| `DATABASE_URL`, `RUN_MIGRATIONS` | User `ndr_app`; `false` |
| `DATABASE_SSLMODE` | `require` on Render's internal address; `verify-full` where the host has a public certificate |
| `TMS_BASE_URL` | `https` only: anything else is refused at start |
| `TMS_WEBHOOK_TOKEN` | Random; as the header `X-Webhook-Token` if the TMS can send one |
| `CORS_ORIGINS` | The console's address and no other |

Also needed: a database plan with backups, and more than one instance only after the counters move to a shared store (section 7).

## 6. When something goes wrong
1. **Contain.** One person: Team & Audit, close the account (its sessions end at once). The shared token: `LEGACY_DESK_TOKEN=false`, or a new `OPS_TOKEN`. Everything: `PUBLIC_DASHBOARD=off`. Unwanted messages: `AUTO_CONTACT_NEW_NDRS=false`, `VOICE_PROVIDER=none`, remove the WhatsApp token.
2. **Keep the evidence.** Take a `pg_dump` and save the host's logs before changing records. Every answer carries `X-Request-ID`; the same id is in the audit log and the server log.
3. **Find out.** Audit log by username: sign-ins, `denied`, `replayed token`, `view customer details`. That list says whose data was opened.
4. **Rotate** what may be known: TMS key (see below), `TMS_WEBHOOK_TOKEN`, WhatsApp and Twilio keys, the database password, passwords of affected accounts. `SECRET_KEY` last: afterwards enter the TMS keys again.
   A new TMS key: run `scripts/rotate_tms_key.py` with the new `TMS_API_KEY`, then restart the server with it. It keeps STOP requests and erasures, which belong to the key. With a real TMS the server refuses to start if this was forgotten.
5. **Tell people.** Personal data of customers may have to be reported to the Data Protection Board of India, to CERT-In and to the customers. The deadlines are short: call legal the same day.
6. **Recover** with a restore into a new database (section 4), compare with the TMS, which is the source of truth for shipments, then open again.
7. **Afterwards:** a regression test for the cause, and a note on what happened.

## 7. Known limits
- Lockouts by address, rate limits and the retention clock are kept per process: right for one instance, not for several. The lock of an account is in the database.
- Anybody can close an account for 15 minutes by guessing at it. An administrator can open it again at once.
- No second factor and no company sign-on (SSO).
- An agent sees all customers, not only those of one brand.
- Names, phones, addresses and messages are not encrypted by the app inside the database.
- The hash of an opted-out phone number can be computed back by somebody who has the database: it protects against a glance, not against an attacker.
- Meta and Twilio sign their webhooks without a time. A copy is recognised by its message or call id and changes nothing.
- No penetration test by a third party has been done.
