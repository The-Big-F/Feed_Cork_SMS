# Feed Cork SMS

Text-message reminders and replies for **[Feed Cork](https://feedcork.com)**, a volunteer-run food bank in Cork, Ireland.

> Status: early MVP, built December 2026 ahead of a pilot with Feed Cork in January 2027.

## The problem

Feed Cork hands out food to 100–250 households a week, by appointment, on two distribution days.
Clients get a paper flyer with their next appointment. Texting reminders by hand took too much
volunteer time, so it stopped. Missed appointments mean wasted slots and food, and people who need
support the most are often the ones juggling the most.

Clients already contact Feed Cork on its public number (on WhatsApp) to change an appointment.
So the app sends an **SMS reminder before each client's next appointment, from that same number**,
and lets people reply to confirm, cancel or ask to reschedule.

Most clients have a basic mobile phone, not a smartphone, and some don't have mobile data.
**Plain SMS is the one channel everyone has.**

## What it does

| | Feature | Status |
|---|---|---|
| 1 | Import clients from the team's existing spreadsheet (CSV) | ✅ |
| 2 | Only stores people who agreed to texts; numbers normalised to E.164 | ✅ |
| 3 | Appointments per client (from the CSV or booked in the app) and an SMS reminder 24 h before each one | ✅ |
| 4 | Clients reply **YES / NO** to confirm or cancel; anything else is flagged for a volunteer to reschedule | ✅ |
| 4b | Per-day view: who was reminded, who said yes/no, who came | ✅ |
| 5 | **STOP** opts out immediately, **START** opts back in | ✅ |
| 6 | Pluggable SMS providers: Android phone gateway, Twilio (sms.to later) | ✅ |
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
- Webhooks from Twilio and the Android gateway are signature-checked, so nobody can forge replies or STOPs.
- Texts to the gateway phone from people who aren't clients are dropped, not stored.

## Why SMS provider abstraction matters here

At ~250 messages a week, price matters to a charity:

| Option | Approx. cost per SMS to Irish mobile | Two-way? |
|---|---|---|
| Twilio | ~$0.078 | Yes, via an international long code (no Irish SMS numbers on Twilio) |
| sms.to and similar | ~$0.045 | Depends on sender type |
| Android phone + Irish SIM as gateway | €0 on a bundle with unlimited texts | Yes, natively, from the number clients already know |

So the code talks to an `SmsProvider` interface, and Feed Cork can pilot on its own work phone
and switch to Twilio later without changing anything else. See [docs/twilio-replies.md](docs/twilio-replies.md)
for why replies to Twilio numbers can fail in Ireland (in testing, Twilio could only offer a German +49 number),
and [docs/android-gateway.md](docs/android-gateway.md) for setting up the phone.

## Run it locally

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env          # defaults: console provider, SQLite in data/
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000, import `sample_data/clients_sample.csv`
(fictional people, numbers and appointments), open an appointment day, then go to **Inbound simulator** and reply as a client: `YES`, `no`, `STOP`.

Reminders are sent by the **Send due reminders** button, or by running this every 15 minutes
(cron, or Task Scheduler on Windows). It is safe to run repeatedly: each appointment is reminded once.

```bash
python -m app.appointments
```

```bash
pytest -q
```

## Project layout

```
app/
  main.py          FastAPI routes: dashboard, CSV import, simulator, Twilio webhook
  importer.py      CSV import with consent and minimisation rules
  appointments.py  appointments, reminder template, due-reminder sending, per-day summary
  inbound.py       YES / NO / STOP / START understanding (first word, several languages)
  phone.py         E.164 normalisation, mobile-only check, masking
  db.py            SQLite schema
  providers/       SmsProvider interface; console (dev), Android gateway and Twilio
tests/             pytest suite
sample_data/       fictional CSV for demos
docs/              design notes
```

## Roadmap

- Pilot on Feed Cork's public number (self-hosted gateway relay)
- WhatsApp as an optional second channel
- Deployment and demo video
- Architecture diagram
