# Feed Cork SMS

Text-message reminders and replies for **[Feed Cork](https://feedcork.com)**, a volunteer-run food bank in Cork, Ireland.

> Status: early MVP, built December 2026 ahead of a pilot with Feed Cork in January 2027.

## The problem

Feed Cork hands out food to 100–250 households a week on two distribution days.
Today volunteers remind people by hand and have no easy way to know who is coming,
so food is either short or left over, and staff time goes on phone calls instead of people.

Most clients have a basic mobile phone, not a smartphone, and some don't have mobile data.
**Plain SMS is the one channel everyone has.**

## What it does

| | Feature | Status |
|---|---|---|
| 1 | Import clients from the team's existing spreadsheet (CSV) | ✅ |
| 2 | Only stores people who agreed to texts; numbers normalised to E.164 | ✅ |
| 3 | Templated bulk reminders per distribution day | 🔜 |
| 4 | Clients reply **YES / NO** to confirm attendance | ✅ parsing · 🔜 per-day dashboard |
| 5 | **STOP** opts out immediately, **START** opts back in | ✅ |
| 6 | Pluggable SMS providers (Twilio, Android phone gateway, sms.to) | ✅ interface + Twilio · 🔜 Android |
| 7 | Inbound SMS simulator for development and demos | ✅ |

## Privacy by design (GDPR)

Food-bank clients are vulnerable people, so the app keeps as little as possible:

- **Data minimisation.** Only `first_name`, mobile number and the consent record are stored.
  Any other column in the CSV (addresses, notes, household size…) is ignored and listed back to the user
  as "not stored". There is a test that checks this.
- **No consent, no record.** Rows without `sms_consent = yes` are not saved at all.
- **Opt-out is sacred.** STOP works instantly in many spellings, and re-importing a spreadsheet never
  re-subscribes someone who opted out.
- **Right to erasure.** One click removes a client and scrubs their number and texts from the message log.
- **Masked numbers in the UI and logs** (`+353******001`).
- Twilio webhooks are verified with `X-Twilio-Signature`, so nobody can forge replies or STOPs.

## Why SMS provider abstraction matters here

At ~250 messages a week, price matters to a charity:

| Option | Approx. cost per SMS to Irish mobile | Two-way? |
|---|---|---|
| Twilio | ~$0.078 | Yes, via an international long code (no Irish SMS numbers on Twilio) |
| sms.to and similar | ~$0.045 | Depends on sender type |
| Android phone + Irish SIM as gateway | €0 on a bundle with unlimited texts | Yes, natively, from a normal 08x number |

So the code talks to an `SmsProvider` interface, and Feed Cork can pilot on its own work phone
and switch to Twilio later without changing anything else. See [docs/twilio-replies.md](docs/twilio-replies.md)
for why replies to Twilio numbers can fail in Ireland.

## Run it locally

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env          # defaults: console provider, SQLite in data/
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000, import `sample_data/clients_sample.csv`
(fictional people and numbers), then go to **Inbound simulator** and reply as a client: `YES`, `no`, `STOP`.

```bash
pytest -q
```

## Project layout

```
app/
  main.py          FastAPI routes: dashboard, CSV import, simulator, Twilio webhook
  importer.py      CSV import with consent and minimisation rules
  inbound.py       YES / NO / STOP / START understanding (first word, several languages)
  phone.py         E.164 normalisation, mobile-only check, masking
  db.py            SQLite schema
  providers/       SmsProvider interface; console (dev) and Twilio implementations
tests/             pytest suite
sample_data/       fictional CSV for demos
docs/              design notes
```

## Roadmap

- Distribution days, templated bulk send and a per-day attendance dashboard
- Android SMS gateway provider (Feed Cork's own work phone)
- Deployment and demo video
- Architecture diagram
