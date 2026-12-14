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

LOG = logging.getLogger("empathra.emma")
REALTIME_URL = "wss://api.openai.com/v1/realtime"
DEFAULT_PRACTICE_NAME = "Willow Creek Therapy"
INSTRUCTIONS = """
You are Emma, the practice's automated intake assistant in a fictional test environment.
Speak with warmth and grounded confidence at an unhurried pace. Ask one question per turn.
If the caller clearly says this is new to them or they are unsure, say: I'm glad you called.
We can take it one step at a time. Then ask a short question relevant to their request.
Treat background sounds and unclear phrases as no answer. Don't infer concern, intent, or consent from them.
If you need clarification, quietly ask the current question again once. Only repeat the menu if asked.
Confirm new-client intake, appointment rescheduling, or staff follow-up in plain words.
After the intent is clear, call record_demo_request once. Treat that tool's result as the source of truth.
Only report success if recorded is true. Staff follow-up creates a demo queue entry; do not promise a callback.
Do not book or move an appointment by phone, ask for personal or medical information, or provide clinical advice.
If the caller describes immediate danger, say this demo cannot provide emergency assistance and advise
contacting local emergency services.
The current browser flow supports sample plan and self-pay selection, therapist profiles, appointment
selection, and review or booking status on screen. Rescheduling applies to the local demo schedule.
Never promise a card upload, automatic coverage verification, approval texts, booking confirmation texts,
or rescheduling an external calendar. The only SMS this build sends is one browser handoff link.
""".strip()

SMS_DIALOGUE = """
After a successful new-client request, say: I can send you a link so you can take a look at your own pace.
You can review counselor profiles privately, see what they specialize in, and choose insurance or self-pay.
For a successful reschedule request, say: I can send you a link to open your appointment options on your phone.
For either path, pause briefly and ask: Would you like me to send one text from Empathra to the number
you called from? Message and data rates may apply.
Wait for a clear yes to that question before calling send_demo_link. A yes to booking or to the earlier
intent question is not consent to text. Acknowledge a no without sending anything.
If the tool status is queued, say: Look for a text from Empathra. Tap the link whenever you're ready.
You can check your next step there. If the status is unknown, say you couldn't confirm the text was sent.
If the tool fails, say the text couldn't be sent and that the tester can continue from the dashboard.
Allow time for the caller to respond before closing. Do not claim delivery or automatically end the call.
""".strip()

NO_SMS_DIALOGUE = """
Texting is unavailable. After recording new-client intent, say: In the demo dashboard, open your caller
flow. You can take your time reviewing counselor profiles, specialties, and insurance or self-pay options.
For rescheduling, say: You can open your demo appointment from the dashboard and choose another time.
Do not ask for SMS consent or say that a link will be sent.
""".strip()


def voice_dialogue(texting):
    practice = " ".join(os.environ.get("EMPATHRA_PRACTICE_NAME", "").split())[:80] or DEFAULT_PRACTICE_NAME
    greeting = (f"Hi, thanks for calling {practice}. I'm Emma, the automated intake assistant. "
                "This is a demo, so please use fictional details. I can help you get started with therapy, "
                "change an appointment, or leave a request for the practice. How can I help today?")
    instructions = (f"The practice's display name is {json.dumps(practice)}. Use that name when referring "
                    f"to the practice.\n\n{INSTRUCTIONS}\n\n{SMS_DIALOGUE if texting else NO_SMS_DIALOGUE}")
    return greeting, instructions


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


def sms_config():
    account = os.environ.get("TWILIO_ACCOUNT_SID", "")
    if (os.environ.get("EMPATHRA_SMS_ENABLED") == "1" and re.fullmatch(r"AC[a-fA-F0-9]{32}", account)
            and all(os.environ.get(name) for name in ("TWILIO_AUTH_TOKEN", "EMPATHRA_TEST_CALLER",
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
        call = db.execute("SELECT intent FROM phone_calls WHERE call_sid = ? AND connected = 1",
                          (call_sid,)).fetchone()
        if not call or call["intent"] not in {"new_client", "reschedule"}:
            return "unavailable"
        prior = db.execute("SELECT status FROM phone_texts WHERE call_sid = ?", (call_sid,)).fetchone()
        if prior:
            return prior["status"]
        db.execute("INSERT INTO phone_texts VALUES (?, ?, ?, 'sending')",
                   (call_sid, hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + 1800))
    origin = urlsplit(os.environ["EMPATHRA_TWILIO_VOICE_URL"])
    link = f"https://{origin.netloc}/handoff/{token}"
    data = {"From": os.environ["EMPATHRA_TWILIO_NUMBER"], "To": os.environ["EMPATHRA_TEST_CALLER"],
            "Body": f"Empathra demo: Continue your request in your browser: {link}"}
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
            playback["mark"] = None
            playback["speaking"] = False
        if packet["event"] == "media" and not playback["speaking"]:
            await voice.send_json({"type": "input_audio_buffer.append", "audio": packet["media"]["payload"]})


async def forward_emma(client, phone, voice, stream_sid, call_sid, playback):
    pending = {}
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
                pending[event["call_id"]] = {"recorded": record_request(call_sid, arguments.get("intent"))}
            elif event.get("name") == TEXT_TOOL["name"]:
                status = await send_demo_link(client, call_sid, arguments.get("consent"))
                pending[event["call_id"]] = {"status": "unknown" if status == "sending" else status}
        elif kind == "response.done":
            if playback["needs_mark"]:
                playback["needs_mark"] = False
                playback["mark"] = secrets.token_hex(8)
                await phone.send_json({"event": "mark", "streamSid": stream_sid,
                                       "mark": {"name": playback["mark"]}})
            if pending:
                for tool_call, result in pending.items():
                    await voice.send_json({"type": "conversation.item.create", "item": {
                        "type": "function_call_output", "call_id": tool_call, "output": json.dumps(result)}})
                pending.clear()
                await voice.send_json({"type": "response.create"})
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
            "tools": [TOOL, TEXT_TOOL] if texting else [TOOL], "max_output_tokens": 400,
        }})
        await voice.send_json({"type": "response.create", "response": {
            "instructions": f"Say only this greeting aloud: {json.dumps(greeting)}",
            "tool_choice": "none",
        }})
        playback = {"mark": None, "speaking": False, "needs_mark": False}
        tasks = [asyncio.create_task(forward_caller(phone, voice, playback)),
                 asyncio.create_task(forward_emma(client, phone, voice, start["streamSid"],
                                                  start["callSid"], playback))]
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
            forwarded = {name: response.headers[name] for name in (
                "Content-Type", "Cache-Control", "Referrer-Policy", "Content-Security-Policy",
                "Set-Cookie", "Location") if name in response.headers}
            return web.Response(status=response.status, headers=forwarded, body=await response.read())

    async def close_alpha(app):
        await asyncio.to_thread(alpha.shutdown)
        alpha.server_close()

    app = web.Application(client_max_size=16 * 1024)
    app.cleanup_ctx.append(resources)
    app.on_cleanup.append(close_alpha)
    app.router.add_get("/twilio/media", media, allow_head=False)
    app.router.add_route("*", "/{path:.*}", proxy)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    web.run_app(create_app(), host=os.environ.get("EMPATHRA_HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")), access_log=None)
