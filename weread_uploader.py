"""
WeRead E-ink API EPUB Uploader (Scheme B).

Uses WeRead's e-ink/mobile API (https://i.weread.qq.com) for long-lived
credentials (vid, deviceId, refreshToken) stored in the WEREAD_AUTH env var
as compact JSON:
  {"vid":"...","deviceId":"...","refreshToken":"..."}

Flow:
  - One-time QR login: python3 main.py weread-login
      1. GET  i.weread.qq.com/wxticket?nonceStr=weread
      2. GET  open.weixin.qq.com/connect/sdk/qrconnect  (official QR image)
      3. Poll long.open.weixin.qq.com/connect/l/qrconnect
      4. POST i.weread.qq.com/login (isFromQrcode=1) -> {vid, deviceId, refreshToken}
  - Upload per run (verified hybrid flow):
      1. POST i.weread.qq.com/login (refreshToken) -> fresh accessToken
      2. GET  weread.qq.com/web/cos/getcredential (Cookie: wr_vid, wr_skey)
      3. PUT  <bucket>.cos.accelerate.myqcloud.com/<ObjectName> (COS v5 auth)
      4. POST weread.qq.com/web/cos/notify (JSON body) -> register EPUB on bookshelf

Degrades gracefully on missing, expired, or challenged logins (never raises
from upload_epub_to_weread / check_weread_login so callers never block).
Only uses Python stdlib + requests + python-dotenv (no extra dependencies).
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote

import requests
from dotenv import load_dotenv

load_dotenv()

WEREAD_API_BASE = "https://i.weread.qq.com"
WEREAD_WEB_ORIGIN = "https://weread.qq.com"
WX_APPID = "wxab9b71ad2b90ff34"
WX_SCOPE = "snsapi_userinfo,snsapi_timeline,snsapi_friend"
EINK_DEVICE_NAME = "BOOX"
EINK_DEVICE_TYPE = 3

EINK_VERSION_HEADERS = {
    "baseapi": "30",
    "appver": "2.1.2.10245900",
    "basever": "2.1.2.10245900",
    "osver": "11",
    "channelId": "900",
    "User-Agent": "WeRead/2.1.2 WRBrand/Onyx wr_eink Dalvik/2.1.0 (Linux; U; Android 11; BOOX Build/onyx)",
}

WEB_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _web_cos_headers(vid, access_token):
    return {
        "User-Agent": WEB_USER_AGENT,
        "Origin": WEREAD_WEB_ORIGIN,
        "Referer": f"{WEREAD_WEB_ORIGIN}/web/upload",
        "Accept": "application/json, text/plain, */*",
        "Cookie": f"wr_vid={vid}; wr_skey={access_token}",
    }


AUTH_ERROR_CODES = {-2010, -2012, -2013}
CHALLENGE_ERROR_CODE = -2041

_COS_SIGNED_HEADERS = {
    "cache-control",
    "content-disposition",
    "content-encoding",
    "content-type",
    "content-md5",
    "content-length",
    "expect",
    "expires",
    "host",
    "if-match",
    "if-modified-since",
    "if-none-match",
    "if-unmodified-since",
    "origin",
    "range",
    "transfer-encoding",
    "pic-operations",
}


def new_device_id():
    """Generate a stable e-ink style device ID."""
    return f"eink334691225{secrets.randbits(63):019d}"


def new_install_id():
    """Generate an e-ink style install ID."""
    return "eink31" + "".join(str(secrets.randbelow(10)) for _ in range(26))


def is_weread_configured(auth_raw=None):
    """Return True if WEREAD_AUTH looks populated and non-placeholder."""
    val = auth_raw if auth_raw is not None else os.getenv("WEREAD_AUTH", "")
    return bool(val and val.strip() and "your_" not in val.lower())


def parse_weread_auth(auth_raw):
    """Parse WEREAD_AUTH JSON into {vid, deviceId, refreshToken} or return an error."""
    try:
        data = json.loads((auth_raw or "").strip())
    except (TypeError, ValueError):
        return None, "WEREAD_AUTH 不是合法 JSON"

    if not isinstance(data, dict):
        return None, "WEREAD_AUTH 必须是 JSON 对象"

    raw_vid = data.get("vid")
    if isinstance(raw_vid, bool) or not isinstance(raw_vid, (str, int)):
        return None, "WEREAD_AUTH 缺少有效的 vid"
    vid = str(raw_vid).strip()
    device_id = data.get("deviceId")
    refresh_token = data.get("refreshToken")
    if not vid or not isinstance(device_id, str) or not device_id.strip():
        return None, "WEREAD_AUTH 缺少 vid 或 deviceId"
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        return None, "WEREAD_AUTH 缺少 refreshToken"

    return {
        "vid": vid,
        "deviceId": device_id.strip(),
        "refreshToken": refresh_token.strip(),
    }, None


def _extract_errcode(data):
    if not isinstance(data, dict):
        return None
    for key in ("errCode", "errcode"):
        if key in data:
            try:
                return int(data[key])
            except (TypeError, ValueError):
                return None
    return None


def _extract_errmsg(data):
    if not isinstance(data, dict):
        return ""
    for key in ("errMsg", "errmsg"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _safe_json(resp):
    try:
        data = resp.json()
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def _is_auth_failure(resp, data=None):
    if resp.status_code in (401, 403) or (300 <= resp.status_code < 400):
        return True
    return _extract_errcode(data) in AUTH_ERROR_CODES


def request_qr(timeout=30):
    """Request a WeChat QR login session for the WeRead e-ink client."""
    ticket_resp = requests.get(
        f"{WEREAD_API_BASE}/wxticket",
        params={"nonceStr": "weread"},
        headers=EINK_VERSION_HEADERS,
        timeout=timeout,
    )
    ticket_data = _safe_json(ticket_resp)
    if (
        ticket_resp.status_code != 200
        or not isinstance(ticket_data, dict)
        or not isinstance(ticket_data.get("signature"), str)
        or ticket_data.get("timeStamp") is None
    ):
        raise RuntimeError(f"获取微信读书二维码 ticket 失败（HTTP {ticket_resp.status_code}）")

    qr_resp = requests.get(
        "https://open.weixin.qq.com/connect/sdk/qrconnect",
        params={
            "appid": WX_APPID,
            "noncestr": "weread",
            "timestamp": str(ticket_data["timeStamp"]),
            "scope": WX_SCOPE,
            "signature": ticket_data["signature"],
        },
        headers={"User-Agent": EINK_VERSION_HEADERS["User-Agent"]},
        timeout=timeout,
    )
    qr_data = _safe_json(qr_resp)
    if (
        qr_resp.status_code != 200
        or not isinstance(qr_data, dict)
        or qr_data.get("errcode") != 0
        or not isinstance(qr_data.get("uuid"), str)
        or not qr_data["uuid"].strip()
    ):
        code = qr_data.get("errcode") if isinstance(qr_data, dict) else qr_resp.status_code
        raise RuntimeError(f"请求微信扫码登录失败（{code}）")

    uuid = qr_data["uuid"].strip()
    qr_obj = qr_data.get("qrcode") if isinstance(qr_data.get("qrcode"), dict) else {}
    b64 = qr_obj.get("qrcodebase64")
    qr_bytes = base64.b64decode(b64) if isinstance(b64, str) and b64 else b""
    return {
        "uuid": uuid,
        "confirm_url": f"https://open.weixin.qq.com/connect/confirm?uuid={quote(uuid, safe='')}",
        "qr_image_bytes": qr_bytes,
    }


def poll_qr_code(uuid, deadline_seconds=300, poll_timeout=65, on_status=None):
    """Long-poll WeChat QR login until confirmed; returns wx_code."""
    deadline = time.monotonic() + max(10, int(deadline_seconds))
    last = None
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("微信扫码登录超时，请重新运行 python3 main.py weread-login。")

        params = {"f": "json", "uuid": uuid}
        if last is not None:
            params["last"] = str(last)

        try:
            resp = requests.get(
                "https://long.open.weixin.qq.com/connect/l/qrconnect",
                params=params,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=min(poll_timeout, max(5, remaining)),
            )
        except requests.Timeout as exc:
            if time.monotonic() >= deadline:
                raise TimeoutError("微信扫码登录超时，请重新运行 python3 main.py weread-login。") from exc
            continue

        if resp.status_code != 200:
            raise RuntimeError(f"轮询微信扫码状态失败（HTTP {resp.status_code}）")
        data = _safe_json(resp)
        if not isinstance(data, dict) or data.get("wx_errcode") is None:
            raise RuntimeError("微信扫码轮询返回了无法解析的响应")

        code = int(data["wx_errcode"])
        if code == 405:
            wx_code = data.get("wx_code")
            if not isinstance(wx_code, str) or not wx_code:
                raise RuntimeError("微信确认登录成功，但未返回 wx_code")
            if on_status:
                on_status("confirmed")
            return wx_code
        if code == 404:
            if on_status:
                on_status("scanned")
        elif code == 402:
            raise RuntimeError("二维码已过期，请重新运行 python3 main.py weread-login。")
        elif code == 403:
            raise RuntimeError("已在微信端取消登录。")
        elif code == 408:
            sleep_for = min(1.0, max(0.0, deadline - time.monotonic()))
            if sleep_for > 0:
                time.sleep(sleep_for)
        else:
            raise RuntimeError(f"未知的微信扫码状态码：{code}")
        last = code


def exchange_qr_code(wx_code, device_id=None, timeout=30):
    """Exchange confirmed WeChat wx_code for WeRead {vid, deviceId, refreshToken}."""
    dev_id = device_id or new_device_id()
    timestamp = int(time.time() * 1000)
    rand_val = secrets.randbelow(1000)
    signature = hashlib.sha256(f"{timestamp}{dev_id}{rand_val}".encode("utf-8")).hexdigest()
    body = {
        "appFirstInstall": 1,
        "code": wx_code,
        "deviceId": dev_id,
        "deviceName": EINK_DEVICE_NAME,
        "installId": new_install_id(),
        "isAutoLogout": 0,
        "isFromQrcode": 1,
        "random": rand_val,
        "signature": signature,
        "timestamp": timestamp,
        "trackId": "",
        "deviceType": EINK_DEVICE_TYPE,
    }
    headers = {**EINK_VERSION_HEADERS, "Content-Type": "application/json; charset=UTF-8"}
    resp = requests.post(f"{WEREAD_API_BASE}/login", headers=headers, json=body, timeout=timeout)
    data = _safe_json(resp)
    if (
        resp.status_code != 200
        or not isinstance(data, dict)
        or not isinstance(data.get("accessToken"), str)
        or not data["accessToken"]
        or not isinstance(data.get("refreshToken"), str)
        or not data["refreshToken"]
    ):
        err_code = _extract_errcode(data) or resp.status_code
        err_msg = _extract_errmsg(data)
        raise RuntimeError(f"微信读书登录换取凭据失败：{err_code} {err_msg}".strip())

    raw_vid = data.get("vid")
    if isinstance(raw_vid, bool) or not isinstance(raw_vid, (str, int)) or not str(raw_vid).strip():
        raise RuntimeError("微信读书登录响应缺少 vid")
    return {
        "vid": str(raw_vid).strip(),
        "deviceId": dev_id,
        "refreshToken": data["refreshToken"],
    }


def qr_login(qr_out="work/weread_qr.jpg", deadline_seconds=300):
    """Interactive one-time QR login flow that writes the QR image and polls until confirmed."""
    qr = request_qr()
    qr_path = Path(qr_out)
    if qr["qr_image_bytes"]:
        qr_path.parent.mkdir(parents=True, exist_ok=True)
        qr_path.write_bytes(qr["qr_image_bytes"])
        print(f"已生成微信登录二维码：{qr_path}", file=sys.stderr)
    print(f"请使用微信扫码确认登录（或打开确认链接）：{qr['confirm_url']}", file=sys.stderr)
    print("等待扫码中...", file=sys.stderr)

    last_status = [None]

    def _on_status(status):
        if status == last_status[0]:
            return
        last_status[0] = status
        if status == "scanned":
            print("已扫码，请在手机微信上点击确认登录...", file=sys.stderr)
        elif status == "confirmed":
            print("已确认，正在换取微信读书长期凭据...", file=sys.stderr)

    wx_code = poll_qr_code(qr["uuid"], deadline_seconds=deadline_seconds, on_status=_on_status)
    return exchange_qr_code(wx_code)


def _mint_access_token(vid, device_id, refresh_token, timeout=30):
    """Mint a fresh accessToken from refreshToken. Returns (result_dict, error_dict)."""
    timestamp = int(time.time() * 1000)
    rand_val = secrets.randbelow(1000) + 1
    signature = hashlib.sha256(f"{timestamp}{device_id}{rand_val}".encode("utf-8")).hexdigest()
    body = {
        "deviceId": device_id,
        "deviceName": EINK_DEVICE_NAME,
        "inBackground": 0,
        "kickType": 1,
        "random": rand_val,
        "refCgi": "",
        "refreshToken": refresh_token,
        "signature": signature,
        "timestamp": timestamp,
        "trackId": "",
        "deviceType": EINK_DEVICE_TYPE,
    }
    headers = {**EINK_VERSION_HEADERS, "Content-Type": "application/json; charset=UTF-8"}
    resp = requests.post(
        f"{WEREAD_API_BASE}/login",
        headers=headers,
        json=body,
        timeout=timeout,
        allow_redirects=False,
    )
    data = _safe_json(resp)
    code = _extract_errcode(data)

    if code == CHALLENGE_ERROR_CODE:
        return None, {
            "ok": False,
            "auth_expired": True,
            "degraded": True,
            "reason": "challenge_required",
            "message": (
                "微信读书触发安全验证（-2041），已降级跳过上传。"
                "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH（登录可能已过期）。"
            ),
        }

    if _is_auth_failure(resp, data):
        return None, {
            "ok": False,
            "auth_expired": True,
            "degraded": True,
            "reason": "auth_expired",
            "message": (
                "微信读书登录可能已过期（refreshToken 鉴权失败），已降级跳过上传。"
                "请重新运行 python3 main.py weread-login 扫码并更新环境变量 WEREAD_AUTH。"
            ),
        }

    if (
        resp.status_code != 200
        or not isinstance(data, dict)
        or not isinstance(data.get("accessToken"), str)
        or not data["accessToken"]
    ):
        detail = _extract_errmsg(data) or f"HTTP {resp.status_code}"
        if code is not None:
            detail = f"{detail} (errCode={code})"
        return None, {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "token_mint_failed",
            "message": f"微信读书换取 accessToken 失败，已降级跳过上传：{detail}",
        }

    returned_vid = data.get("vid")
    if returned_vid is not None and str(returned_vid).strip() and str(returned_vid).strip() != vid:
        return None, {
            "ok": False,
            "auth_expired": True,
            "degraded": True,
            "reason": "vid_mismatch",
            "message": "微信读书返回账号与 WEREAD_AUTH 不一致（登录可能已过期），已降级跳过上传。",
        }

    returned_rt = data.get("refreshToken")
    rotated = isinstance(returned_rt, str) and bool(returned_rt) and returned_rt != refresh_token
    return {
        "vid": vid,
        "accessToken": data["accessToken"],
        "rotated": rotated,
    }, None


def sign_cos_request(
    method,
    object_key,
    host,
    headers,
    secret_id,
    secret_key,
    start_time=None,
    expire_seconds=900,
):
    """Build Tencent Cloud COS v5 XML Authorization header."""
    filtered = {}
    for k, v in (headers or {}).items():
        lk = k.lower()
        if lk in _COS_SIGNED_HEADERS or lk.startswith("x-cos-") or lk.startswith("x-ci-"):
            filtered[lk] = str(v)
    if "host" not in filtered and host:
        filtered["host"] = host

    encoded_headers = {
        quote(k.encode("utf-8"), safe="-_.~").lower(): quote(v.encode("utf-8"), safe="-_.~")
        for k, v in filtered.items()
    }
    sorted_keys = sorted(encoded_headers.keys())
    header_str = "&".join(f"{k}={encoded_headers[k]}" for k in sorted_keys)
    header_list = ";".join(sorted_keys)

    uri_path = "/" + unquote((object_key or "").lstrip("/"))
    format_str = f"{method.lower()}\n{uri_path}\n\n{header_str}\n"

    now = int(start_time if start_time is not None else time.time())
    sign_time = f"{now - 60};{now + int(expire_seconds)}"

    sign_key = hmac.new(
        secret_key.encode("utf-8"),
        sign_time.encode("utf-8"),
        hashlib.sha1,
    ).hexdigest()
    http_sha1 = hashlib.sha1(format_str.encode("utf-8")).hexdigest()
    str_to_sign = f"sha1\n{sign_time}\n{http_sha1}\n"
    signature = hmac.new(
        sign_key.encode("utf-8"),
        str_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).hexdigest()

    return (
        f"q-sign-algorithm=sha1"
        f"&q-ak={secret_id}"
        f"&q-sign-time={sign_time}"
        f"&q-key-time={sign_time}"
        f"&q-header-list={header_list}"
        f"&q-url-param-list="
        f"&q-signature={signature}"
    )


def _put_object_to_cos(bucket, object_name, creds, epub_bytes, expired_time=None):
    """Upload raw EPUB bytes to Tencent Cloud COS with region fallback."""
    key = object_name.lstrip("/")
    encoded_path = "/" + quote(key, safe="/")
    hosts = [
        f"{bucket}.cos.accelerate.myqcloud.com",
        f"{bucket}.cos.ap-shanghai.myqcloud.com",
    ]
    now = int(time.time())
    expire_seconds = 900
    if isinstance(expired_time, (int, float)) and expired_time > now:
        expire_seconds = min(900, max(60, int(expired_time - now)))

    last_conn_err = None
    for idx, host in enumerate(hosts):
        url = f"https://{host}{encoded_path}"
        headers = {
            "Host": host,
            "Content-Type": "application/epub+zip",
            "Content-Length": str(len(epub_bytes)),
            "x-cos-security-token": creds["Token"],
        }
        headers["Authorization"] = sign_cos_request(
            method="PUT",
            object_key=key,
            host=host,
            headers=headers,
            secret_id=creds["TmpSecretId"],
            secret_key=creds["TmpSecretKey"],
            start_time=now,
            expire_seconds=expire_seconds,
        )
        try:
            resp = requests.put(url, data=epub_bytes, headers=headers, timeout=120)
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_conn_err = exc
            if idx == 0:
                continue
            raise RuntimeError(f"COS 上传网络失败：{type(exc).__name__}") from exc

        if 200 <= resp.status_code < 300:
            return
        raise RuntimeError(f"COS 上传失败（HTTP {resp.status_code}）")

    raise RuntimeError(f"COS 上传网络失败：{type(last_conn_err).__name__}")


def _validate_auth(auth_raw=None):
    raw = auth_raw if auth_raw is not None else os.getenv("WEREAD_AUTH", "")
    if not is_weread_configured(raw):
        return None, {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "not_configured",
            "message": "未配置 WEREAD_AUTH，已跳过微信读书上传。",
        }

    auth, err_msg = parse_weread_auth(raw)
    if err_msg:
        return None, {
            "ok": False,
            "auth_expired": True,
            "degraded": True,
            "reason": "invalid_auth",
            "message": (
                f"微信读书凭据无效（{err_msg}），已降级跳过上传。"
                "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH。"
            ),
        }
    return auth, None


def check_weread_login(auth_raw=None):
    """Verify whether WEREAD_AUTH can mint a fresh accessToken. Never raises."""
    try:
        auth, err = _validate_auth(auth_raw)
        if err:
            return err

        token_info, token_err = _mint_access_token(
            auth["vid"], auth["deviceId"], auth["refreshToken"]
        )
        if token_err:
            return token_err

        msg = "微信读书登录态有效（已成功换取临时 accessToken）。"
        if token_info["rotated"]:
            msg += " 注意：服务端轮换了 refreshToken，如后续失效请重新扫码更新 WEREAD_AUTH。"
        return {
            "ok": True,
            "auth_expired": False,
            "degraded": False,
            "reason": "ok",
            "refresh_token_rotated": token_info["rotated"],
            "message": msg,
        }
    except requests.RequestException as exc:
        return {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "network_error",
            "message": f"微信读书登录态检查网络失败，已降级跳过：{type(exc).__name__}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "unexpected_error",
            "message": f"微信读书登录态检查异常，已降级跳过：{type(exc).__name__}",
        }


def upload_epub_to_weread(epub_path, auth_raw=None):
    """Upload a local EPUB to WeRead via the e-ink API. Never raises."""
    try:
        path = Path(epub_path)
        if not path.exists() or not path.is_file():
            return {
                "ok": False,
                "auth_expired": False,
                "degraded": True,
                "reason": "file_not_found",
                "message": f"微信读书上传跳过：找不到 EPUB 文件 {path}",
            }

        epub_bytes = path.read_bytes()
        if not epub_bytes:
            return {
                "ok": False,
                "auth_expired": False,
                "degraded": True,
                "reason": "empty_file",
                "message": f"微信读书上传跳过：EPUB 文件为空 {path.name}",
            }

        auth, err = _validate_auth(auth_raw)
        if err:
            return err

        # Step 1: Mint fresh accessToken
        token_info, token_err = _mint_access_token(
            auth["vid"], auth["deviceId"], auth["refreshToken"]
        )
        if token_err:
            return token_err

        web_headers = _web_cos_headers(token_info["vid"], token_info["accessToken"])

        # Step 2: Request temporary Tencent Cloud COS credentials (web endpoint avoids e-ink -2003)
        cred_resp = requests.get(
            f"{WEREAD_WEB_ORIGIN}/web/cos/getcredential",
            params={"name": path.stem, "from": ""},
            headers=web_headers,
            allow_redirects=False,
            timeout=30,
        )
        cred_data = _safe_json(cred_resp)
        cred_code = _extract_errcode(cred_data)

        if cred_code == CHALLENGE_ERROR_CODE:
            return {
                "ok": False,
                "auth_expired": True,
                "degraded": True,
                "reason": "challenge_required",
                "message": (
                    "微信读书触发安全验证（-2041），已降级跳过上传。"
                    "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH（登录可能已过期）。"
                ),
            }
        if _is_auth_failure(cred_resp, cred_data):
            return {
                "ok": False,
                "auth_expired": True,
                "degraded": True,
                "reason": "auth_expired",
                "message": (
                    "微信读书登录可能已过期（获取上传凭证被拒），已降级跳过上传。"
                    "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH。"
                ),
            }
        if cred_resp.status_code != 200 or not isinstance(cred_data, dict):
            detail = _extract_errmsg(cred_data) or f"HTTP {cred_resp.status_code}"
            return {
                "ok": False,
                "auth_expired": False,
                "degraded": True,
                "reason": "credential_error",
                "message": f"微信读书获取上传凭证失败，已降级跳过上传：{detail}",
            }

        bucket = cred_data.get("bucket")
        object_name = cred_data.get("ObjectName") or cred_data.get("objectName")
        temp_resp = cred_data.get("Response") or {}
        creds = temp_resp.get("Credentials") or {}
        expired_time = temp_resp.get("ExpiredTime")
        if (
            not bucket
            or not object_name
            or not creds.get("TmpSecretId")
            or not creds.get("TmpSecretKey")
            or not creds.get("Token")
        ):
            detail = _extract_errmsg(cred_data) or f"errCode={cred_code}"
            return {
                "ok": False,
                "auth_expired": False,
                "degraded": True,
                "reason": "credential_incomplete",
                "message": f"微信读书上传凭证不完整，已降级跳过上传：{detail}",
            }

        # Step 3: Put EPUB bytes directly to Tencent Cloud COS
        try:
            _put_object_to_cos(bucket, object_name, creds, epub_bytes, expired_time=expired_time)
        except RuntimeError as exc:
            return {
                "ok": False,
                "auth_expired": False,
                "degraded": True,
                "reason": "cos_upload_failed",
                "message": f"微信读书 COS 上传失败，已降级跳过：{exc}",
            }

        # Step 4: Notify WeRead backend to register the uploaded book on bookshelf
        notify_resp = requests.post(
            f"{WEREAD_WEB_ORIGIN}/web/cos/notify",
            headers={**web_headers, "Content-Type": "application/json; charset=UTF-8"},
            json={"name": path.name, "path": object_name, "cancel": 0},
            allow_redirects=False,
            timeout=30,
        )
        notify_data = _safe_json(notify_resp)
        notify_code = _extract_errcode(notify_data)

        if notify_code == CHALLENGE_ERROR_CODE:
            return {
                "ok": False,
                "auth_expired": True,
                "degraded": True,
                "reason": "challenge_required",
                "message": (
                    "微信读书通知入库触发安全验证（-2041），已降级跳过。"
                    "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH（登录可能已过期）。"
                ),
            }
        if _is_auth_failure(notify_resp, notify_data):
            return {
                "ok": False,
                "auth_expired": True,
                "degraded": True,
                "reason": "auth_expired",
                "message": (
                    "微信读书登录可能已过期（通知入库被拒），已降级跳过。"
                    "请重新运行 python3 main.py weread-login 扫码并更新 WEREAD_AUTH。"
                ),
            }

        if isinstance(notify_data, dict) and notify_data.get("status") == 1:
            book_id = str(notify_data.get("bookId") or "").strip()
            if book_id:
                msg = f"已上传到微信读书书架（{path.name}）"
                if token_info["rotated"]:
                    msg += "；注意：服务端轮换了 refreshToken，如后续失效请重新扫码更新 WEREAD_AUTH。"
                return {
                    "ok": True,
                    "auth_expired": False,
                    "degraded": False,
                    "reason": "ok",
                    "book_id": book_id,
                    "reader_url": f"{WEREAD_WEB_ORIGIN}/web/reader/{book_id}",
                    "refresh_token_rotated": token_info["rotated"],
                    "message": msg,
                }

        detail = _extract_errmsg(notify_data) or f"HTTP {notify_resp.status_code}"
        if notify_code is not None:
            detail = f"{detail} (errCode={notify_code})"
        return {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "notify_failed",
            "message": f"微信读书上传通知失败，已降级跳过（登录可能已过期或接口异常）：{detail}",
        }
    except requests.RequestException as exc:
        return {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "network_error",
            "message": f"微信读书上传网络失败，已降级跳过：{type(exc).__name__}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "auth_expired": False,
            "degraded": True,
            "reason": "unexpected_error",
            "message": f"微信读书上传异常，已降级跳过：{type(exc).__name__}",
        }


def main():
    parser = argparse.ArgumentParser(description="WeRead e-ink API EPUB uploader")
    parser.add_argument("epub_path", nargs="?", default=None, help="Path to local .epub file")
    parser.add_argument("--check", action="store_true", help="Check whether WEREAD_AUTH is valid")
    parser.add_argument("--login", action="store_true", help="Run one-time WeChat QR login and print WEREAD_AUTH JSON")
    parser.add_argument("--qr-out", default="work/weread_qr.jpg", help="Where to save the QR code image during --login")
    parser.add_argument("--timeout", type=int, default=300, help="QR login timeout in seconds (default: 300)")
    args = parser.parse_args()

    if args.login:
        creds = qr_login(qr_out=args.qr_out, deadline_seconds=args.timeout)
        print(json.dumps(creds, ensure_ascii=False, separators=(",", ":")))
        return 0
    if args.check:
        res = check_weread_login()
    elif args.epub_path:
        res = upload_epub_to_weread(args.epub_path)
    else:
        parser.error("Provide an epub_path, --check, or --login")
        return 2

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
