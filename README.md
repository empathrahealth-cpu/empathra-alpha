# Empathra alpha

A runnable demo for Willow Creek Therapy, a fictional practice. Phone and SMS are simulated in the browser. The app stores requests and demo appointments in SQLite. Use fictional data only.

## Run

Requires Python 3.11+ and installed IANA timezone data for America/New_York. On Windows installs without IANA timezone data, run `py -m pip install tzdata` first.

On Windows, double-click `Start-Empathra.cmd` in the extracted folder and open http://127.0.0.1:8000 once the launcher says Empathra is listening. Leave the launcher open while you use the demo.

From a terminal, run `python app.py` (or `py app.py` on Windows) and open http://127.0.0.1:8000. The default SQLite database is created beside the app. Each browser session has its own demo queue and calendar.

## Walkthrough

- Run the new-client booking scenario. Choose Maria, pick an appointment, and check the confirmation and practice queue.
- Run the fit review scenario. Choose James and open the practice queue. Approve the request and reopen the caller view to book. Run it again to see the decline path.
- Run the rescheduling scenario. Pick a different time and confirm the updated visit.
- Run the scripted handoff and acknowledge the task in the queue.

The provider list shows accepted plans for the fictional practice. A mismatch goes to manual review. Appointments use Eastern time and the demo blocks duplicate bookings for the same provider and time within the session.

## Live alpha integration

The next milestone is connecting the live phone and messaging path to this workflow. It requires the Twilio number and messaging setup, an OpenAI API project, hosting, and a Google test calendar. The current build uses a single browser session for both caller and practice views. Before a hosted phone demo, it needs separate expiring caller links and authenticated practice access so testers can use the flow across devices.

## Phase 2 scheduling

The counselor cards use the Figma Make portraits. Booking and rescheduling show available times grouped by day. Open **Scheduling** in the practice sidebar to see confirmed appointments grouped by date. Availability and bookings use the local demo database.

## Twilio inbound call test

The signed voice endpoint plays a short test greeting. It does not use voice AI, send SMS, or collect intake information.

1. Deploy the alpha on a host with a public HTTPS URL. Set `EMPATHRA_HOST=0.0.0.0` and start with `python app.py`. The host can set `PORT`.
2. In the host's environment settings, set `TWILIO_AUTH_TOKEN` to the auth token for the account or subaccount that owns the test number. Set `EMPATHRA_TWILIO_NUMBER` to the test number in E.164 format and `EMPATHRA_TWILIO_VOICE_URL` to the exact public HTTPS URL ending in `/twilio/voice`.
3. In Twilio Console, open the dedicated number under **Phone Numbers → Manage → Active numbers**. Set **A call comes in** to **Webhook**, choose **HTTP POST**, paste that same URL, and save.
4. Call the test number and listen for the Empathra test greeting.
