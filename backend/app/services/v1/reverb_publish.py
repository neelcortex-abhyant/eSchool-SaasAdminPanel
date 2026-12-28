"""Optional Pusher/Reverb HTTP publish after a chat message is stored.

Apps stay on HTTP polling unless REVERB_URL is a wss:// address. This helper
no-ops when the host credentials are missing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request

from app.core.config import get_settings

logger = logging.getLogger("eschool.reverb")


def publish_chat_message(school_id: int, conversation_id: int, message: dict) -> bool:
    settings = get_settings()
    host = (getattr(settings, "reverb_host", "") or "").strip()
    app_id = (getattr(settings, "reverb_app_id", "") or "").strip()
    key = (getattr(settings, "reverb_app_key", "") or "").strip()
    secret = (getattr(settings, "reverb_app_secret", None) or "")
    if hasattr(secret, "get_secret_value"):
        secret = secret.get_secret_value()
    secret = str(secret or "").strip()
    if not (host and app_id and key and secret):
        return False
    payload = {
        "name": "message.created",
        "channels": [f"private-school-{school_id}-conversation-{conversation_id}"],
        "data": json.dumps(
            {
                "id": message.get("id"),
                "conversation_id": conversation_id,
                "body": message.get("body") or message.get("message") or "",
                "created_at": message.get("created_at"),
            }
        ),
    }
    body = json.dumps(payload).encode("utf-8")
    timestamp = str(int(time.time()))
    path = f"/apps/{app_id}/events"
    params = f"auth_key={key}&auth_timestamp={timestamp}&auth_version=1.0"
    body_md5 = hashlib.md5(body).hexdigest()
    signature_payload = f"POST\n{path}\n{params}&body_md5={body_md5}"
    signature = hmac.new(secret.encode("utf-8"), signature_payload.encode("utf-8"), hashlib.sha256).hexdigest()
    scheme = "https" if not host.startswith("http") else ""
    base = host if host.startswith("http") else f"https://{host}"
    url = f"{base.rstrip('/')}{path}?{params}&auth_signature={signature}"
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("reverb_publish_failed error=%s", type(exc).__name__)
        return False
