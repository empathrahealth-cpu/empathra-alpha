"""NexHealth access for the fictional, unconnected sandbox."""
from io import BytesIO
import json
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://nexhealth.info"
VERSION = "v3.0.0"


class CheckError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())


def auth_error(response, secret):
    try:
        payload = json.loads(response.read(4096))
        error = payload.get("error") or payload.get("description")
    except (ValueError, AttributeError):
        return ""
    if isinstance(error, list):
        error = " ".join(message for message in error if isinstance(message, str))
    if not isinstance(error, str):
        return ""
    text = error.replace(secret, "[redacted]") if secret else error
    text = re.sub(r"[A-Za-z0-9._~+/=-]{20,}", "[redacted]", text)
    return " " + " ".join(text.split())[:240] if text.strip() else ""



def request(method, path, auth, query=None, body=None):
    url = BASE + path + ("?" + urlencode(query, doseq=True) if query else "")
    media_type = "application/vnd.Nexhealth+json;version=2" if path == "/authenticates" else "application/json"
    headers = {"Nex-Api-Version": VERSION, "Authorization": auth, "Accept": media_type,
               "User-Agent": "Empathra-Sandbox-Check/1.0"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(body).encode() if body is not None else None
    try:
        with OPENER.open(Request(url, data, headers, method=method), timeout=20) as response:
            payload = json.load(response)
    except HTTPError as exc:
        with exc:
            detail = auth_error(exc, auth) if path == "/authenticates" else ""
            if exc.code == 403 and not detail:
                server = exc.headers.get("Server", "").lower()
                if "cloudflare" in server:
                    ray = exc.headers.get("CF-Ray", "")
                    detail = " Cloudflare handled the response."
                    if re.fullmatch(r"[a-fA-F0-9]{8,32}-[A-Z]{3}", ray):
                        detail += f" Ray ID: {ray}."
        raise CheckError(f"{method} {path} returned HTTP {exc.code}.{detail}") from None
    except (URLError, TimeoutError, ValueError):
        raise CheckError(f"{method} {path} did not return a readable response.") from None
    if not isinstance(payload, dict) or payload.get("code") is False or "data" not in payload:
        detail = ""
        if path == "/authenticates" and isinstance(payload, dict):
            detail = auth_error(BytesIO(json.dumps(payload).encode()), auth)
        raise CheckError(f"{method} {path} did not return a successful NexHealth result.{detail}")
    return payload["data"]


class Sandbox:
    def __init__(self):
        key = os.environ.get("NEX_API_KEY", "").strip()
        if not key:
            raise CheckError("NexHealth sandbox key is missing.")
        try:
            token = request("POST", "/authenticates", key)["token"]
            self.auth = "Bearer " + token
            demos = [record for record in self.get("/institutions")
                     if record.get("name", "").strip().endswith("Demo Practice")]
            if len(demos) != 1 or len(demos[0].get("locations", [])) != 1:
                raise CheckError("Expected one demo practice with one location.")
            self.scope = {"subdomain": demos[0]["subdomain"], "location_id": demos[0]["locations"][0]["id"]}
            if self.get("/sync_status", {"subdomain": self.scope["subdomain"]}) != []:
                raise CheckError("This feature requires an unconnected sandbox.")
            self.provider = self.get("/providers", {**self.scope, "per_page": 1})[0]["id"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise CheckError("Unexpected NexHealth demo practice data.") from exc

    def get(self, path, query=None):
        return request("GET", path, self.auth, query)

    def openings(self):
        today = datetime.now(UTC)
        groups = self.get("/available_slots", {
            "subdomain": self.scope["subdomain"], "lids[]": [self.scope["location_id"]],
            "pids[]": [self.provider], "start_date": (today + timedelta(days=1)).date().isoformat(),
            "days": 7, "slot_length": 30,
        })
        openings = {}
        for group in groups:
            for slot in group.get("slots", []):
                start = datetime.fromisoformat(slot["time"])
                room = slot.get("operatory_id") or group.get("operatory_id")
                if start.tzinfo and start > today and room and (slot.get("provider_id") or group.get("pid")) == self.provider:
                    openings.setdefault(start.astimezone(UTC).isoformat(), room)
        return dict(sorted(openings.items()))

    def patient(self):
        patients = self.get("/patients", {**self.scope, "per_page": 1})
        if not patients:
            raise CheckError("No fictional patient exists in the sandbox.")
        return patients[0]["id"]

    def create(self, start, room, patient, note):
        end = datetime.fromisoformat(start) + timedelta(minutes=30)
        return request("POST", "/appointments", self.auth, {**self.scope, "notify_patient": "false"}, {
            "appt": {"patient_id": patient, "provider_id": self.provider, "operatory_id": room,
                     "start_time": start, "end_time": end.isoformat(), "note": note}})["appt"]["id"]

    def verify(self, appointment_id, start):
        result = self.get(f"/appointments/{appointment_id}", {"subdomain": self.scope["subdomain"]})
        record = result.get("appt", result)
        return (record["id"] == appointment_id
                and datetime.fromisoformat(record["start_time"]) == datetime.fromisoformat(start))
