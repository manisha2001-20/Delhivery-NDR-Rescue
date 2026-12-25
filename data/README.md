# Data

| Folder | In git? | Contents |
|---|---|---|
| `source/` | briefs only | The original challenge pack. `ndr_events.jsonl` contains customer names, phone numbers and addresses, so the `*.jsonl` files are **gitignored** and never published. |
| `sample/` | yes | Public, PII-free substitutes, built by `scripts/make_sample_data.py`. |
| `demo/` | yes | 24 synthetic conversations we wrote for what the gold set lacks, see [Demo records](#demo-records). |
| `heldout/` | only `phrasings.jsonl` and the author brief | Labelled evaluation messages in 4 languages. `phrasings.jsonl` (48) is a regression set. The other sets are kept private until their publication is confirmed: v2 to v5 (own wording), and v6 to v18 and three hostile consent sets by separate AI authors who got only `AUTHOR_BRIEF.md`. Tests and scripts work without them. Names and scores: [docs/TESTING.md](../docs/TESTING.md#scorecard-of-all-sets) |

`data/sample/` contains:
- `ndr_events.jsonl`: **2,000 synthetic NDR events** with the same schema and aggregate mix (brand, reason, language, city, COD amount, item) as the pack, sampled with a fixed seed. Every person is fake (`Test Customer 0001`, phone `0000000001`, `House N, Test Street M`). No original record is copied.
- `sample_conversations.jsonl`: the **300 gold conversations**, byte-identical to the pack's file. It holds only customer message text and gold labels, with no names, phone numbers or emails. The generator refuses to write it unless a PII gate passes (no phone-like numbers, emails, or any customer name, phone or address line from the pack).

## Which data the app uses
`DATA_DIR` if set, otherwise `data/source/` when both pack files are there, otherwise `data/sample/`.

Neither file is used by the **evaluation API**. `POST /api/eval/conversations` reads the NDR live from the TMS sandbox with the evaluator's own `tms_api_key`. The files feed the tests, the offline eval harness (`scripts/run_eval.py`, Analytics page) and the initial brand list.

## Is the dataset complete?
`python scripts/check_dataset.py` checks the file: 2,000 rows, 2,000 unique AWBs and NDR ids; only `preferred_language` has empty values (613). With `--api <url>` it also compares every event with a running console, read only.

## Demo coverage: a simulated conversation for every eligible NDR
`scripts/demo_coverage.py` takes a local database and its own free account of the TMS sandbox, imports the 2,000 NDR events, and lets a simulated customer answer the agent on every NDR that may be contacted.

- **Real:** the AWB and NDR ids of that account, the agent, consent rules, reminders, hand-over, and every TMS sandbox write. A result counts only when the TMS shows it.
- **Simulated:** the customers. A script picks what each one wants and answers what the agent asks, in English, Hinglish, Hindi or Tamil. The shares are our choice, so **no rescue rate may be read from these conversations**.
- **Never relaxed:** closed, opted-out or otherwise blocked NDRs get no conversation and are listed with the reason.
- **Labels:** stored as simulations, shown as "Demo (simulated)", never counted as operational.
- **AWBs:** each TMS account has its own copy of the 2,000 events with its own prefix, so these AWBs differ from those of the deployed console. The last six digits are the same.
- It refuses a remote database and the TMS key of the deployed console. It can be stopped and started again.

```
python scripts/demo_coverage.py --new-account   # once
python scripts/demo_coverage.py                 # plan only
python scripts/demo_coverage.py --apply         # about 70 minutes: the sandbox allows 30 calls a minute
python scripts/demo_coverage.py --report        # counts and link checks
```
To look at it, start the API with `DATABASE_URL=sqlite:///./demo_coverage.db`, the key from `backend/.env.coverage` as `TMS_API_KEY`, `VOICE_PROVIDER=none` and `ENABLE_BACKGROUND_JOBS=false`.

## Demo records
`scripts/import_demo.py` fills a console database with **324 labelled demo conversations**, so that the pages have something to show. It is optional and has not been run on the live database.

- **Messages:** the 300 gold conversations, plus 24 synthetic ones in `demo/extra_conversations.jsonl`: a request for a person, a yes with a condition, a withdrawn return, a changed slot, doubt, and STOP in the middle, each in 4 languages. Customers and addresses are invented; the phone numbers cannot exist.
- **Answers and results:** nothing is made up. The real agent answers each conversation, against an in-memory copy of the TMS. No message, call or TMS write leaves the computer.
- **Labels:** source `demo`, AWB `DEMO-…`, a tenant of their own. The console marks them, refuses to change them, and never counts them as pilot results. No background job touches them.
- **Checks:** every row is validated first (ids, reasons, languages, no personal data); a conversation whose result differs from its label is not kept; ids are fixed, so a second run adds nothing.

```
python scripts/import_demo.py --database-url sqlite:///./demo_console.db            # plan only
python scripts/import_demo.py --database-url sqlite:///./demo_console.db --apply    # import
python scripts/import_demo.py --database-url sqlite:///./demo_console.db --remove   # delete the demo records again
```

## Using the original challenge pack (if you are permitted to)
1. Copy `ndr_events.jsonl` and `sample_conversations.jsonl` from the pack (`delivery_pack.zip`) into `data/source/`. They are gitignored, so they cannot be committed by accident.
2. Restart the API, or point `DATA_DIR` at any folder holding the two files.
3. Optional: run `python scripts/make_sample_data.py` to rebuild `data/sample/` from it.

Every TMS sandbox tenant (`POST /v1/sandbox/tenants`) is also seeded with the pack's 2,000 events, so live sync and the eval API always work on the real dataset without any local file.
