#!/usr/bin/env python3
"""azcaptcha - a dependency-free CLI for the AZcaptcha API (hCaptcha first).

Docs: https://azcaptcha.com/docs
This CLI uses only the Python standard library, so it runs anywhere Python 3.8+ is
installed, without a virtualenv.

Common usage
------------
    export AZCAPTCHA_API_KEY=...        # or put it into scripts/.env

    azcaptcha balance
    azcaptcha hcaptcha --website-url https://x.tld --website-key SITEKEY --wait
    azcaptcha hcaptcha --website-url https://x.tld --website-key SITEKEY \
        --enterprise --rqdata '<blob>' --proxy http://user:pass@1.2.3.4:8080 --wait
    azcaptcha image --file captcha.png --wait
    azcaptcha turnstile --website-url https://x.tld --website-key SITEKEY --wait
    azcaptcha result 123456
    azcaptcha api getQueueStats --param queueId=18
    azcaptcha errors --search KEY

Exit codes
----------
    0  success
    1  generic API error
    2  local usage / configuration error
    3  account / key / IP authorization error
    4  zero balance
    5  task id no longer exists / token expired
    6  bad task parameters / unsupported type / proxy rejected
    7  no idle workers or wait timeout
    8  network or transport error
    9  captcha unsolvable
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
DEFAULT_BASE_URL = "https://azcaptcha.com"
SCRIPT_DIR = Path(__file__).resolve().parent


# --------------------------------------------------------------------------------------
# Static reference data (offline)
# --------------------------------------------------------------------------------------

QUEUES: Dict[int, str] = {
    1: "ImageToTextTask",
    2: "RecaptchaV2Task (with proxy)",
    6: "RecaptchaV2TaskProxyless",
    12: "RecaptchaV3TaskProxyless",
    18: "HCaptchaTaskProxyless",
    21: "TurnstileTaskProxyless",
    22: "FunCaptchaTaskProxyless",
}

ERRORS: Dict[int, Tuple[str, str]] = {
    0: ("OK", "Success."),
    1: ("ERROR_KEY_DOES_NOT_EXIST | ERROR_ZERO_BALANCE | ...",
        "Generic failure; the errorCode string tells you which (see references/errors.md)."),
    2: ("ERROR_NO_SLOT_AVAILABLE", "No workers available right now; retry in a few seconds."),
    10: ("ERROR_ZERO_BALANCE", "Account balance is zero."),
    12: ("ERROR_CAPTCHA_UNSOLVABLE", "The captcha could not be solved. Not charged."),
    14: ("ERROR_BAD_PARAMETERS", "Missing or invalid parameters. Not charged."),
    16: ("ERROR_IMAGE_TYPE_NOT_SUPPORTED", "Image format is not supported. Not charged."),
    17: ("ERROR_TOO_BIG_CAPTCHA_FILESIZE", "Image exceeds the maximum file size. Not charged."),
    20: ("ERROR_TASK_NOT_SUPPORTED", "Task type is not supported. Not charged."),
    21: ("ERROR_IP_NOT_ALLOWED", "This IP is not whitelisted for the key."),
    22: ("ERROR_PROXY_NOT_AUTHORIZED", "The proxy rejected the connection. Not charged."),
    31: ("ERROR_RECAPTCHA_INVALID_SITEKEY", "The reCAPTCHA/hCaptcha sitekey is invalid. Not charged."),
    33: ("ERROR_TOKEN_EXPIRED", "The token expired before it was used. Not charged."),
    55: ("ERROR_TASK_ABSENT", "taskId not found; the task may have expired."),
    99: ("ERROR_TIMEOUT", "The task exceeded the maximum solve time. Not charged."),
}

# AZcaptcha reuses errorId 1 for several different failures (bad key, zero balance,
# missing task, ...), so the errorCode string is authoritative when it is present.
ERROR_CODE_EXIT: Dict[str, int] = {
    "OK": 0,
    "ERROR_KEY_DOES_NOT_EXIST": 3,
    "ERROR_IP_NOT_ALLOWED": 3,
    "ERROR_ZERO_BALANCE": 4,
    "ERROR_TASK_ABSENT": 5,
    "ERROR_TOKEN_EXPIRED": 5,
    "ERROR_BAD_PARAMETERS": 6,
    "ERROR_IMAGE_TYPE_NOT_SUPPORTED": 6,
    "ERROR_TOO_BIG_CAPTCHA_FILESIZE": 6,
    "ERROR_TASK_NOT_SUPPORTED": 6,
    "ERROR_PROXY_NOT_AUTHORIZED": 6,
    "ERROR_RECAPTCHA_INVALID_SITEKEY": 6,
    "ERROR_NO_SLOT_AVAILABLE": 7,
    "ERROR_TIMEOUT": 7,
    "ERROR_CAPTCHA_UNSOLVABLE": 9,
}

EXIT_CODES: Dict[int, int] = {
    0: 0,
    1: 3,
    2: 7,
    10: 4,
    12: 9,
    14: 6,
    16: 6,
    17: 6,
    20: 6,
    21: 3,
    22: 6,
    31: 6,
    33: 5,
    55: 5,
    99: 7,
}

# task type -> (description, required/optional fields, solution fields)
TASK_TYPES: List[Tuple[str, str, str, str]] = [
    ("ImageToTextTask", "image -> text", "body", "text"),
    ("RecaptchaV2GridTask", "reCAPTCHA-style image grid -> cell indices",
     "body, textinstructions (+rows, columns)", "coordinates/grid"),
    ("NoCaptchaTaskProxyless", "reCAPTCHA v2, proxyless",
     "websiteURL, websiteKey (+isInvisible)", "gRecaptchaResponse"),
    ("RecaptchaV2Task", "reCAPTCHA v2 through your proxy",
     "websiteURL, websiteKey, proxyType, proxyAddress, proxyPort (+proxyLogin, proxyPassword)",
     "gRecaptchaResponse"),
    ("RecaptchaV2EnterpriseTaskProxyless", "reCAPTCHA v2 Enterprise, proxyless",
     "websiteURL, websiteKey (+enterprisePayload.s, enterprisePayload.rqdata)", "gRecaptchaResponse"),
    ("RecaptchaV2EnterpriseTask", "reCAPTCHA v2 Enterprise through your proxy",
     "websiteURL, websiteKey, proxyType, proxyAddress, proxyPort", "gRecaptchaResponse"),
    ("RecaptchaV3TaskProxyless", "reCAPTCHA v3, proxyless",
     "websiteURL, websiteKey, minScore, pageAction", "gRecaptchaResponse"),
    ("RecaptchaV3Task", "reCAPTCHA v3 through your proxy",
     "websiteURL, websiteKey, minScore, pageAction, proxyType, proxyAddress, proxyPort",
     "gRecaptchaResponse"),
    ("RecaptchaV3EnterpriseTaskProxyless", "reCAPTCHA v3 Enterprise, proxyless",
     "websiteURL, websiteKey, minScore, pageAction (+enterprisePayload)", "gRecaptchaResponse"),
    ("RecaptchaV3EnterpriseTask", "reCAPTCHA v3 Enterprise through your proxy",
     "websiteURL, websiteKey, minScore, pageAction, proxyType, proxyAddress, proxyPort",
     "gRecaptchaResponse"),
    ("HCaptchaTaskProxyless", "hCaptcha, proxyless",
     "websiteURL, websiteKey (+isEnterprise, enterprisePayload.rqdata, userAgent)",
     "gRecaptchaResponse"),
    ("HCaptchaTask", "hCaptcha through your proxy (token is minted from your IP)",
     "websiteURL, websiteKey, proxyType, proxyAddress, proxyPort (+proxyLogin, proxyPassword)",
     "gRecaptchaResponse"),
    ("TurnstileTaskProxyless", "Cloudflare Turnstile, proxyless", "websiteURL, websiteKey", "token"),
    ("TurnstileTask", "Cloudflare Turnstile through your proxy",
     "websiteURL, websiteKey, proxyType, proxyAddress, proxyPort", "token"),
    ("FriendlyCaptchaTaskProxyless", "FriendlyCaptcha, proxyless",
     "websiteURL, websiteKey (+version)", "token"),
    ("MtCaptchaTaskProxyless", "MTCaptcha, proxyless", "websiteURL, websiteKey", "token"),
    ("AltchaTask", "ALTCHA proof-of-work, fetched through your proxy",
     "websiteURL, challengeURL (+proxy fields)", "token"),
    ("AltchaTaskProxyless", "ALTCHA proof-of-work, challenge JSON inline",
     "websiteURL, challengeJSON", "token"),
    ("PowCaptchaTask", "powCAPTCHA / Filecrypt PoW",
     "websiteURL (+websiteKey app_id, backend_url, context)", "token"),
    ("FilecryptPowTask", "Filecrypt PoW (proxy required)",
     "websiteURL, proxyType, proxyAddress, proxyPort", "token"),
    ("CloudflareChallengeTaskProxyless", "Cloudflare 'Just a moment' -> cf_clearance, proxyless",
     "websiteURL", "cookies, userAgent"),
    ("CloudflareChallengeTask", "Cloudflare 'Just a moment' through your proxy",
     "websiteURL, proxyType, proxyAddress, proxyPort", "cookies, userAgent"),
    ("AwsWafTaskProxyless", "Amazon WAF, proxyless", "websiteURL", "token/cookies"),
    ("AwsWafTask", "Amazon WAF through your proxy",
     "websiteURL, proxyType, proxyAddress, proxyPort", "token/cookies"),
]


# --------------------------------------------------------------------------------------
# Paths and configuration
# --------------------------------------------------------------------------------------


def _is_checkout() -> bool:
    """True when running from a cloned repo or the agent-skill folder."""
    parent = SCRIPT_DIR.parent
    return (parent / "SKILL.md").is_file() or (parent / "pyproject.toml").is_file()


def default_env_path() -> Path:
    override = os.environ.get("AZCAPTCHA_ENV_FILE")
    if override:
        return Path(override)
    local = SCRIPT_DIR / ".env"
    if local.is_file() or _is_checkout():
        return local
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "azcaptcha" / ".env"
    return Path.home() / ".config" / "azcaptcha" / ".env"


# --------------------------------------------------------------------------------------
# Errors and small helpers
# --------------------------------------------------------------------------------------


class CliError(Exception):
    """A local configuration / usage error (exit code 2)."""


class TransportError(CliError):
    """A network/transport failure (exit code 8)."""


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


def load_env_file(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def resolve_setting(args: argparse.Namespace, arg_name: str, env_name: str) -> Optional[str]:
    from_args = getattr(args, arg_name, None)
    if from_args:
        return from_args
    if os.environ.get(env_name):
        return os.environ[env_name]
    env_values = getattr(args, "_env_values", {}) or {}
    if env_values.get(env_name):
        return env_values[env_name]
    return None


def coerce(value: str) -> Any:
    """Best-effort JSON coercion used by generic --param/--task-json options."""
    lowered = value.strip()
    if lowered == "":
        return ""
    try:
        return json.loads(lowered)
    except ValueError:
        return value


def parse_kv(pairs: Optional[List[str]], as_json: bool = True) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for item in pairs or []:
        if "=" not in item:
            raise CliError(f"Expected key=value, got: {item!r}")
        key, _, value = item.partition("=")
        key = key.strip()
        result[key] = coerce(value) if as_json else value
    return result


def parse_object(value: Optional[str]) -> Optional[Dict[str, Any]]:
    """Accept either a JSON object string or a single k=v pair."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if text.startswith("{"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise CliError("Expected a JSON object.")
        return parsed
    return parse_kv([text])


def encode_image_body(args: argparse.Namespace) -> str:
    if getattr(args, "body_base64", None):
        raw = args.body_base64.strip()
    elif getattr(args, "file", None):
        if args.file == "-":
            data = sys.stdin.buffer.read()
        else:
            path = Path(args.file)
            if not path.is_file():
                raise CliError(f"Image file not found: {path}")
            data = path.read_bytes()
        raw = base64.b64encode(data).decode("ascii")
    else:
        raise CliError("Provide --file PATH (or --body-base64).")
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    return re.sub(r"\s+", "", raw)


def encode_image_file(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    if path == "-":
        data = sys.stdin.buffer.read()
    else:
        p = Path(path)
        if not p.is_file():
            raise CliError(f"File not found: {p}")
        data = p.read_bytes()
    return base64.b64encode(data).decode("ascii")


# --------------------------------------------------------------------------------------
# HTTP client
# --------------------------------------------------------------------------------------


class ApiClient:
    """Talks to the AZcaptcha JSON API (V2) and, for a few legacy actions, to in.php (V1)."""

    def __init__(self, api_key: str, base_url: str, timeout: float, verbose: bool):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.verbose = verbose

    def _headers(self) -> Dict[str, str]:
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": f"azcaptcha-cli/{VERSION}",
        }

    def call_raw(self, method: str, payload: Optional[Dict[str, Any]] = None, add_key: bool = True) -> str:
        body = dict(payload or {})
        if add_key:
            body["clientKey"] = self.api_key
        url = f"{self.base_url}/{method.lstrip('/')}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=data, method="POST", headers=self._headers())
        if self.verbose:
            safe = dict(body)
            if "clientKey" in safe:
                safe["clientKey"] = "***"
            eprint(f"[azcaptcha] POST {url} {json.dumps(safe, ensure_ascii=False)}")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            # AZcaptcha answers auth/parameter problems with a 4xx status *and* a JSON body,
            # so a valid API payload must reach the normal error mapping instead of raising.
            raw = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and "errorId" in parsed:
                return raw
            raise CliError(f"HTTP {exc.code} from {url}: {raw[:400]}") from exc
        except urllib.error.URLError as exc:  # pragma: no cover - depends on network
            raise TransportError(f"Network error talking to {url}: {exc.reason}") from exc
        except TimeoutError as exc:  # pragma: no cover - depends on network
            raise TransportError(f"Timeout talking to {url}") from exc

    def call(self, method: str, payload: Optional[Dict[str, Any]] = None, add_key: bool = True) -> Dict[str, Any]:
        raw = self.call_raw(method, payload, add_key)
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise CliError(f"Non-JSON response from {self.base_url}/{method}: {raw[:400]}") from exc
        if not isinstance(parsed, dict):
            raise CliError(f"Unexpected response from {self.base_url}/{method}: {raw[:400]}")
        return parsed

    def classic(self, params: Dict[str, Any]) -> str:
        """POST form data to the classic API V1 endpoint.

        Submissions go to /in.php; polling and bad-solution reports are /res.php actions,
        and posting those to /in.php makes the server treat them as a new empty task.
        """
        action = str(params.get("action", "")).lower()
        endpoint = "res.php" if action in ("get", "reportbad") else "in.php"
        url = f"{self.base_url}/{endpoint}"
        data = urllib.parse.urlencode({str(k): str(v) for k, v in params.items()}).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Accept": "text/plain, application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": f"azcaptcha-cli/{VERSION}",
            },
        )
        if self.verbose:
            safe = dict(params)
            if "key" in safe:
                safe["key"] = "***"
            eprint(f"[azcaptcha] POST {url} {safe}")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:  # pragma: no cover - depends on network
            raw = exc.read().decode("utf-8", "replace")
            raise CliError(f"HTTP {exc.code} from {url}: {raw[:400]}") from exc
        except urllib.error.URLError as exc:  # pragma: no cover - depends on network
            raise TransportError(f"Network error talking to {url}: {exc.reason}") from exc


# --------------------------------------------------------------------------------------
# Output / error handling
# --------------------------------------------------------------------------------------


def get_path(data: Any, dotted: str) -> Any:
    current = data
    for part in dotted.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return current


def emit(args: argparse.Namespace, payload: Any) -> None:
    if getattr(args, "jq", None):
        value = get_path(payload, args.jq)
        if isinstance(value, (dict, list)):
            print(json.dumps(value, ensure_ascii=False))
        elif value is None:
            print("")
        else:
            print(value)
        return
    if getattr(args, "compact", False):
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def fail_api(args: argparse.Namespace, payload: Dict[str, Any]) -> int:
    error_id = payload.get("errorId", 0)
    code = payload.get("errorCode") or payload.get("error") or ""
    message = ERRORS.get(error_id, ("", "Unknown API error"))[1]
    eprint(f"API error {error_id}: {code or message}".rstrip())
    emit(args, payload)
    if code in ERROR_CODE_EXIT:
        return ERROR_CODE_EXIT[code]
    return EXIT_CODES.get(error_id, 1)


def check_api(args: argparse.Namespace, payload: Dict[str, Any]) -> int:
    if payload.get("errorId", 0) == 0:
        emit(args, payload)
        return 0
    return fail_api(args, payload)


# --------------------------------------------------------------------------------------
# Argument helpers
# --------------------------------------------------------------------------------------


def add_create_args(parser: argparse.ArgumentParser, wait: bool = True) -> None:
    parser.add_argument("--callback-url", help="URL to receive a POST when the task is solved")
    if wait:
        parser.add_argument("--wait", action="store_true", help="Poll until the task is ready")
        parser.add_argument("--wait-timeout", type=int, default=300, help="Seconds to wait (default 300)")
        parser.add_argument("--poll-interval", type=float, default=3.0, help="Seconds between polls (default 3)")


def add_proxy_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--proxy", help="Shortcut: scheme://user:pass@host:port")
    parser.add_argument("--proxy-type", choices=["http", "https", "socks4", "socks5"], default=None)
    parser.add_argument("--proxy-address")
    parser.add_argument("--proxy-port", type=int)
    parser.add_argument("--proxy-login")
    parser.add_argument("--proxy-password")


def build_proxy(args: argparse.Namespace) -> Dict[str, Any]:
    """Return the proxy fields for a task, or {} for the proxyless variant."""
    short = getattr(args, "proxy", None) or os.environ.get("AZCAPTCHA_PROXY")
    if short and not getattr(args, "proxy_address", None):
        parsed = urllib.parse.urlsplit(short if "://" in short else f"http://{short}")
        if not parsed.hostname:
            raise CliError(f"Could not parse proxy: {short!r}")
        fields: Dict[str, Any] = {
            "proxyType": parsed.scheme or "http",
            "proxyAddress": parsed.hostname,
        }
        if parsed.port:
            fields["proxyPort"] = parsed.port
        if parsed.username:
            fields["proxyLogin"] = urllib.parse.unquote(parsed.username)
        if parsed.password:
            fields["proxyPassword"] = urllib.parse.unquote(parsed.password)
        return fields
    if getattr(args, "proxy_address", None):
        if not getattr(args, "proxy_port", None):
            raise CliError("--proxy-address requires --proxy-port.")
        fields = {
            "proxyType": getattr(args, "proxy_type", None) or "http",
            "proxyAddress": args.proxy_address,
            "proxyPort": args.proxy_port,
        }
        if getattr(args, "proxy_login", None):
            fields["proxyLogin"] = args.proxy_login
        if getattr(args, "proxy_password", None):
            fields["proxyPassword"] = args.proxy_password
        return fields
    return {}


def proxied(name_proxyless: str, name_proxied: str, proxy_fields: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    if proxy_fields:
        return name_proxied, dict(proxy_fields)
    return name_proxyless, {}


def make_client(args: argparse.Namespace, require_key: bool = True) -> ApiClient:
    api_key = resolve_setting(args, "api_key", "AZCAPTCHA_API_KEY")
    if not api_key:
        if require_key:
            raise CliError(
                "No API key. Set AZCAPTCHA_API_KEY, pass --api-key, or run 'azcaptcha config init'."
            )
        api_key = ""
    base_url = resolve_setting(args, "base_url", "AZCAPTCHA_BASE_URL") or DEFAULT_BASE_URL
    timeout = float(os.environ.get("AZCAPTCHA_TIMEOUT") or getattr(args, "timeout", 60) or 60)
    return ApiClient(api_key, base_url, timeout, bool(getattr(args, "verbose", False)))


def create_task(args: argparse.Namespace, task: Dict[str, Any]) -> int:
    client = make_client(args)
    payload: Dict[str, Any] = {"task": task}
    if getattr(args, "callback_url", None):
        payload["callbackUrl"] = args.callback_url
    if getattr(args, "verbose", False):
        eprint(f"[azcaptcha] task type {task.get('type')}")
    response = client.call("createTask", payload)
    if response.get("errorId", 0) != 0:
        return fail_api(args, response)
    task_id = response.get("taskId")
    if not getattr(args, "wait", False):
        emit(args, response)
        return 0
    if task_id is None:
        eprint("No taskId in the response; cannot wait.")
        return 1
    return wait_for_result(args, client, task_id)


def wait_for_result(args: argparse.Namespace, client: ApiClient, task_id: Any) -> int:
    deadline = time.time() + float(getattr(args, "wait_timeout", 300) or 300)
    interval = float(getattr(args, "poll_interval", 3.0) or 3.0)
    while time.time() < deadline:
        time.sleep(interval)
        response = client.call("getTaskResult", {"taskId": task_id})
        if response.get("errorId", 0) != 0:
            return fail_api(args, response)
        if response.get("status") == "ready":
            result = dict(response)
            result.setdefault("taskId", task_id)
            emit(args, result)
            return 0
    eprint(f"Timed out waiting for task {task_id}.")
    return 7


def task_payload(args: argparse.Namespace, task_type: str, **fields: Any) -> Dict[str, Any]:
    task: Dict[str, Any] = {"type": task_type}
    for key, value in fields.items():
        if value is None:
            continue
        task[key] = value
    return task


# --------------------------------------------------------------------------------------
# Account commands
# --------------------------------------------------------------------------------------


def cmd_balance(args: argparse.Namespace) -> int:
    client = make_client(args)
    payload = client.call("getBalance")
    return check_api(args, payload)


def cmd_queue(args: argparse.Namespace) -> int:
    client = make_client(args)
    payload = client.call("getQueueStats", {"queueId": args.id})
    if payload.get("errorId", 0) == 0:
        payload["queueName"] = QUEUES.get(args.id, "unknown")
    return check_api(args, payload)


def cmd_queues(args: argparse.Namespace) -> int:
    payload = {
        "count": len(QUEUES),
        "queues": [{"id": qid, "taskType": name} for qid, name in sorted(QUEUES.items())],
    }
    emit(args, payload)
    return 0


# --------------------------------------------------------------------------------------
# Image commands
# --------------------------------------------------------------------------------------


def cmd_image(args: argparse.Namespace) -> int:
    task = task_payload(
        args,
        "ImageToTextTask",
        body=encode_image_body(args),
        module=args.module,
        textinstructions=args.textinstructions,
        phrase=args.phrase,
        **{
            "case": args.case,
            "numeric": args.numeric,
            "math": args.math,
            "comment": args.comment,
        },
    )
    if args.imginstructions:
        task["imginstructions"] = encode_image_file(args.imginstructions)
    return create_task(args, task)


def cmd_grid(args: argparse.Namespace) -> int:
    task = task_payload(
        args,
        "RecaptchaV2GridTask",
        body=encode_image_body(args),
        textinstructions=args.textinstructions,
        rows=args.rows,
        columns=args.columns,
    )
    return create_task(args, task)


# --------------------------------------------------------------------------------------
# Token commands
# --------------------------------------------------------------------------------------


def cmd_hcaptcha(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied("HCaptchaTaskProxyless", "HCaptchaTask", proxy_fields)
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
    }
    if args.enterprise:
        payload["isEnterprise"] = True
    if args.rqdata:
        payload["enterprisePayload"] = {"rqdata": args.rqdata}
    if args.user_agent:
        payload["userAgent"] = args.user_agent
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_turnstile(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied("TurnstileTaskProxyless", "TurnstileTask", proxy_fields)
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
    }
    if args.action:
        payload["action"] = args.action
    if args.cdata:
        payload["cData"] = args.cdata
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_recaptcha_v2(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied("NoCaptchaTaskProxyless", "RecaptchaV2Task", proxy_fields)
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
    }
    if args.invisible:
        payload["isInvisible"] = True
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_recaptcha_v2_enterprise(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied(
        "RecaptchaV2EnterpriseTaskProxyless", "RecaptchaV2EnterpriseTask", proxy_fields
    )
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
    }
    enterprise = parse_object(args.enterprise_payload) or {}
    if args.s:
        enterprise["s"] = args.s
    if args.rqdata:
        enterprise["rqdata"] = args.rqdata
    if enterprise:
        payload["enterprisePayload"] = enterprise
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_recaptcha_v3(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied("RecaptchaV3TaskProxyless", "RecaptchaV3Task", proxy_fields)
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
        "minScore": args.min_score,
        "pageAction": args.page_action,
    }
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_recaptcha_v3_enterprise(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied(
        "RecaptchaV3EnterpriseTaskProxyless", "RecaptchaV3EnterpriseTask", proxy_fields
    )
    payload: Dict[str, Any] = {
        "websiteURL": args.website_url,
        "websiteKey": args.website_key,
        "minScore": args.min_score,
        "pageAction": args.page_action,
    }
    enterprise = parse_object(args.enterprise_payload) or {}
    if args.s:
        enterprise["s"] = args.s
    if enterprise:
        payload["enterprisePayload"] = enterprise
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_friendly(args: argparse.Namespace) -> int:
    task = task_payload(
        args,
        "FriendlyCaptchaTaskProxyless",
        websiteURL=args.website_url,
        websiteKey=args.website_key,
        version=args.version,
    )
    return create_task(args, task)


def cmd_mtcaptcha(args: argparse.Namespace) -> int:
    task = task_payload(
        args, "MtCaptchaTaskProxyless", websiteURL=args.website_url, websiteKey=args.website_key
    )
    return create_task(args, task)


def cmd_altcha(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    if proxy_fields:
        if not args.challenge_url:
            raise CliError("AltchaTask (proxied) needs --challenge-url.")
        task = task_payload(
            args,
            "AltchaTask",
            websiteURL=args.website_url,
            challengeURL=args.challenge_url,
            **proxy_fields,
        )
    else:
        if not args.challenge_json:
            raise CliError("AltchaTaskProxyless needs --challenge-json.")
        task = task_payload(
            args,
            "AltchaTaskProxyless",
            websiteURL=args.website_url,
            challengeJSON=coerce(args.challenge_json),
        )
    return create_task(args, task)


def cmd_pow(args: argparse.Namespace) -> int:
    task = task_payload(
        args,
        "PowCaptchaTask",
        websiteURL=args.website_url,
        websiteKey=args.website_key,
        backend_url=args.backend_url,
        context=args.context,
    )
    return create_task(args, task)


def cmd_cloudflare(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied(
        "CloudflareChallengeTaskProxyless", "CloudflareChallengeTask", proxy_fields
    )
    payload: Dict[str, Any] = {"websiteURL": args.website_url}
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


def cmd_aws_waf(args: argparse.Namespace) -> int:
    proxy_fields = build_proxy(args)
    task_type, fields = proxied("AwsWafTaskProxyless", "AwsWafTask", proxy_fields)
    payload: Dict[str, Any] = {"websiteURL": args.website_url}
    payload.update(fields)
    return create_task(args, task_payload(args, task_type, **payload))


# --------------------------------------------------------------------------------------
# Generic and maintenance commands
# --------------------------------------------------------------------------------------


def cmd_create(args: argparse.Namespace) -> int:
    raw = parse_object(args.task_json)
    if raw is None and args.task_file:
        raw = json.loads(Path(args.task_file).read_text(encoding="utf-8"))
    task: Dict[str, Any] = dict(raw or {})
    if args.type:
        task["type"] = args.type
    task.update(parse_kv(args.param))
    if "type" not in task:
        raise CliError("Provide --type TASK_TYPE (or a task JSON with a type).")
    return create_task(args, task)


def cmd_result(args: argparse.Namespace) -> int:
    client = make_client(args)
    return check_api(args, client.call("getTaskResult", {"taskId": args.task_id}))


def cmd_wait(args: argparse.Namespace) -> int:
    client = make_client(args)
    return wait_for_result(args, client, args.task_id)


def cmd_report_bad(args: argparse.Namespace) -> int:
    """Complain about a bad solution (V1 action=reportbad, refunded when accepted)."""
    client = make_client(args)
    raw = client.classic({"key": client.api_key, "action": "reportbad", "id": args.task_id, "json": 1})
    print(raw)
    return 0 if "ERROR" not in raw.upper() else 1


def cmd_api(args: argparse.Namespace) -> int:
    client = make_client(args)
    return check_api(args, client.call(args.method, parse_kv(args.param)))


def cmd_classic(args: argparse.Namespace) -> int:
    client = make_client(args)
    params = parse_kv(args.param, as_json=False)
    params.setdefault("key", client.api_key)
    print(client.classic(params))
    return 0


def cmd_errors(args: argparse.Namespace) -> int:
    rows = []
    for error_id, (code, message) in sorted(ERRORS.items()):
        if args.search and args.search.lower() not in f"{error_id} {code} {message}".lower():
            continue
        rows.append({
            "errorId": error_id,
            "errorCode": code,
            "message": message,
            "exitCode": ERROR_CODE_EXIT.get(code, EXIT_CODES.get(error_id, 1)),
        })
    emit(args, {"count": len(rows), "errors": rows})
    return 0


def cmd_task_types(args: argparse.Namespace) -> int:
    rows = []
    for name, description, fields, solution in TASK_TYPES:
        if args.search:
            needle = args.search.lower()
            if needle not in f"{name} {description} {fields}".lower():
                continue
        rows.append({"type": name, "description": description, "fields": fields, "solution": solution})
    emit(args, {"count": len(rows), "taskTypes": rows})
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    path = Path(args.env_file) if getattr(args, "env_file", None) else default_env_path()
    if args.action == "path":
        print(path)
        return 0
    if args.action == "show":
        values = load_env_file(path)
        key = values.get("AZCAPTCHA_API_KEY") or os.environ.get("AZCAPTCHA_API_KEY") or ""
        masked = (key[:4] + "..." + key[-4:]) if len(key) > 10 else ("<set>" if key else "<not set>")
        print(json.dumps({
            "envFile": str(path),
            "exists": path.is_file(),
            "apiKey": masked,
            "baseUrl": values.get("AZCAPTCHA_BASE_URL") or os.environ.get("AZCAPTCHA_BASE_URL") or DEFAULT_BASE_URL,
            "proxy": values.get("AZCAPTCHA_PROXY") or os.environ.get("AZCAPTCHA_PROXY") or "",
        }, ensure_ascii=False, indent=2))
        return 0
    if args.action == "init":
        if path.is_file() and not args.force:
            print(f"Already exists: {path} (use --force to overwrite)")
            return 0
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# AZcaptcha CLI settings\n"
            "# Get a key: https://azcaptcha.com/dashboard#apikeys\n"
            "AZCAPTCHA_API_KEY=\n"
            f"AZCAPTCHA_BASE_URL={DEFAULT_BASE_URL}\n"
            "# Optional default proxy for proxied tasks:\n"
            "# AZCAPTCHA_PROXY=http://user:pass@host:port\n",
            encoding="utf-8",
        )
        try:
            os.chmod(path, 0o600)
        except OSError:  # pragma: no cover - platform dependent
            pass
        print(f"Created {path}")
        return 0
    raise CliError(f"Unknown config action: {args.action}")


def cmd_version(args: argparse.Namespace) -> int:
    print(VERSION)
    return 0


# --------------------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------------------


def add_global_args(parser: argparse.ArgumentParser, suppress: bool = False) -> None:
    """Global options work both before and after the subcommand."""
    default = argparse.SUPPRESS if suppress else None
    parser.add_argument("--api-key", default=default, help="API key (env AZCAPTCHA_API_KEY)")
    parser.add_argument("--base-url", default=default, help=f"API base URL (default {DEFAULT_BASE_URL})")
    parser.add_argument("--env-file", default=default, help="Path to a .env file with settings")
    parser.add_argument(
        "--timeout", type=float, default=(argparse.SUPPRESS if suppress else 60),
        help="HTTP timeout in seconds (default 60)",
    )
    parser.add_argument(
        "--compact", action="store_true", default=(argparse.SUPPRESS if suppress else False),
        help="Print single-line JSON",
    )
    parser.add_argument(
        "--jq", metavar="FIELD", default=default,
        help="Print only a dotted response field, e.g. solution.gRecaptchaResponse",
    )
    parser.add_argument(
        "--verbose", action="store_true", default=(argparse.SUPPRESS if suppress else False),
        help="Log requests to stderr (secrets masked)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="azcaptcha",
        description="Dependency-free CLI for the AZcaptcha API (hCaptcha first).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "hCaptcha is the headline task: 'azcaptcha hcaptcha --help'.\n"
            "Task type and error reference works offline: 'azcaptcha task-types', 'azcaptcha errors'."
        ),
    )
    parser.add_argument("--version", action="store_true", help="Print the CLI version and exit")
    add_global_args(parser)

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("balance", help="getBalance: account balance in USD.")
    p.set_defaults(func=cmd_balance)

    p = sub.add_parser("queues", help="List known queue ids for 'queue'.")
    p.set_defaults(func=cmd_queues)

    p = sub.add_parser("queue", help="getQueueStats: current queue load for a task type.")
    p.add_argument("--id", type=int, required=True, help="queueId (see 'queues')")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("image", help="Create an ImageToTextTask.")
    p.add_argument("--file", help="Image path ('-' for stdin)")
    p.add_argument("--body-base64", help="Base64 image body instead of --file")
    p.add_argument("--module", help="Recognition module, e.g. azcaptcha_v2 (see /api/v1/public/modules)")
    p.add_argument("--textinstructions", help="Text instructions for the solver")
    p.add_argument("--imginstructions", help="Path to an instruction image")
    p.add_argument("--phrase", type=int, choices=[0, 1], help="1: answer is a phrase")
    p.add_argument("--case", type=int, choices=[0, 1], help="1: case sensitive")
    p.add_argument("--numeric", type=int, choices=[0, 1], help="1: digits only")
    p.add_argument("--math", type=int, choices=[0, 1], help="1: the answer is a math result")
    p.add_argument("--comment", help="Comment for the solver")
    add_create_args(p)
    p.set_defaults(func=cmd_image)

    p = sub.add_parser("grid", help="Create a RecaptchaV2GridTask (image grid -> cell indices).")
    p.add_argument("--file", help="Grid image path ('-' for stdin)")
    p.add_argument("--body-base64", help="Base64 image body instead of --file")
    p.add_argument("--textinstructions", required=True, help="What to select, e.g. 'select all images with buses'")
    p.add_argument("--rows", type=int, default=None, help="Grid rows (default 3)")
    p.add_argument("--columns", type=int, default=None, help="Grid columns (default 3)")
    add_create_args(p)
    p.set_defaults(func=cmd_grid)

    p = sub.add_parser("hcaptcha", help="Solve hCaptcha (proxyless by default, proxied with --proxy).")
    p.add_argument("--website-url", required=True, help="Page URL that renders the widget")
    p.add_argument("--website-key", required=True, help="hCaptcha sitekey (UUID)")
    p.add_argument("--enterprise", action="store_true", help="Set isEnterprise (billed as hCaptcha Enterprise)")
    p.add_argument("--rqdata", help="Enterprise rqdata blob from hcaptcha.render({rqdata})")
    p.add_argument("--user-agent", help="Browser User-Agent to send with the task")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_hcaptcha)

    p = sub.add_parser("turnstile", help="Solve Cloudflare Turnstile.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--action", help="Turnstile action value")
    p.add_argument("--cdata", help="Turnstile cData value")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_turnstile)

    p = sub.add_parser("recaptcha-v2", help="Solve reCAPTCHA v2.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--invisible", action="store_true", help="Invisible reCAPTCHA v2")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_recaptcha_v2)

    p = sub.add_parser("recaptcha-v2-enterprise", help="Solve reCAPTCHA v2 Enterprise.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--enterprise-payload", help="JSON object or k=v with s/rqdata fields")
    p.add_argument("--s", help="Value of the data-s parameter")
    p.add_argument("--rqdata", help="Enterprise rqdata value")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_recaptcha_v2_enterprise)

    p = sub.add_parser("recaptcha-v3", help="Solve reCAPTCHA v3.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--min-score", type=float, default=0.3, help="Minimum score 0.1-0.9 (default 0.3)")
    p.add_argument("--page-action", default="verify", help="Page action (default verify)")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_recaptcha_v3)

    p = sub.add_parser("recaptcha-v3-enterprise", help="Solve reCAPTCHA v3 Enterprise.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--min-score", type=float, default=0.3)
    p.add_argument("--page-action", default="verify")
    p.add_argument("--enterprise-payload", help="JSON object or k=v with s/rqdata fields")
    p.add_argument("--s", help="Value of the data-s parameter")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_recaptcha_v3_enterprise)

    p = sub.add_parser("friendly", help="Solve FriendlyCaptcha.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    p.add_argument("--version", help="Widget version, e.g. v2")
    add_create_args(p)
    p.set_defaults(func=cmd_friendly)

    p = sub.add_parser("mtcaptcha", help="Solve MTCaptcha.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", required=True)
    add_create_args(p)
    p.set_defaults(func=cmd_mtcaptcha)

    p = sub.add_parser("altcha", help="Solve ALTCHA proof-of-work.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--challenge-url", help="Challenge endpoint to fetch through your proxy (proxied variant)")
    p.add_argument("--challenge-json", help="Inline challenge JSON (proxyless variant)")
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_altcha)

    p = sub.add_parser("pow", help="Solve powCAPTCHA / Filecrypt proof-of-work.")
    p.add_argument("--website-url", required=True)
    p.add_argument("--website-key", help="Application id, when the widget needs one")
    p.add_argument("--backend-url", help="Custom challenge backend")
    p.add_argument("--context", help="Optional widget context")
    add_create_args(p)
    p.set_defaults(func=cmd_pow)

    p = sub.add_parser("cloudflare", help="Pass a Cloudflare 'Just a moment' page -> cf_clearance.")
    p.add_argument("--website-url", required=True)
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_cloudflare)

    p = sub.add_parser("aws-waf", help="Solve Amazon WAF captcha.")
    p.add_argument("--website-url", required=True)
    add_proxy_args(p)
    add_create_args(p)
    p.set_defaults(func=cmd_aws_waf)

    p = sub.add_parser("create", help="Create any task from --type/--param or raw JSON.")
    p.add_argument("--type", help="Task type, e.g. FunCaptchaTaskProxyless")
    p.add_argument("--param", action="append", metavar="K=V", help="Task field (repeatable)")
    p.add_argument("--task-json", help="Task object as JSON or a single k=v pair")
    p.add_argument("--task-file", help="Path to a JSON file with the task object")
    add_create_args(p)
    p.set_defaults(func=cmd_create)

    p = sub.add_parser("result", help="getTaskResult for a task id.")
    p.add_argument("task_id", help="Task id returned by createTask")
    p.set_defaults(func=cmd_result)

    p = sub.add_parser("wait", help="Poll getTaskResult until the task is ready.")
    p.add_argument("task_id", help="Task id returned by createTask")
    p.add_argument("--wait-timeout", type=int, default=300)
    p.add_argument("--poll-interval", type=float, default=3.0)
    p.set_defaults(func=cmd_wait)

    p = sub.add_parser("report-bad", help="Report an incorrect solution (V1 action=reportbad, asks for a refund).")
    p.add_argument("task_id")
    p.set_defaults(func=cmd_report_bad)

    p = sub.add_parser("api", help="Call any JSON API method with raw parameters.")
    p.add_argument("method", help="Method name, e.g. getQueueStats")
    p.add_argument("--param", action="append", metavar="K=V", help="Request field (repeatable)")
    p.set_defaults(func=cmd_api)

    p = sub.add_parser("classic", help="Call the classic in.php (API V1) with form fields.")
    p.add_argument("--param", action="append", metavar="K=V", help="Form field (repeatable)")
    p.set_defaults(func=cmd_classic)

    p = sub.add_parser("errors", help="List API error codes (offline).")
    p.add_argument("--search", help="Filter by substring")
    p.set_defaults(func=cmd_errors)

    p = sub.add_parser("task-types", help="List supported task types and fields (offline).")
    p.add_argument("--search", help="Filter by substring")
    p.set_defaults(func=cmd_task_types)

    p = sub.add_parser("config", help="Manage the local .env file.")
    p.add_argument("action", choices=["init", "show", "path"])
    p.add_argument("--force", action="store_true", help="Overwrite an existing file on init")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("version", help="Print the CLI version.")
    p.set_defaults(func=cmd_version)

    # Global options are also accepted after the subcommand.
    for subparser in sub.choices.values():
        add_global_args(subparser, suppress=True)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if getattr(args, "version", False) and not getattr(args, "command", None):
        print(VERSION)
        return 0
    if not getattr(args, "command", None):
        parser.print_help()
        return 2

    env_path = Path(args.env_file) if getattr(args, "env_file", None) else default_env_path()
    args._env_values = load_env_file(env_path)

    try:
        return int(args.func(args))
    except CliError as exc:
        eprint(f"error: {exc}")
        return 8 if isinstance(exc, TransportError) else 2
    except KeyboardInterrupt:  # pragma: no cover
        eprint("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())
