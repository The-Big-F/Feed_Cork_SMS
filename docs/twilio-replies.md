# Why replies to Twilio messages don't arrive in Ireland

During testing, replies from an Irish mobile (Revolut Mobile) to messages sent through Twilio never
reached Twilio. These are the likely causes, most likely first.

## 1. Twilio has no Irish SMS-capable numbers

Twilio's Ireland guidelines list domestic long codes and short codes as **not supported** for SMS.
Two-way SMS in Ireland only works through an *international* long code, e.g. a US (+1) or UK (+44) number.
Source: https://www.twilio.com/en-us/guidelines/ie/sms

## 2. Irish networks may rewrite the sender

The same page says Three Ireland and Meteor (Eir) don't support international long codes. Traffic to them is
"best effort" and **the long code is replaced with an alphanumeric sender ID** outside Twilio.
An alphanumeric sender (like `FeedCork`) cannot be replied to, so the phone has nowhere to send the reply.
Revolut Mobile is an MVNO built with Gigs on top of one of the Irish host networks, so it can inherit this.

## 3. Replying costs international SMS

If the message does show a +1 / +44 number, replying means texting abroad. Many Irish bundles,
especially MVNO and fintech plans, include unlimited texts to Irish numbers only and may block or charge
international SMS.

## 4. Sending with an alphanumeric sender ID

If the Messaging Service or `From` was an alphanumeric ID, replies are impossible by design.

## How to check

1. On the phone: what sender did the test SMS show? A name → cause 2 or 4. A +1 / +44 number → cause 3.
2. In Twilio Console → Monitor → Logs → Messaging, filter on *Incoming*. If nothing is there, the reply
   never left the mobile network.
3. Check that the Twilio number has an SMS webhook URL set (Phone Numbers → Active numbers → Messaging).
4. Try replying from a phone on a different network (e.g. Vodafone).

## What we do instead

- **Pilot: Android SMS gateway.** Feed Cork's own work phone, with an ordinary Irish 08x SIM, sends
  and receives through an app such as SMS Gateway for Android or textbee. Clients see a normal Irish
  number and reply for free; no international routing at all.
- **Development: inbound simulator** (`/simulator`) runs the exact code path of a real webhook, so
  replies can be built and demoed without depending on any network.
- **Later / fallback: Twilio or sms.to** behind the same `SmsProvider` interface.
