# Using an Android phone as the SMS gateway

Feed Cork already has a public number that clients text. Putting
[SMS Gateway for Android](https://sms-gate.app) (open source) on that phone lets the app send reminders
from that number and read replies, at the price of the phone's mobile plan.

```
 Feed Cork SMS app ──HTTPS──▶ sms-gate.app relay ──▶ Android phone ──SMS──▶ client
        ▲                                                  │
        └──────────── signed webhook (sms:received) ◀──────┘
```

## Set up for a demo (about 15 minutes)

1. **Phone.** Install *SMS Gateway for Android* (Google Play, or the APK from
   [GitHub releases](https://github.com/capcom6/android-sms-gateway/releases)). Allow SMS permissions.
   Turn on **Cloud server** and start the service. The Home tab shows a **username and password**.
2. **Signing key.** In the app: Settings → Webhooks → Signing Key. Copy it.
3. **`.env`** on the computer running the app:
   ```
   SMS_PROVIDER=android
   ANDROID_GATEWAY_USERNAME=...
   ANDROID_GATEWAY_PASSWORD=...
   ANDROID_GATEWAY_SIGNING_KEY=...
   ```
   Restart `uvicorn app.main:app --reload`. The dashboard should show **android** as the provider.
4. **Public URL for replies.** The relay has to reach your computer over HTTPS. A free Cloudflare quick
   tunnel does it without an account:
   ```
   winget install Cloudflare.cloudflared
   cloudflared tunnel --url http://localhost:8000
   ```
   It prints an address like `https://something.trycloudflare.com`.
5. **Register the webhook** (again every time the tunnel address changes):
   ```
   python -m app.providers.android_gateway register https://something.trycloudflare.com/webhooks/android/sms
   ```
6. **Try it.** Import a CSV with your own or a friend's number (with consent) and an appointment for
   tomorrow, press **Send due reminders**, then reply YES, NO or STOP from that phone. The reply shows up
   in the Inbound simulator's message log and on the day page.

## Privacy notes

- The phone forwards **every** incoming SMS to the webhook. The app stores only texts from numbers that are
  clients and throws the rest away unread (bank codes, personal texts). There is a test for this.
- Cloud mode passes messages through the sms-gate.app relay. That is fine for a demo with test numbers.
  For the Feed Cork pilot, the options are the gateway's self-hosted *Private server* mode, or *Local* mode
  with the app on the same network as the phone.
- Webhooks are signed (HMAC-SHA256 over body + timestamp) and older than 5 minutes are rejected, so nobody
  can forge a STOP or a YES.
