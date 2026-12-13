# Empathra alpha · pre-Medplum release

This is the complete alpha through simulated remittance. Use this release in place of the individual update ZIPs. The frontend source and compiled assets are included.

## Update the existing Render deployment

1. Extract the ZIP. In the existing Empathra GitHub repository, upload the extracted contents in one commit. The root should contain `app.py`, `emma.py`, `requirements.txt`, `style.css`, `assets/`, and `figma-caller/`. Keep `figma-caller/dist/` and its asset subfolder in place. Upload the files and folders inside the ZIP.
2. Deploy that commit on the existing Render service. Keep the Build Command `pip install -r requirements.txt` and the Start Command `python emma.py`. Render supplies `PORT`; the existing host setting is `EMPATHRA_HOST=0.0.0.0`. Node is unnecessary on Render because the frontend is prebuilt.
3. Keep the existing Twilio webhook at `/twilio/voice` and your current Render environment variables. These include `OPENAI_API_KEY`, `TWILIO_AUTH_TOKEN`, `EMPATHRA_TWILIO_NUMBER`, `EMPATHRA_TWILIO_VOICE_URL`, and `EMPATHRA_TEST_CALLER`. Keep secrets in Render.
4. The SMS handoff is optional. Leave it disabled if A2P approval is pending. A registered, configured test number can use `EMPATHRA_SMS_ENABLED=1` and the owning `TWILIO_ACCOUNT_SID` with the existing settings. With SMS disabled, start the caller flow manually from the dashboard.

No Medplum settings are required. The alpha stores fictional data in SQLite. A fresh deployment or restart on Render Free can reset that data.

## Verify the workflow

1. Open the hosted app to wake it, then call Emma from the configured test cell and request a new appointment.
2. Open **Dashboard → Live Call Activity → Open caller flow**. Choose a sample insurance plan or self-pay:
   - **Aetna** shows a simulated active result. Select Maria to book directly.
   - **Cigna** needs review. Select James, approve in the practice queue, then return to the caller view to book.
   - **Blue Cross** shows simulated inactive coverage. Choose another plan or self-pay.
   - **Self-pay** shows the therapist profiles, a fictional $120 visit and a $25 deposit. Choose a time and complete or decline the test checkout.
3. Open **Scheduling** to find the confirmation. Reschedule the same appointment from its caller view.
4. In the same browser, open **Remittance → Create simulated payout** to reconcile a successful deposit to its receipt. The $25 test deposit has a fictional $1 fee and $24 net payout.

The insurance check uses fixtures. Checkout and payouts are simulated. The calendar is the alpha schedule. Use fictional data only.

## Local browser-only demo

Run `python app.py` from the extracted folder and open http://127.0.0.1:8000. On Windows use `Start-Empathra.cmd` after installing Python. Install `tzdata` if your Python installation lacks time-zone data. For a local voice server, install from `requirements.txt` and run `python emma.py`; real Twilio calls still require the configured public HTTPS endpoint.
