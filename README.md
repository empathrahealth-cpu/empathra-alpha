# Empathra alpha · white-label patient checkout

Extract the ZIP and upload all contents to the existing Empathra GitHub repo root as one commit. Keep the full figma-caller folder, including dist. Render still uses pip install -r requirements.txt and python emma.py.

Start a fresh call and open the new intake link. The browser flow uses the Willow Creek Therapy wordmark by default. To change the display name, set EMPATHRA_PRACTICE_NAME in Render. A successful booking or test deposit ends at Appointment confirmed with counselor, time, and deposit receipt where applicable. The separate rescheduling scenario is still available from a returning caller's Emma conversation.

The current Empathra campaign wording remains the default for live SMS. After confirming that your messaging registration covers sending on behalf of the practice, EMPATHRA_PRACTICE_SMS_BRANDING=1 changes the name in Emma's SMS invitation and in the message body to the practice name. The sender still uses the registered Twilio number. The demo wordmark is not an official third-party mark.

Booking confirmation is a separate opt-in and is off by default. Once the campaign covers that additional text and opt-in, set TWILIO_MESSAGING_SERVICE_SID to the approved service's MG SID and EMPATHRA_CONFIRMATION_SMS_ENABLED to 1. Keep the AC account SID in TWILIO_ACCOUNT_SID. Run a fresh SMS handoff, opt in at checkout, and complete booking. The on-screen queued status confirms API acceptance; check the phone for carrier delivery.
