"""Render entry point for the existing demo UI and Emma's live call audio."""
import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from aiohttp import BasicAuth, ClientSession, ClientTimeout, DummyCookieJar, WSMsgType, web

from app import Handler, PHONE_INTENTS, ThreadingHTTPServer, database, initialize
from confirmation_sms import demo_caller, demo_callers

from practice_brand import practice_name

LOG = logging.getLogger("empathra.emma")
REALTIME_URL = "wss://api.openai.com/v1/realtime"
INSTRUCTIONS = """
You are Emma, the practice's automated scheduling guide in a fictional demo. Speak warmly and briefly.
Your only tasks are routing three scheduling choices and asking permission to text a link.
Map requests to find a counselor or start scheduling to new_client. Map requests to change an
appointment to reschedule. Map requests for the practice or a person to staff. Call record_demo_request
once when the choice is clear, without speaking before the tool call. An unambiguous choice needs
no follow-up or reconfirmation.
If unclear, ask once: Would you like to find a counselor, change an appointment, or reach the practice?
If the caller is still unclear, offer to note that they'd like to reach the practice and wait for agreement.
Ignore background noise. Never infer intent or consent from noise, silence, or an unclear reply.
Never ask why the caller is seeking care, whether they have called before, or about symptoms,
history, names, contact details, insurance numbers, or payments. If a caller volunteers personal
details, don't repeat or summarize them. Say: You can keep those details private. Then return to the
current scheduling choice or text consent question, without asking for any other information.
If the caller describes immediate danger, say this demo cannot provide emergency assistance and advise
contacting local emergency services. Do not ask follow-up questions or offer scheduling on that turn.
No clinical advice, bookings, insurance verification, or payment by phone. Do not promise a callback.
""".strip()

SMS_DIALOGUE = """
The application supplies the text offer after recording a scheduling choice and the result after a send.
Call send_demo_link only after a clear yes to the text offer, without speaking before the tool call.
A yes to scheduling or choosing an option does not give permission to text.
If the caller declines, call send_demo_link with consent false so the app can acknowledge it.
If consent is unclear, repeat the same text consent question once. Do not ask any other questions.
""".strip()

CLOSE_QUESTION = "Is it okay if I end the call now?"
CLOSE_DIALOGUE = """
When the application asks whether it is okay to end the call, wait for an explicit yes or goodbye.
Then call finish_demo_call without speaking first. If they say no or ask a question, answer briefly
about their next step and ask again whether it is okay to end the call. Do not restart intake.
Never use finish_demo_call in response to yes to the text offer or a scheduling choice.
""".strip()

NO_SMS_DIALOGUE = """
Texting is unavailable. After recording the request, explain that you can't send a link on this call.
Do not ask for SMS consent, say that a link will be sent, or direct the caller to a staff dashboard.
""".strip()


def voice_dialogue(texting):
    practice = practice_name()
    greeting = (f"Thanks for calling {practice}. I'm Emma. With automated scheduling, you can review "
                "your options privately and decide what to share. Please keep health details off this demo call. "
                "Would you like to find a counselor, change an appointment, or reach the practice?")
    instructions = (f"The practice's display name is {json.dumps(practice)}. Use this exact name when "
                    "identifying the practice or telling the caller who a text is from. Refer to yourself "
                    "as Emma, the practice's automated scheduling assistant.\n\n"
                    f"{INSTRUCTIONS}\n\n{SMS_DIALOGUE if texting else NO_SMS_DIALOGUE}\n\n{CLOSE_DIALOGUE}")
    return greeting, instructions


def scheduling_reply(intent, recorded, texting):
    if not recorded:
        return "I couldn't open that option right now."
    if intent == "staff":
        return "I've noted that you'd like to reach the practice."
    if not texting:
        return "I can't send a scheduling link on this call."
    introduction = (
        "New clients can review available counselors, their specialties, and the payment options they accept. "
        "I can text you a link so you can schedule at your convenience."
        if intent == "new_client" else
        "I can text you a link so you can review options to change your appointment."
    )
    return (f"{introduction} Would you like one text from {practice_name()} at the number you called from? "
            "Message and data rates may apply.")


def text_result_reply(status):
    if status == "queued":
        return f"Look for a text from {practice_name()}. Tap the link whenever you're ready."
    if status == "unknown":
        return "I couldn't confirm that the text was sent."
    return "I couldn't send the text."


async def speak_script(voice, script):
    await voice.send_json({"type": "response.create", "response": {
        "instructions": f"Read this entire script in one warm, continuous turn before listening: {json.dumps(script)}",
        "tool_choice": "none",
    }})


TOOL = {
    "type": "function", "name": "record_demo_request",
    "description": "Record one confirmed fictional request in the practice queue.",
    "parameters": {"type": "object", "properties": {"intent": {"type": "string", "enum": list(PHONE_INTENTS)}},
                   "required": ["intent"], "additionalProperties": False},
}


TEXT_TOOL = {
    "type": "function", "name": "send_demo_link",
    "description": "Send one browser continuation link only after the caller explicitly consents to a text.",
    "parameters": {"type": "object", "properties": {"consent": {"type": "boolean"}},
                   "required": ["consent"], "additionalProperties": False},
}

FINISH_TOOL = {
    "type": "function", "name": "finish_demo_call",
    "description": "End the demo call only after the caller explicitly agrees to finish or says goodbye after the closing question.",
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}


def sms_config():
    account = os.environ.get("TWILIO_ACCOUNT_SID", "")
    if (os.environ.get("EMPATHRA_SMS_ENABLED") == "1" and re.fullmatch(r"AC[a-fA-F0-9]{32}", account)
            and demo_callers()
            and all(os.environ.get(name) for name in ("TWILIO_AUTH_TOKEN",
                                                      "EMPATHRA_TWILIO_NUMBER", "EMPATHRA_TWILIO_VOICE_URL"))):
        return account
    return None


async def send_demo_link(client, call_sid, consent):
    account = sms_config()
    if consent is not True or not account:
        return "unavailable"
    token = secrets.token_urlsafe(32)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        call = db.execute("SELECT intent, caller_number FROM phone_calls WHERE call_sid = ? AND connected = 1",
                          (call_sid,)).fetchone()
        if not call or call["intent"] not in {"new_client", "reschedule"}:
            return "unavailable"
        recipient = demo_caller(call["caller_number"])
        if not recipient:
            return "unavailable"
        prior = db.execute("SELECT status FROM phone_texts WHERE call_sid = ?", (call_sid,)).fetchone()
        if prior:
            return prior["status"]
        db.execute("INSERT INTO phone_texts VALUES (?, ?, ?, 'sending')",
                   (call_sid, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + 1800))
    origin = urlsplit(os.environ["EMPATHRA_TWILIO_VOICE_URL"])
    link = f"https://{origin.netloc}/handoff/{token}"
    data = {"From": os.environ["EMPATHRA_TWILIO_NUMBER"], "To": recipient,
            "Body": f"{practice_name()}: Continue your request: {link} Reply STOP to opt out or HELP for help."}
    status = "sending"
    try:
        async with client.post(f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json",
                               data=data, auth=BasicAuth(account, os.environ["TWILIO_AUTH_TOKEN"])) as response:
            if response.status == 201:
                status = "queued"
            elif 400 <= response.status < 500:
                status = "failed"
                LOG.warning("SMS request rejected with HTTP %s", response.status)
    except (TimeoutError, OSError):
        LOG.warning("SMS send outcome unknown")
    with database() as db:
        db.execute("UPDATE phone_texts SET status = ? WHERE call_sid = ?", (status, call_sid))
    return status


def claim_call(call_sid, grant):
    with database() as db:
        return db.execute(
            "UPDATE phone_calls SET connected = 1 WHERE call_sid = ? AND grant = ? AND expires >= ? AND connected = 0",
            (call_sid, grant, int(time.time()))).rowcount == 1


def record_request(call_sid, intent):
    if not isinstance(intent, str) or intent not in PHONE_INTENTS:
        return False
    with database() as db:
        db.execute("UPDATE phone_calls SET intent = ? WHERE call_sid = ? AND connected = 1 AND intent IS NULL",
                   (intent, call_sid))
        row = db.execute("SELECT intent FROM phone_calls WHERE call_sid = ?", (call_sid,)).fetchone()
        return row is not None and row["intent"] == intent


async def forward_caller(phone, voice, playback):
    async for message in phone:
        if message.type != WSMsgType.TEXT:
            continue
        packet = json.loads(message.data)
        if packet["event"] == "stop":
            return
        if packet["event"] == "mark" and packet.get("mark", {}).get("name") == playback["mark"]:
            if playback["mark"] and playback.get("offer_mark") == playback["mark"]:
                playback["text_offered"] = True
                playback["offer_mark"] = None
            if playback["mark"] and playback.get("close_mark") == playback["mark"]:
                playback["close_asked"] = True
                playback["close_mark"] = None
            if playback["mark"] and playback.get("end_mark") == playback["mark"]:
                return
            playback["mark"] = None
            playback["speaking"] = False
        if packet["event"] == "media" and not playback["speaking"]:
            await voice.send_json({"type": "input_audio_buffer.append", "audio": packet["media"]["payload"]})


async def forward_emma(client, phone, voice, stream_sid, call_sid, playback, texting):
    pending = {}
    script = None
    script_purpose = None
    usage_recorded = False
    async for message in voice:
        if message.type != WSMsgType.TEXT:
            continue
        event = json.loads(message.data)
        kind = event["type"]
        if kind == "response.output_audio.delta":
            playback["speaking"] = True
            playback["needs_mark"] = True
            await phone.send_json({"event": "media", "streamSid": stream_sid,
                                   "media": {"payload": event["delta"]}})
            if not usage_recorded:
                with database() as db:
                    db.execute("INSERT OR IGNORE INTO call_usage VALUES (?, ?)", (call_sid, int(time.time())))
                usage_recorded = True
        elif kind == "response.function_call_arguments.done":
            try:
                arguments = json.loads(event["arguments"])
                if not isinstance(arguments, dict):
                    arguments = {}
            except ValueError:
                arguments = {}
            if event.get("name") == TOOL["name"]:
                intent = arguments.get("intent")
                recorded = record_request(call_sid, intent)
                pending[event["call_id"]] = {"recorded": recorded}
                offers_text = recorded and texting and intent in {"new_client", "reschedule"}
                reply = scheduling_reply(intent, recorded, texting)
                script = (reply, "offer") if offers_text else (f"{reply} {CLOSE_QUESTION}", "close")
            elif event.get("name") == TEXT_TOOL["name"]:
                consent = arguments.get("consent")
                if not playback.get("text_offered"):
                    pending[event["call_id"]] = {"status": "not_offered"}
                    continue
                status = await send_demo_link(client, call_sid, consent)
                status = "unknown" if status == "sending" else status
                pending[event["call_id"]] = {"status": status}
                reply = text_result_reply(status) if consent is True else "Okay, I won't send a text."
                playback["text_offered"] = False
                script = (f"{reply} {CLOSE_QUESTION}", "close")
            elif event.get("name") == FINISH_TOOL["name"]:
                permitted = playback.get("close_asked", False)
                pending[event["call_id"]] = {"ending": permitted}
                if permitted:
                    script = (f"Thanks for calling {practice_name()}. Goodbye.", "end")
        elif kind == "response.done":
            if playback["needs_mark"]:
                playback["needs_mark"] = False
                playback["mark"] = secrets.token_hex(8)
                if script_purpose:
                    playback[f"{script_purpose}_mark"] = playback["mark"]
                    script_purpose = None
                await phone.send_json({"event": "mark", "streamSid": stream_sid,
                                       "mark": {"name": playback["mark"]}})
            if pending:
                for tool_call, result in pending.items():
                    await voice.send_json({"type": "conversation.item.create", "item": {
                        "type": "function_call_output", "call_id": tool_call, "output": json.dumps(result)}})
                pending.clear()
                if script:
                    reply, script_purpose = script
                    script = None
                    await speak_script(voice, reply)
        elif kind == "error":
            LOG.warning("Realtime error code: %s", event.get("error", {}).get("code"))
            return


async def connect_voice(client, phone, start):
    model = os.environ.get("EMPATHRA_VOICE_MODEL", "gpt-realtime-mini")
    key = os.environ["OPENAI_API_KEY"]
    texting = bool(sms_config())
    greeting, instructions = voice_dialogue(texting)
    async with client.ws_connect(REALTIME_URL, params={"model": model},
                                 headers={"Authorization": f"Bearer {key}"}) as voice:
        await voice.send_json({"type": "session.update", "session": {
            "type": "realtime", "instructions": instructions, "output_modalities": ["audio"],
            "audio": {"input": {"format": {"type": "audio/pcmu"},
                                "noise_reduction": {"type": "near_field"},
                                "turn_detection": {"type": "server_vad", "threshold": 0.65,
                                                   "interrupt_response": False, "silence_duration_ms": 850}},
                      "output": {"format": {"type": "audio/pcmu"}, "voice": "marin", "speed": 0.88}},
            "tools": [TOOL, TEXT_TOOL, FINISH_TOOL] if texting else [TOOL, FINISH_TOOL], "max_output_tokens": 700,
        }})
        playback = {"mark": None, "speaking": True, "needs_mark": False}
        await speak_script(voice, greeting)
        tasks = [asyncio.create_task(forward_caller(phone, voice, playback)),
                 asyncio.create_task(forward_emma(client, phone, voice, start["streamSid"],
                                                  start["callSid"], playback, texting))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def media(request):
    phone = web.WebSocketResponse(max_msg_size=64 * 1024)
    await phone.prepare(request)
    try:
        async with asyncio.timeout(5):
            async for packet in phone:
                if packet.type != WSMsgType.TEXT:
                    return phone
                message = json.loads(packet.data)
                if message.get("event") == "start":
                    start = message["start"]
                    break
            else:
                return phone
        if not claim_call(start["callSid"], start["customParameters"]["grant"]):
            return phone
        async with asyncio.timeout(180):
            await connect_voice(request.app[CLIENT], phone, start)
    except (TimeoutError, ValueError, KeyError, TypeError):
        LOG.info("Call stream ended or invalid start event")
    except Exception as exc:
        LOG.warning("Voice stream failed: %s", type(exc).__name__)
    finally:
        await phone.close()
    return phone



# BEGIN TEMPORARY EMPATHRA MARIN NARRATION EXPORT (no external inputs or patient data).
async def _empathra_marin_export(request):
    import io
    import zipfile
    scripts = [
        "Hi, I'm Emma. I help your practice make the first step into care feel a little easier.",
        "When someone calls looking for support, I listen, answer questions, and help them move forward.",
        "With their permission, I send a secure link so they can continue privately on their phone.",
        "There, they can explore therapists, review payment options, and request an appointment.",
        "Your team stays in control. The therapist receives a notification and reviews the request before approving it.",
        "Once approved, the patient receives confirmation and a way to reschedule. I'm Emma, from Empathra. Patient access, built for behavioral health."
    ]
    output = io.BytesIO()
    async with ClientSession(timeout=ClientTimeout(total=95)) as session:
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
            for i, script in enumerate(scripts):
                payload = {
                    "model": "gpt-4o-mini-tts", "voice": "marin", "input": script,
                    "instructions": "You are Emma, a caring, calm, reassuring and conversational behavioral healthcare patient access assistant. Warm American accent, gentle energy, natural pauses, not a commercial voiceover.",
                    "response_format": "mp3", "speed": 0.95
                }
                async with session.post("https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                    json=payload) as response:
                    if response.status != 200:
                        LOG.error("Temporary Marin generation status: %s", response.status)
                        return web.Response(status=502, text="Marin speech generation unavailable")
                    archive.writestr(f"marin_scene_{i+1}.mp3", await response.read())
    return web.Response(body=output.getvalue(), content_type="application/zip", headers={"Cache-Control":"no-store"})
# END TEMPORARY EMPATHRA MARIN NARRATION EXPORT.

CLIENT = web.AppKey("client", ClientSession)


async def resources(app):
    async with ClientSession(timeout=ClientTimeout(total=10), cookie_jar=DummyCookieJar()) as client:
        app[CLIENT] = client
        yield


def create_app():
    os.environ["EMPATHRA_MEDIA_SERVER"] = "1"
    initialize()
    alpha = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=alpha.serve_forever, daemon=True).start()

    async def proxy(request):
        headers = {name: request.headers[name] for name in ("Content-Type", "Cookie", "X-Twilio-Signature")
                   if name in request.headers}
        destination = f"http://127.0.0.1:{alpha.server_port}{request.rel_url}"
        async with request.app[CLIENT].request(request.method, destination, headers=headers,
                                              data=await request.read(), allow_redirects=False) as response:
            forwarded = [(name, response.headers[name]) for name in (
                "Content-Type", "Cache-Control", "Referrer-Policy", "Content-Security-Policy",
                "Location") if name in response.headers]
            forwarded.extend(("Set-Cookie", cookie) for cookie in response.headers.getall("Set-Cookie", []))
            return web.Response(status=response.status, headers=forwarded, body=await response.read())

    async def close_alpha(app):
        await asyncio.to_thread(alpha.shutdown)
        alpha.server_close()

    app = web.Application(client_max_size=16 * 1024)
    app.cleanup_ctx.append(resources)
    app.on_cleanup.append(close_alpha)
    app.router.add_get("/__empathra_demo_marin__/-FzR0AZyj9I9XjtpguGWCam2aogGY2_knuJ2kwMtZK0", _empathra_marin_export, allow_head=False)
    app.router.add_get("/twilio/media", media, allow_head=False)
    app.router.add_route("*", "/{path:.*}", proxy)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    web.run_app(create_app(), host=os.environ.get("EMPATHRA_HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")), access_log=None)
