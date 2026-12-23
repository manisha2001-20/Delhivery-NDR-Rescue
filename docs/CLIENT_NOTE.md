# Note to Dellivery: NDR rescue pilot

**To:** Ritu Malhotra, Head of Last-Mile Operations

**What you can use now.** Your desk opens one screen, sees every NDR conversation, and can take over any of them: https://ndr-rescue-console.vercel.app. The agent chats with the customer in English, Hindi, Hinglish or Tamil and settles the delivery: a new slot, a corrected address, online payment, or a confirmed return. The result goes into the TMS.

**What we built it to protect**

- **No double bookings.** Every TMS write carries a unique key. Repeats, retries and lost answers lead to one booking.
- **Nothing without a clear yes.** The agent proposes one exact change and writes it only when the customer agrees to it.
- **STOP is final.** The customer gets one confirmation and no further messages, also for later parcels.
- **No promises.** Refunds, discounts and free delivery are blocked, for the agent and for the desk.
- **Privacy.** Phone numbers and addresses are masked without the desk token and are not sent to an AI provider.

**What we measured**

- All 36 workflow runs in your TMS sandbox ended correctly: every outcome in every language.
- All 300 sample conversations are handled correctly. We built the rules with these, so expect less from real customers.
- On 120 new everyday messages written by a separate AI that had not seen the rules, the agent understood nine in ten (145 of 160). With unusual wording expect clearly less: an earlier version understood 37 of 60. Details are in [TESTING.md](TESTING.md). It never took a message wrongly as a yes. When unsure it asks again, and after three times your desk gets the case.
- AI cost per rescued shipment is ₹0 today, because rules answer every message. WhatsApp fees are not included.

**What we did not do**

- No message has gone to a real customer. WhatsApp and phone calls are built and tested with simulated services only; they need your business accounts.
- We have no result yet for your targets (RTO below 24%, re-attempt success above 70%, median under 2 hours). Only a live pilot can show them; the dashboard already measures them.
- Unusual wording is the weakest point, and it can include an unusual way of saying "stop". Your desk should look at unclear conversations daily in the first weeks.

**What we need from you**

1. A verified WhatsApp Business number and an approved first message.
2. One brand for a two-week pilot, with a named person at the desk.
3. A native speaker each for Hindi and Tamil to check the messages.
4. Delivery results from the TMS, so that re-attempt success can be measured.
