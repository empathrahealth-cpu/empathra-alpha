"""Render entry point for the existing demo UI and Emma's live call audio."""
import asyncio
import json
import logging
import os
import threading
import time

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, WSMsgType, web

from app import Handler, PHONE_INTENTS, ThreadingHTTPServer, database, initialize

LOG = logging.getLogger("empathra.emma")
REALTIME_URL = "wss://api.openai.com/v1/realtime"
INSTRUCTIONS = (
    "You are Emma, the automated intake assistant for fictional Willow Creek Therapy. "
    "Speak with warmth, grounded confidence, and an unhurried cadence. Pause briefly before a question. Start by identifying yourself as automated and saying this is a demo "
    "and the caller should use fictional details only. Ask how you can help, one question at a time. "
    "When a caller sounds unsure, acknowledge what they said in one plain sentence, then ask one clear question. Confirm whether they want new-client intake, rescheduling, "
    "or staff follow-up. Once confirmed, use record_demo_request with only that fixed intent. "
    "Only say it was recorded if the tool confirms success. No appointments or texts are sent in this call. "
    "Do not ask for names, contact information, medical information or insurance. "
    "Do not provide clinical advice or claim a person will contact them. If someone describes immediate "
    "danger, explain that this demo cannot provide emergency assistance and advise contacting local emergency services."
)
TOOL = {
    "type": "function", "name": "record_demo_request",
    "description": "Record one confirmed fictional request in the practice queue.",
    "parameters": {"type": "object", "properties": {"intent": {"type": "string", "enum": list(PHONE_INTENTS)}},
                   "required": ["intent"], "additionalProperties": False},
}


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


async def forward_caller(phone, voice):
    async for message in phone:
        if message.type != WSMsgType.TEXT:
            continue
        packet = json.loads(message.data)
        if packet["event"] == "stop":
            return
        if packet["event"] == "media":
            await voice.send_json({"type": "input_audio_buffer.append", "audio": packet["media"]["payload"]})


async def forward_emma(phone, voice, stream_sid, call_sid):
    pending = {}
    async for message in voice:
        if message.type != WSMsgType.TEXT:
            continue
        event = json.loads(message.data)
        kind = event["type"]
        if kind == "response.output_audio.delta":
            await phone.send_json({"event": "media", "streamSid": stream_sid,
                                   "media": {"payload": event["delta"]}})
        elif kind == "input_audio_buffer.speech_started":
            await phone.send_json({"event": "clear", "streamSid": stream_sid})
        elif kind == "response.function_call_arguments.done" and event.get("name") == TOOL["name"]:
            try:
                intent = json.loads(event["arguments"]).get("intent")
            except (ValueError, AttributeError):
                intent = None
            pending[event["call_id"]] = {"recorded": record_request(call_sid, intent)}
        elif kind == "response.done" and pending:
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
    async with client.ws_connect(REALTIME_URL, params={"model": model},
                                 headers={"Authorization": f"Bearer {key}"}) as voice:
        await voice.send_json({"type": "session.update", "session": {
            "type": "realtime", "instructions": INSTRUCTIONS, "output_modalities": ["audio"],
            "audio": {"input": {"format": {"type": "audio/pcmu"},
                                "turn_detection": {"type": "server_vad", "interrupt_response": True}},
                      "output": {"format": {"type": "audio/pcmu"}, "voice": "marin", "speed": 0.88}},
            "tools": [TOOL], "max_output_tokens": 220,
        }})
        await voice.send_json({"type": "response.create"})
        tasks = [asyncio.create_task(forward_caller(phone, voice)),
                 asyncio.create_task(forward_emma(phone, voice, start["streamSid"], start["callSid"]))]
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
