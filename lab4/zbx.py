"""Minimal Zabbix API client shared by the lab 4 and lab 5 setup scripts."""
import json
import os
import urllib.request

URL = os.environ.get("ZBX_URL", "http://localhost:8080/api_jsonrpc.php")
_token = None


def call(method, params=None):
    global _token
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}, "id": 1}
    headers = {"Content-Type": "application/json-rpc"}
    if _token and method not in ("user.login", "apiinfo.version"):
        headers["Authorization"] = f"Bearer {_token}"
    req = urllib.request.Request(URL, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.load(resp)
    if "error" in data:
        raise RuntimeError(f"{method}: {data['error']['data']}")
    return data["result"]


def login(user="Admin", password=None):
    global _token
    _token = call("user.login", {"username": user, "password": password or os.environ.get("ZBX_PASSWORD", "zabbix")})
    return _token


def one(method, flt, key):
    """Return the id of the single object matching an exact filter, or None."""
    found = call(method, {"filter": flt, "output": [key]})
    return found[0][key] if found else None
