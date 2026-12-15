"""A single documented Stedi test fixture. Never sends caller-entered data."""
import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = "https://healthcare.us.stedi.com/2024-04-01/change/medicalnetwork/eligibility/v3"
FIXTURE = {
    "tradingPartnerServiceId": "60054",
    "provider": {"npi": "1999999984"},
    "subscriber": {"firstName": "John", "lastName": "Doe", "memberId": "AETNA9wcSu"},
    "dependents": [{"firstName": "Jordan", "lastName": "Doe", "dateOfBirth": "20010714"}],
    "encounter": {"serviceTypeCodes": ["30"]},
}
LOG = logging.getLogger(__name__)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_aetna():
    key = os.environ.get("STEDI_TEST_API_KEY", "").strip()
    if not key:
        return "unavailable"
    request = Request(URL, data=json.dumps(FIXTURE).encode(), method="POST", headers={
        "Authorization": key, "Content-Type": "application/json", "Accept": "application/json",
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=7) as response:
            result = json.load(response)
    except HTTPError as exc:
        LOG.warning("Stedi sandbox returned HTTP %s", exc.code)
        return "unavailable"
    except (URLError, TimeoutError, ValueError):
        LOG.warning("Stedi sandbox did not return a usable response")
        return "unavailable"
    return outcome(result)


def outcome(result):
    if not isinstance(result, dict) or result.get("errors"):
        return "needs review"
    entries = result.get("planStatus") or []
    if not isinstance(entries, list):
        return "needs review"
    codes = {entry.get("statusCode") for entry in entries if isinstance(entry, dict)}
    if codes == {"1"}:
        return "active"
    if codes == {"6"}:
        return "inactive"
    return "needs review"
