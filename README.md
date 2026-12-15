# Empathra alpha with practice-branded calls, booking, and confirmations

Extract this ZIP and upload its contents to the existing GitHub repo root in one commit. Include the entire figma-caller/dist directory and its dist/ocr assets. Keep Render's existing pip install -r requirements.txt build command and python emma.py start command.

## Emma's short scheduling flow

Emma asks whether the caller wants to find a counselor, change an appointment, or reach the practice. For new clients she briefly describes counselor profiles, specialties, and payment options, then asks for permission to send the practice-branded link. Existing patients can request a rescheduling link. Emma redirects personal or clinical details back to the current scheduling question.

Test with fictional details. Try “I'd like to find a counselor,” say yes to the text offer, and check that only one link is sent. Repeat with “no” and with a volunteered fictional reason for calling. Emma should avoid follow-up questions about the reason. For rescheduling, say “I'd like to change an appointment.”

## Practice identity

The default is Willow Creek Therapy. Set EMPATHRA_PRACTICE_NAME to change the patient-facing name in Emma's greeting, handoff text, browser pages, and booking confirmation text. This release always uses the practice name for patient messaging. The former EMPATHRA_PRACTICE_SMS_BRANDING switch is no longer used. The test number still supplies the SMS sender number. The address bar still shows the current hosting domain.

Verify with Twilio that the sending brand and campaign cover the practice name, handoff link, and requested appointment and receipt confirmations before using the new SMS copy. Use the approved Messaging Service containing the current test number.

## Confirmation texts

Keep EMPATHRA_SMS_ENABLED=1. With the applicable campaign in place, set EMPATHRA_CONFIRMATION_SMS_ENABLED=1. TWILIO_ACCOUNT_SID takes the account SID starting with AC and TWILIO_MESSAGING_SERVICE_SID takes the approved service SID starting with MG. Keep the current token, Twilio number, test caller, and voice URL.

Call from the configured test cell, ask for a new appointment, and open the fresh text link. Choose Self-pay, select a counselor and time, then check “Text me a confirmation” before paying the test deposit. The final page shows the receipt and text status. A queued status means Twilio accepted the message. Check Twilio Messaging Logs for delivery. Render logs show the accepted message SID or the Twilio rejection code. The text includes the test deposit amount and receipt reference.

## Insurance OCR

Open sample-insurance-card.png on a second screen. Call Emma from the configured test number, say you are a new patient, and open the link she texts you. At the insurance step, tap Take card photo and aim at the sample card. The review should show Aetna, member ID AB123456, and group number 98765. Compare the numbers with the card and correct them if the camera read them differently. Tap Continue with Aetna selected to proceed. If the photo is unreadable, retake it or choose a sample plan manually.

Text recognition runs in the browser. Only the selected sample plan is submitted. The photo, member ID, and group number do not go to the server or an insurance company. This alpha uses fictional cards and demo eligibility, including the Stedi sandbox fixture when enabled.
