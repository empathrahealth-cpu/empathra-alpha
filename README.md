# Empathra patient SMS follow-through

Extract this complete release and upload its contents together to the root of the existing GitHub repo. Keep the assets and figma-caller folders intact, including figma-caller/dist. Keep the existing Render Free deployment, Twilio voice settings, and handoff SMS configuration.

Use a fresh SMS link for testing. The patient flow omits practice navigation and blocks practice routes in the redeemed browser session. Use a separate browser or desktop for the practice demo. This release does not add general staff authentication or cross-device approval.

The insurance page offers the phone camera for a sample card. The photo is previewed locally and is not uploaded. Caller selects a sample plan manually. OCR and real insurance-card processing are outside this release.

The booking confirmation text has its own unchecked consent option and is sent only after the booking is confirmed, once per request. Twilio's accepted response means queued; confirm delivery on the phone. Keep confirmations off while the campaign covers only the intake handoff. Once confirmation messages and their opt-in are covered by your Twilio campaign, set TWILIO_MESSAGING_SERVICE_SID to the linked service SID starting with MG and EMPATHRA_CONFIRMATION_SMS_ENABLED to 1. Leave the AC account SID and voice number settings in place. Use a fresh handoff, choose a directly bookable route, select the confirmation checkbox and complete booking.

Render uses pip install -r requirements.txt to build and python emma.py to start.
