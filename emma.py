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

from practice_brand import practice_name

LOG = logging.getLogger("empathra.emma")
REALTIME_URL = "wss://api.openai.com/v1/realtime"
SCHEDULING_QUESTION = "Would you like to find a counselor, change an appointment, or reach the practice?"
EMERGENCY_REPLY = "This demo cannot provide emergency assistance. If you're in immediate danger, please call local emergency services."


def greeting():
    return (f"Hi, thanks for calling {practice_name()}. I'm Emma, the automated scheduling assistant. "
            "We use automated scheduling so you can review your options privately and decide what to share, "
            "at your own pace. For this demo, please keep personal and health details off the call. "
            f"{SCHEDULING_QUESTION}")


def text_question():
    return (f"Would you like one text from {practice_name()} at the number you called from? "
            "Message and data rates may apply.")


def scheduling_reply(intent, recorded, texting):
    if not recorded:
        return "I couldn't open that option right now. Thank you for calling."
    if intent == "staff":
        return "I've noted that you'd like to reach the practice. Thank you for calling."
    if not texting:
        return "I can't send a scheduling link on this call. Thank you for calling."
    introduction = (
        "New clients can review available counselors, their specialties, and the payment options they accept. "
        "I can text you a link so you can schedule at your convenience."
        if intent == "new_client" else
        "I can text you a link so you can review options to change your appointment."
    )
    return f"{introduction} {text_question()}"


def text_result_reply(status):
    if status == "queued":
        return f"Look for a text from {practice_name()}. Tap the link whenever you're ready. Thanks for calling."
    if status == "unknown":
        return "I couldn't confirm that the text was sent. Thanks for calling."
    return "I couldn't send the text. Thanks for calling."


async def speak_script(voice, script):
    await voice.send_json({"type": "response.create", "response": {
        "conversation": "none", "output_modalities": ["audio"],
        "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": script}]}],
        "instructions": ("Read the supplied script verbatim in one warm, continuous turn. Use natural phrasing "
                         "and complete every sentence before listening. Speak only the supplied words."),
        "tool_choice": "none", "max_output_tokens": 1000,
    }})


async def classify_reply(voice, item_id, prompt):
    choices = list(PHONE_INTENTS) if prompt == "scheduling" else ["yes", "no"]
    choices += ["unclear", "noise", "personal", "emergency"]
    task = ("Classify a clear request to find a counselor as new_client, to move an appointment as "
            "reschedule, or to reach a person at the practice as staff."
            if prompt == "scheduling" else
            "Classify as yes only if the speaker explicitly agrees to receive one text in response "
            "to the text offer. Classify a refusal as no.")
    await voice.send_json({"type": "response.create", "response": {
        "conversation": "none", "input": [{"type": "item_reference", "id": item_id}],
        "output_modalities": ["text"], "max_output_tokens": 120,
        "instructions": (f"{task} Classify immediate danger as emergency. Silence or background "
                         "sounds are noise. If they share personal or health details without a clear "
                         "answer, use personal. Otherwise use unclear. Return a category only via the "
                         "tool. Do not repeat or summarize any details."),
        "tools": [{
            "type": "function", "name": "classify_reply", "description": "Classify only the latest answer.",
            "parameters": {"type": "object", "properties": {"answer": {"type": "string", "enum": choices}},
                           "required": ["answer"], "additionalProperties": False},
        }],
        "tool_choice": "required",
    }})


def classified_answer(event):
    response = event.get("response", {})
    if response.get("status") == "completed":
        for item in response.get("output", ()):
            if item.get("type") == "function_call" and item.get("name") == "classify_reply":
                try:
                    answer = json.loads(item.get("arguments", "")).get("answer")
                    if isinstance(answer, str):
                        return answer
                except (ValueError, AttributeError, TypeError):
                    break
    return "unclear"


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
        if packet["event"] == "mark" and playback["mark"] and packet.get("mark", {}).get("name") == playback["mark"]:
            playback["mark"] = None
            if playback["prompt"] is None:
                return
            playback["listening"] = True
        elif packet["event"] == "media" and playback["listening"]:
            await voice.send_json({"type": "input_audio_buffer.append", "audio": packet["media"]["payload"]})


async def forward_emma(client, phone, voice, stream_sid, call_sid, playback, texting):
    classifying = False
    audio_sent = False
    usage_recorded = False
    repeated = False
    async for message in voice:
        if message.type != WSMsgType.TEXT:
            continue
        event = json.loads(message.data)
        kind = event["type"]
        if kind == "input_audio_buffer.committed" and playback["listening"]:
            playback["listening"] = False
            classifying = True
            await voice.send_json({"type": "input_audio_buffer.clear"})
            await classify_reply(voice, event["item_id"], playback["prompt"])
        elif kind == "response.output_audio.delta" and not classifying:
            audio_sent = True
            await phone.send_json({"event": "media", "streamSid": stream_sid,
                                   "media": {"payload": event["delta"]}})
            if not usage_recorded:
                with database() as db:
                    db.execute("INSERT OR IGNORE INTO call_usage VALUES (?, ?)", (call_sid, int(time.time())))
                usage_recorded = True
        elif kind == "response.done":
            if not classifying:
                if not audio_sent:
                    LOG.warning("Emma's scripted turn produced no audio")
                    return
                audio_sent = False
                playback["mark"] = secrets.token_hex(8)
                await phone.send_json({"event": "mark", "streamSid": stream_sid,
                                       "mark": {"name": playback["mark"]}})
                continue
            classifying = False
            prompt = playback["prompt"]
            answer = classified_answer(event)
            next_prompt = None
            if answer == "noise":
                playback["listening"] = True
                continue
            if answer == "emergency":
                reply = EMERGENCY_REPLY
            elif prompt == "scheduling" and answer in PHONE_INTENTS:
                recorded = record_request(call_sid, answer)
                reply = scheduling_reply(answer, recorded, texting)
                if recorded and texting and answer in {"new_client", "reschedule"}:
                    next_prompt = "text"
                    repeated = False
            elif prompt == "text" and answer in {"yes", "no"}:
                if answer == "yes":
                    status = await send_demo_link(client, call_sid, True)
                    reply = text_result_reply("unknown" if status == "sending" else status)
                else:
                    reply = "Okay, I won't send a text. Thanks for calling."
            elif not repeated:
                reply = SCHEDULING_QUESTION if prompt == "scheduling" else text_question()
                if answer == "personal":
                    reply = f"You can keep those details private. {reply}"
                next_prompt = prompt
                repeated = True
            else:
                reply = "I'll leave it there for now. Thanks for calling."
            playback["prompt"] = next_prompt
            await speak_script(voice, reply)
        elif kind == "error":
            LOG.warning("Realtime error code: %s", event.get("error", {}).get("code"))
            return


async def connect_voice(client, phone, start):
    model = os.environ.get("EMPATHRA_VOICE_MODEL", "gpt-realtime-mini")
    key = os.environ["OPENAI_API_KEY"]
    texting = bool(sms_config())
    async with client.ws_connect(REALTIME_URL, params={"model": model},
                                 headers={"Authorization": f"Bearer {key}"}) as voice:
        await voice.send_json({"type": "session.update", "session": {
            "type": "realtime", "output_modalities": ["audio"],
            "audio": {"input": {"format": {"type": "audio/pcmu"},
                                "noise_reduction": {"type": "near_field"},
                                "turn_detection": {"type": "server_vad", "threshold": 0.65,
                                                   "interrupt_response": False, "create_response": False,
                                                   "silence_duration_ms": 850}},
                      "output": {"format": {"type": "audio/pcmu"}, "voice": "marin", "speed": 0.96}},
        }})
        playback = {"mark": None, "listening": False, "prompt": "scheduling"}
        await speak_script(voice, greeting())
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
