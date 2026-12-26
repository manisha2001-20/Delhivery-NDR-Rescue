# Where AI helped, where its work was checked, what broke

This project was built with Claude Code. Claude wrote most of the code, tests and documents, and it also ran the checks described here. I set the goals, asked for the reviews and decided what was released. The main safety rules (STOP is final, no promises, no customer data to an AI provider) come from the client's brief; I asked for stricter ones on top, above all that safety comes before accuracy. Every commit names Claude as co-author. This page lists what that meant in practice. Each item can be checked in the Git history or by running the named test.

## AI inside the product
- **Rules answer first.** The live service runs without an AI key: a rule parser reads English, Hindi, Hinglish and Tamil. It costs nothing per message, gives the same answer twice and can be tested.
- **Claude is an optional helper.** It sees only redacted text. It may name the intent and suggest a day or time, which the customer still has to confirm. It cannot confirm, write to the TMS or word a reply. This is tested with mocks; no real Claude call has been made in the product yet.
- **Why not a model for everything?** A wrong "yes" sends a courier or returns an order. That decision has to be explainable, so consent is decided by code that says which words it accepted.

## Where AI helped most
| Work | What it gave |
|---|---|
| Language rules in four languages | Many ways to say the same thing, including spoken Hinglish and Tamil |
| Hostile test messages | Separate AI authors, who had not seen the rules, wrote sets that were scored once after the code was frozen |
| Tests | Over 10,000 automated checks; about 7,000 of them run the same checks over long lists of messages and records, so they are not separate test ideas |

## Where its result was not taken as it was
| First result | What the check showed | What changed |
|---|---|---|
| 300 of 300 sample conversations correct | The rules were written while reading these samples, so the figure proves little | New sets were written by separate AI authors and scored once: 91%, 79% and, for the hardest, 70% in the latest rounds. Earlier versions scored between 49% and 91%. All are published in [TESTING.md](TESTING.md) |
| Consent rules that looked complete | The first hostile set found 10 wrong yeses in 240 messages | Consent was rebuilt clause by clause (`5d059bd`). Two further sets and v18 and v19: 0 wrong yeses |
| "Refund" guard with tests | "We will refund you 100%" was still accepted from the desk | `654fcab`, 17 test cases in both directions |
| Sync button that worked | One click would have opened a conversation for every failed delivery, although automatic contact was off | `107f017` |

## What broke, and how it was fixed
| Problem | Cause | Fix |
|---|---|---|
| The deployed console could not reach the API | A web address pasted with a slash at the end | `3101f9f` |
| The right desk token could be refused | A space copied along with it | `e0a5b7f` |
| Health checks took 2.6 to 4.9 s during a sync | 50 records stored in one go while everyone waited | `107f017`: 0.6 s in the same measurement |
| **STOP written while a person had the conversation was not recorded** | During a takeover the message was stored before anyone looked for STOP | Found in a review with Claude on 26 December, after the version had been released. STOP now counts whoever is answering |

The same review found smaller faults that the 300 samples had not shown: "tomorrow" alone was not understood; a visit and an address in one message ended up in the address line; pincodes in Hindi or Tamil digits were refused; wrong pincodes were asked for without end; the message a customer wrote during a takeover got no answer after the hand-back. `backend/tests/test_round2_fixes.py` covers each of them. On the version before, most of these tests fail.

## What is still weak
- STOP is found by rules, so a wording nobody thought of can still be missed. A second look on 26 December tried 43 wordings and 23 were missed ("Hi, STOP", "ok stop", "stop calling me"). 42 of the 43 now work. "रुको" ("wait") is left out on purpose: people write it to win time or to keep the parcel, and a STOP cannot be taken back by the agent. It asks again and writes nothing. "रुको, STOP" and "रुको, मैसेज मत भेजो" do count.
- "Don't call me" with nothing else said now ends all contact, not only calls. That is the careful reading. "Don't call, just message me" still allows messages.
- Unusual wording. The latest unseen sets gave 70% to 91%. When unsure, the agent asks again and then hands over to a person.
- Tamil written in English letters is not understood; it goes to the desk after three tries.
- The language rules were not checked by native speakers.
- No real customer has been messaged or called. WhatsApp, voice and Claude are tested with simulated services only.
- The pilot targets (RTO, re-attempt success, response time) cannot be shown without a live pilot.
