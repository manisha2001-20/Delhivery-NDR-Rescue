# Data

| Folder | In git? | Contents |
|---|---|---|
| `source/` | briefs only | The original challenge pack. `ndr_events.jsonl` contains customer names, phone numbers and addresses, so the `*.jsonl` files are **gitignored** and never published. |
| `sample/` | yes | Public, PII-free substitutes, built by `scripts/make_sample_data.py`. |
| `heldout/` | only `phrasings.jsonl` and the author brief | Labelled evaluation messages in 4 languages. `phrasings.jsonl` (48) is a regression set. The other sets are kept private until their publication is confirmed: v2 to v5 (own wording), and v6 to v18 and three hostile consent sets by separate AI authors who got only `AUTHOR_BRIEF.md`. Tests and scripts work without them. Names and scores: [docs/TESTING.md](../docs/TESTING.md#scorecard-of-all-sets) |

`data/sample/` contains:
- `ndr_events.jsonl`: **2,000 synthetic NDR events** with the same schema and aggregate mix (brand, reason, language, city, COD amount, item) as the pack, sampled with a fixed seed. Every person is fake (`Test Customer 0001`, phone `0000000001`, `House N, Test Street M`). No original record is copied.
- `sample_conversations.jsonl`: the **300 gold conversations**, byte-identical to the pack's file. It holds only customer message text and gold labels, with no names, phone numbers or emails. The generator refuses to write it unless a PII gate passes (no phone-like numbers, emails, or any customer name, phone or address line from the pack).

## Which data the app uses
`DATA_DIR` if set, otherwise `data/source/` when both pack files are there, otherwise `data/sample/`.

Neither file is used by the **evaluation API**. `POST /api/eval/conversations` reads the NDR live from the TMS sandbox with the evaluator's own `tms_api_key`. The files feed the tests, the offline eval harness (`scripts/run_eval.py`, Analytics page) and the initial brand list.

## Using the original challenge pack (if you are permitted to)
1. Copy `ndr_events.jsonl` and `sample_conversations.jsonl` from the pack (`delivery_pack.zip`) into `data/source/`. They are gitignored, so they cannot be committed by accident.
2. Restart the API, or point `DATA_DIR` at any folder holding the two files.
3. Optional: run `python scripts/make_sample_data.py` to rebuild `data/sample/` from it.

Every TMS sandbox tenant (`POST /v1/sandbox/tenants`) is also seeded with the pack's 2,000 events, so live sync and the eval API always work on the real dataset without any local file.
