# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Outside sources for inbound webhooks: how a hook reads a source's data, checks who sent it, and fetches from
it. intake_hooks.py turns each record into a work item; intake_pull.py pulls records on a schedule.

Every source goes through the same three steps, so one more source is an adapter here, not a new feature:

1. Records. A push (a delivery to the hook's address) or a pull (a fetch from the source) gives records: JSON
   objects, each one work item. The JSON adapter takes the body as one record, or the list at records_path.
   The Notion adapter makes a Notion page plain (notion_record): {"id", "url", "created_time",
   "last_edited_time", "props": {"<property name>": <its value as text, a number, a list, true or false>}}, so a
   mapping says {props.Employee} rather than Notion's {properties.Employee.people.0.person.email}.
2. Who sent it. The bearer secret (intake_hooks.secret_of), or a signature of the body with a key the hook
   keeps encrypted (Notion's X-Notion-Signature, GitHub's X-Hub-Signature-256, …): signature_ok.
3. Fetching. A pull, and a Notion event (which names a page but does not carry it), fetch with the hook's
   credentials, kept encrypted, through Plane's SSRF-safe pinned_fetch: an address inside the network is
   refused unless the operator allows it (WEBHOOK_ALLOWED_IPS, WEBHOOK_ALLOWED_HOSTS), as for Plane's webhooks.

Nothing here writes a work item.
"""

import base64
import hashlib
import hmac
import json
import re
from urllib.parse import urlencode, urlsplit

from django.conf import settings

from .plane import decrypt_data, encrypt_data, pinned_fetch
from .work_tasks import invalid

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
NOTION_SIGNATURE = {"header": "X-Notion-Signature", "prefix": "sha256=", "encoding": "hex"}
# Notion's page events a hook acts on; others (deleted, locked, comments, …) are taken and ignored.
NOTION_EVENTS = ("page.created", "page.properties_updated", "page.content_updated", "page.moved", "page.undeleted")

PULL_EVERY_MIN, PULL_EVERY_DEFAULT, PULL_EVERY_MAX = 5, 15, 24 * 60  # minutes between pulls
MAX_PAGES = 10  # pages a pull reads from the source at most; the next pull goes on from there
PAGE_SIZE = 100
FETCH_TIMEOUT = 20  # seconds
MAX_RESPONSE = 5 * 1024 * 1024  # bytes a source may answer with
HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,100}$")
PATH = re.compile(r"^[^{}\s]{1,200}$")
MATCH_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
NOTION_ID = re.compile(r"[0-9a-fA-F]{32}")


class Ignored(Exception):
    """A push the hook takes without acting on it: answered 200 and logged as ignored."""

    def __init__(self, reason, code="ignored"):
        super().__init__(reason)
        self.reason, self.code = reason, code


class Verification(Exception):
    """Notion's verification request for a new subscription: its token is kept for an admin to copy."""

    def __init__(self, token):
        super().__init__("verification")
        self.token = token


class SourceError(Exception):
    """The source could not be read: unreachable, refused the credentials, answered something else than JSON."""


# ---- secrets, kept encrypted ------------------------------------------------------------------------
def sealed(value):
    """Encrypted with Plane's own key (SECRET_KEY), as Plane keeps its instance secrets."""
    return encrypt_data(json.dumps(value)) or None


def unsealed(text):
    if not text:
        return None
    plain = decrypt_data(text)
    try:
        return json.loads(plain) if plain else None
    except ValueError:
        return None


def credentials_of(hook):
    return unsealed(hook.credentials) or {}


def signing_key_of(hook):
    key = unsealed(hook.signing_key)
    return key if isinstance(key, str) and key else None


# ---- what an admin sets -----------------------------------------------------------------------------
def a_path(where, value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not PATH.match(value.strip()):
        raise invalid(where, f"{where}: a dotted path in the source's JSON, such as results or data.items.")
    return value.strip()


def clean_match_key(value):
    if value in (None, ""):
        return None
    text = str(value).strip().lower()
    if not MATCH_KEY.match(text):
        raise invalid(
            "match_key",
            "Match key: up to 64 lowercase letters, digits, - and _, such as timeclock. Hooks of the project with "
            "the same match key find each other's work items by external id.",
        )
    return text


def clean_signature(adapter, raw):
    """{} (the bearer secret), or {"header", "prefix", "encoding"}. A Notion hook is always signed as Notion signs."""
    if adapter == "notion":
        return dict(NOTION_SIGNATURE)
    if raw in (None, {}, ""):
        return {}
    if not isinstance(raw, dict):
        raise invalid(
            "signature", 'Signature: an object, such as {"header": "X-Hub-Signature-256", "prefix": "sha256="}.'
        )
    header = str(raw.get("header") or "").strip()
    if not HEADER_NAME.match(header):
        raise invalid("signature", "Signature: name the header the sender puts its signature in.")
    prefix = str(raw.get("prefix") or "")
    if len(prefix) > 20:
        raise invalid("signature", "Signature: the prefix is at most 20 characters, such as sha256=.")
    encoding = str(raw.get("encoding") or "hex").lower()
    if encoding not in ("hex", "base64"):
        raise invalid("signature", "Signature: the encoding is hex or base64.")
    return {"header": header, "prefix": prefix, "encoding": encoding}


def clean_credentials(adapter, raw):
    """What the hook sends when it fetches: Notion's integration token, or one header for any JSON API."""
    if not isinstance(raw, dict):
        raise invalid("credentials", "Credentials: an object.")
    if adapter == "notion":
        token = str(raw.get("token") or "").strip()
        if not token or len(token) > 500:
            raise invalid("credentials", 'Credentials: the Notion integration\'s token, as {"token": "…"}.')
        return {"token": token}
    header = str(raw.get("header") or "Authorization").strip()
    value = str(raw.get("value") or "").strip()
    if not HEADER_NAME.match(header) or not value or len(value) > 2000:
        raise invalid(
            "credentials",
            'Credentials: the header the source wants, such as {"header": "Authorization", "value": "Bearer …"}.',
        )
    return {"header": header, "value": value}


def a_url(value):
    text = str(value or "").strip()
    parts = urlsplit(text)
    if parts.scheme not in ("https", "http") or not parts.hostname or len(text) > 2000:
        raise invalid("pull", "Pull: the source's address, starting https://.")
    return text


def notion_id(value, what):
    """A Notion id from an id or a link to the page or database: its 32 hex digits, dashed as Notion writes it."""
    found = NOTION_ID.search(str(value or "").replace("-", ""))
    if not found:
        raise invalid("pull", f"{what}: the Notion database's id, or a link to it.")
    raw = found.group(0).lower()
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def clean_pull(adapter, raw):
    """{} (no pulling), or what a pull reads. Notion: {"database_id", "every_minutes", "enabled"}. Any JSON API:
    {"url", "method", "body", "records_path", "cursor_path", "cursor_param", "every_minutes", "enabled"}; the url
    and body may hold {$since}, the time the last pull that went through began."""
    if raw in (None, {}, ""):
        return {}
    if not isinstance(raw, dict):
        raise invalid("pull", "Pull: an object, or {} for none.")
    try:
        every = int(raw.get("every_minutes") or PULL_EVERY_DEFAULT)
    except (TypeError, ValueError):
        every = 0
    if not PULL_EVERY_MIN <= every <= PULL_EVERY_MAX:
        raise invalid("pull", f"Pull: every {PULL_EVERY_MIN} to {PULL_EVERY_MAX} minutes.")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise invalid("pull", "Pull: enabled is true or false.")
    if adapter == "notion":
        return {"database_id": notion_id(raw.get("database_id"), "Pull"), "every_minutes": every, "enabled": enabled}
    method = str(raw.get("method") or "GET").upper()
    if method not in ("GET", "POST"):
        raise invalid("pull", "Pull: the method is GET or POST.")
    body = raw.get("body")
    if body is not None and not isinstance(body, dict):
        raise invalid("pull", "Pull: the body is a JSON object, sent with POST.")
    return {
        "url": a_url(raw.get("url")),
        "method": method,
        "body": body if method == "POST" else None,
        "records_path": a_path("Pull: records_path", raw.get("records_path")),
        "cursor_path": a_path("Pull: cursor_path", raw.get("cursor_path")),
        "cursor_param": a_path("Pull: cursor_param", raw.get("cursor_param")),
        "every_minutes": every,
        "enabled": enabled,
    }


# ---- who sent it ------------------------------------------------------------------------------------
def signed(hook):
    return bool(hook.signature) or hook.adapter == "notion"


def signature_ok(hook, raw, headers):
    """Whether the delivery carries a valid signature of its body, made with the hook's signing key."""
    scheme = hook.signature or NOTION_SIGNATURE
    key = signing_key_of(hook)
    given = (headers.get(scheme["header"]) or "").strip()
    prefix = scheme.get("prefix") or ""
    if not key or not given or (prefix and not given.startswith(prefix)):
        return False
    digest = hmac.new(key.encode("utf-8"), raw, hashlib.sha256).digest()
    wanted = base64.b64encode(digest).decode() if scheme.get("encoding") == "base64" else digest.hex()
    return hmac.compare_digest(given[len(prefix) :].strip(), wanted)


def notion_verification(hook, payload):
    """The token of Notion's verification request, when this is one: a body of verification_token alone."""
    if hook.adapter != "notion" or not isinstance(payload, dict) or set(payload) != {"verification_token"}:
        return None
    token = payload.get("verification_token")
    return token if isinstance(token, str) and token else None


# ---- reading records --------------------------------------------------------------------------------
def lookup(payload, path):
    """The value at a dotted path (results, data.0.items), or None."""
    value = payload
    for part in path.strip().split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and re.fullmatch(r"-?\d+", part) and -len(value) <= int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def records_at(payload, path, where):
    if not path:
        return [payload]
    found = lookup(payload, path)
    if not isinstance(found, list):
        raise SourceError(f'{where}: there is no list at "{path}" in what the source sent.')
    return [item for item in found if isinstance(item, dict)]


def plain_text(parts):
    return "".join(part.get("plain_text", "") for part in parts or [] if isinstance(part, dict))


def notion_value(prop):
    """A Notion property's value made plain: text, a number, true or false, a list, or {"start", "end"} for a
    date. People are their email addresses, so a mapping can name them as assignees."""
    kind = prop.get("type")
    value = prop.get(kind)
    if kind in ("title", "rich_text"):
        return plain_text(value)
    if kind in ("number", "checkbox", "url", "email", "phone_number", "created_time", "last_edited_time"):
        return value
    if kind in ("select", "status"):
        return value.get("name") if value else None
    if kind == "multi_select":
        return [option.get("name") for option in value or []]
    if kind == "date":
        return {"start": value.get("start"), "end": value.get("end")} if value else None
    if kind in ("people", "created_by", "last_edited_by"):
        people = value if isinstance(value, list) else [value] if value else []
        return [p.get("person", {}).get("email") or p.get("name") or p.get("id") for p in people]
    if kind == "relation":
        return [item.get("id") for item in value or []]
    if kind == "formula" and value:
        inner = value.get(value.get("type"))
        return {"start": inner.get("start"), "end": inner.get("end")} if isinstance(inner, dict) else inner
    if kind == "rollup" and value:
        inner = value.get(value.get("type"))
        if isinstance(inner, list):
            return [notion_value(item) for item in inner if isinstance(item, dict)]
        return inner
    if kind == "unique_id" and value:
        return f"{value['prefix']}-{value['number']}" if value.get("prefix") else value.get("number")
    if kind == "files":
        return [item.get("name") for item in value or []]
    return value


def notion_record(page):
    """A Notion page as one record: its own facts and its properties made plain (props), by name."""
    parent = page.get("parent") or {}
    return {
        "id": page.get("id"),
        "url": page.get("url"),
        "created_time": page.get("created_time"),
        "last_edited_time": page.get("last_edited_time"),
        "archived": bool(page.get("archived") or page.get("in_trash")),
        "database_id": parent.get("database_id"),
        "props": {name: notion_value(prop) for name, prop in (page.get("properties") or {}).items()},
    }


# ---- fetching ---------------------------------------------------------------------------------------
def fetch_json(method, url, headers, body=None):
    """The source's answer as JSON, through Plane's SSRF-safe fetch. Raises SourceError with the reason."""
    host = urlsplit(url).hostname or url
    try:
        response = pinned_fetch(
            method,
            url,
            allowed_ips=getattr(settings, "WEBHOOK_ALLOWED_IPS", None),
            allowed_hosts=getattr(settings, "WEBHOOK_ALLOWED_HOSTS", None),
            headers={"Accept": "application/json", **headers},
            timeout=FETCH_TIMEOUT,
            json=body,
        )
    except ValueError as problem:  # an address inside the network, or not an address
        raise SourceError(f"{host} cannot be reached from here: {problem}.") from None
    except Exception as problem:  # requests' network errors
        raise SourceError(f"{host} did not answer: {type(problem).__name__}.") from None
    if len(response.content or b"") > MAX_RESPONSE:
        raise SourceError(f"{host} answered with more than {MAX_RESPONSE // (1024 * 1024)} MB.")
    if response.status_code in (401, 403):
        raise SourceError(
            f"{host} refused the hook's credentials ({response.status_code}): check them, and what they may read."
        )
    if response.status_code == 404:
        raise SourceError(f"{host} has nothing at that address (404), or the credentials may not read it.")
    if response.status_code >= 400:
        raise SourceError(f"{host} answered {response.status_code}: {response.text[:300]}")
    try:
        return response.json()
    except ValueError:
        raise SourceError(f"{host} did not answer with JSON.") from None


def notion_headers(hook):
    token = credentials_of(hook).get("token")
    if not token:
        raise SourceError("The hook has no Notion token: an admin of the project adds the integration's token.")
    return {"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION}


def notion_page(hook, page_id):
    return fetch_json("GET", f"{NOTION_API}/pages/{page_id}", notion_headers(hook))


def same_id(a, b):
    return bool(a and b) and str(a).replace("-", "").lower() == str(b).replace("-", "").lower()


def push_records(hook, payload):
    """The records a delivery carries. Raises Verification, Ignored or SourceError."""
    if hook.adapter == "notion":
        token = notion_verification(hook, payload)
        if token:
            raise Verification(token)
        if isinstance(payload.get("results"), list):  # a database query's answer, posted as it came
            return [notion_record(page) for page in payload["results"] if isinstance(page, dict)]
        event, entity = payload.get("type"), payload.get("entity") or {}
        if entity.get("type") != "page" or not entity.get("id"):
            raise Ignored(f'Notion\'s "{event or "unknown"}" event is not about a page: nothing to do.')
        if event not in NOTION_EVENTS:
            raise Ignored(f'Notion\'s "{event}" event: the hook acts on {", ".join(NOTION_EVENTS)}.')
        record = notion_record(notion_page(hook, entity["id"]))
        database = (hook.pull or {}).get("database_id")
        if database and not same_id(record["database_id"], database):
            raise Ignored("The page is not in the hook's Notion database.", code="other_database")
        if record["archived"]:
            raise Ignored("The page is in Notion's trash.", code="archived")
        return [record]
    return records_at(payload, hook.records_path, "Records")


def with_since(value, since):
    """{$since} in the pull's url or body replaced by the time the last pull that went through began."""
    if isinstance(value, str):
        return value.replace("{$since}", since or "")
    if isinstance(value, dict):
        return {k: with_since(v, since) for k, v in value.items()}
    if isinstance(value, list):
        return [with_since(v, since) for v in value]
    return value


def pull_pages(hook):
    """Yield (records, state) for each page the source gives, at most MAX_PAGES. state is what the next pull
    starts from, once every record before it is handled."""
    pull, state = hook.pull or {}, dict(hook.pull_state or {})
    since = state.get("since")
    if hook.adapter == "notion":
        url = f"{NOTION_API}/databases/{pull['database_id']}/query"
        headers = notion_headers(hook)
        cursor, newest = state.get("cursor"), state.get("since")
        seen = set(state.get("seen") or [])  # pages already handled at exactly `since`
        newest_ids = set(seen) if newest == since else set()
        for _ in range(MAX_PAGES):
            body = {"page_size": PAGE_SIZE, "sorts": [{"timestamp": "last_edited_time", "direction": "ascending"}]}
            if since:
                body["filter"] = {"timestamp": "last_edited_time", "last_edited_time": {"on_or_after": since}}
            if cursor:
                body["start_cursor"] = cursor
            answer = fetch_json("POST", url, headers, body)
            records = [notion_record(page) for page in answer.get("results") or [] if isinstance(page, dict)]
            records = [r for r in records if not (r.get("last_edited_time") == since and r.get("id") in seen)]
            for record in records:
                edited = record.get("last_edited_time") or ""
                if edited > (newest or ""):
                    newest, newest_ids = edited, {record.get("id")}
                elif edited and edited == newest:
                    newest_ids.add(record.get("id"))
            cursor = answer.get("next_cursor") if answer.get("has_more") else None
            # A page boundary keeps the cursor; the end of the list moves since on to the newest edit seen, and
            # remembers the pages edited at that moment, so the next pull does not apply them again.
            if cursor:
                yield records, {"since": since, "cursor": cursor, "seen": sorted(seen)}
            else:
                yield records, {"since": newest, "cursor": None, "seen": sorted(i for i in newest_ids if i)}
            if not cursor:
                return
        return
    creds = credentials_of(hook)
    headers = {creds["header"]: creds["value"]} if creds.get("header") else {}
    cursor = state.get("cursor")
    for _ in range(MAX_PAGES):
        url = with_since(pull["url"], since)
        body = with_since(pull.get("body"), since)
        if cursor and pull.get("cursor_param"):
            if pull["method"] == "POST":
                body = {**(body or {}), pull["cursor_param"]: cursor}
            else:
                url += ("&" if "?" in url else "?") + urlencode({pull["cursor_param"]: cursor})
        answer = fetch_json(pull["method"], url, headers, body)
        records = records_at(answer, pull.get("records_path"), "Pull")
        found = lookup(answer, pull["cursor_path"]) if pull.get("cursor_path") else None
        cursor = str(found) if found not in (None, "", False) else None
        yield records, {"since": since, "cursor": cursor}
        if not cursor:
            return
