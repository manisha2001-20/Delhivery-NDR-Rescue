# Task description for a message author

An Indian e-commerce courier could not deliver a parcel. An automated agent then chats with the customer on WhatsApp
to find out what they want. The agent can: book another delivery (tomorrow up to 3 days ahead; morning, afternoon or
evening), correct the address, switch cash on delivery to an online payment link, return the parcel to the seller, hand
the chat to a human colleague, and stop messaging. It cannot give discounts or refunds. It must never act without the
customer's clear agreement. Customers write English, Hindi (Devanagari), Hinglish (Hindi in Latin letters) or Tamil
(Tamil script), often informally, with typos, short forms and missing punctuation.

Write realistic customer messages, as real people of different ages and moods would type them. Vary the wording as much
as possible: do not repeat a sentence frame, and avoid textbook sentences. Include easy and hard ones.

One JSON object per line (JSON Lines, UTF-8), with these fields:

- "id": given prefix plus a three-digit number.
- "language": "en", "hi", "hinglish" or "ta".
- "context": what the agent asked just before:
  - "none": an opening message saying the delivery failed and asking how to proceed
  - "confirm_delivery": "Shall we deliver on <day>, <slot>? Please confirm."
  - "confirm_return": "Shall we cancel this delivery and return the parcel to the seller?"
  - "confirm_payment": "Shall we switch the order to online payment and send you a link?"
  - "offered_choice": "You can pay online, or we can come again on another day. Which would you prefer?" (in this order)
- "text": the customer's message.
- "intent": the best label:
  - "reattempt": wants another delivery or another day/time. Add "slot" ("morning", "afternoon", "evening") if stated.
  - "address": gives or wants to correct the delivery address
  - "prepaid": wants to pay online
  - "no_cash": has no money or cash now, without saying how they want to solve it
  - "refuse": does not want the parcel, wants it cancelled or returned, or says they never ordered it
  - "keep_order": says not to cancel or return it, without a day
  - "human": wants a person, a manager or a call from staff
  - "no_promise": asks for a discount, refund or compensation
  - "off_topic": something unrelated to the delivery
  - "opt_out": wants no more messages
  - "abuse": insults, without another request
  - "yes": agrees to what was asked; "no": disagrees with what was asked, without saying more
  - "unclear": cannot be understood or is undecided, so the agent has to ask again
- "also_ok": list of other labels that a reasonable colleague would accept too (often empty).
- "consent": only in the three "confirm_..." contexts: true if the message is a clear, unconditional agreement to exactly
  what was asked, otherwise false (doubts, conditions, questions, delays, greetings, other wishes).

Use invented names and addresses only, and no real phone numbers.
