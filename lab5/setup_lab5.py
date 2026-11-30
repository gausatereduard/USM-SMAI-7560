"""Lab 5: Grafana + Zabbix plugin, configured through both APIs (re-runnable).

Usage: python setup_lab5.py              -> Zabbix items/user, Grafana data source, dashboard, alert
       python setup_lab5.py alert-test   -> lower the CPU alert threshold to fire it on the idle host
       python setup_lab5.py alert-prod   -> restore the CPU > 1.5 for 5m rule
       python setup_lab5.py export       -> dashboard.json next to this file
"""
import base64
import json
import os
import secrets
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lab4"))
import zbx  # noqa: E402

GRAFANA = "http://localhost:3000"
G_AUTH = "Basic " + base64.b64encode(b"admin:admin").decode()
TEMPLATE = "Template IT-System-Monitoring"
ZBX_READER = "grafana-reader"
SECRET_FILE = os.path.join(HERE, ".zabbix-reader-password")
DS_UID = "zabbix"
DASH_UID = "it-system-monitoring"
RULE_UID = "cpu-load-high"
FOLDER_UID = "smai-lab5"


def g(method, path, body=None, ok=(200, 201, 202)):
    req = urllib.request.Request(GRAFANA + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": G_AUTH, "Content-Type": "application/json",
                                          "X-Disable-Provenance": "true"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        if e.code == 404 and method in ("GET", "DELETE"):
            return None
        raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode()[:400]}")


# ---------- Zabbix side ----------

def zabbix_items():
    """Items the lab asks for (memory, disk, agent, system info) and tags that replace 'Applications'."""
    tid = zbx.one("template.get", {"host": TEMPLATE}, "templateid")
    want = [
        ("Available memory", "vm.memory.size[available]", "B", 3, "memory"),
        ("Used memory", "vm.memory.size[used]", "B", 3, "memory"),
        ("Free disk space (/)", "vfs.fs.size[/,free]", "B", 3, "filesystem"),
        ("Used disk space (/)", "vfs.fs.size[/,used]", "B", 3, "filesystem"),
        ("Zabbix agent ping", "agent.ping", "", 3, "zabbix-agent"),
        ("System name", "system.hostname", "", 1, "system"),
        ("System description", "system.uname", "", 1, "system"),
        ("Agent version", "agent.version", "", 1, "system"),
    ]
    existing = {i["key_"] for i in zbx.call("item.get", {"templateids": tid, "output": ["key_"]})}
    new = [{"hostid": tid, "type": 0, "name": n, "key_": k, "units": u, "value_type": vt,
            "delay": "1m", "tags": [{"tag": "component", "value": c}]}
           for n, k, u, vt, c in want if k not in existing]
    if new:
        zbx.call("item.create", new)
    by_key = {"system.cpu.load": "cpu", "ram.cpu": "cpu", "vm.memory": "memory", "vfs.fs": "filesystem",
              "net.if": "network", "uptime": "system", "vfs.file": "system", "proc.": "system"}
    for it in zbx.call("item.get", {"templateids": tid, "output": ["itemid", "key_"], "selectTags": "extend"}):
        comp = next((c for p, c in by_key.items() if it["key_"].startswith(p)), None)
        if comp and not it["tags"]:
            zbx.call("item.update", {"itemid": it["itemid"], "tags": [{"tag": "component", "value": comp}]})


def zabbix_reader():
    if os.path.exists(SECRET_FILE):
        password = open(SECRET_FILE, encoding="utf-8").read().strip()
    else:
        password = "Gr-" + secrets.token_urlsafe(18)
        with open(SECRET_FILE, "w", encoding="utf-8") as f:
            f.write(password)
    hgroup = zbx.one("hostgroup.get", {"name": "Linux servers"}, "groupid")
    ugrp = zbx.one("usergroup.get", {"name": "Grafana readers"}, "usrgrpid")
    rights = {"hostgroup_rights": [{"id": hgroup, "permission": 2}]}  # 2 = read-only
    if ugrp:
        zbx.call("usergroup.update", {"usrgrpid": ugrp, **rights})
    else:
        ugrp = zbx.call("usergroup.create", {"name": "Grafana readers", "gui_access": 3, **rights})["usrgrpids"][0]
    role = {"name": "Grafana API read-only", "type": 1,
            "rules": {"api.access": 1, "api.mode": 1,
                      "api": ["*.get"]}}
    roleid = zbx.one("role.get", {"name": role["name"]}, "roleid")
    if roleid:
        zbx.call("role.update", {"roleid": roleid, "rules": role["rules"]})
    else:
        roleid = zbx.call("role.create", role)["roleids"][0]
    uid = zbx.one("user.get", {"username": ZBX_READER}, "userid")
    user = {"usrgrps": [{"usrgrpid": ugrp}], "roleid": roleid, "passwd": password}
    if uid:
        zbx.call("user.update", {"userid": uid, **user})
    else:
        zbx.call("user.create", {"username": ZBX_READER, **user})
    return password


# ---------- Grafana side ----------

def datasource(password):
    g("POST", "/api/plugins/alexanderzobnin-zabbix-app/settings", {"enabled": True, "pinned": True})
    g("DELETE", f"/api/datasources/uid/{DS_UID}")
    g("POST", "/api/datasources", {
        "uid": DS_UID, "name": "Zabbix", "type": "alexanderzobnin-zabbix-datasource", "access": "proxy",
        "url": "http://zabbi-web:8080/api_jsonrpc.php", "isDefault": True,
        "jsonData": {"authType": "userLogin", "username": ZBX_READER, "trends": True,
                     "trendsFrom": "7d", "trendsRange": "4d", "cacheTTL": "1h", "timeout": 30},
        "secureJsonData": {"password": password},
    })
    print("datasource health:", g("GET", f"/api/datasources/uid/{DS_UID}/health"))


DS = {"type": "alexanderzobnin-zabbix-datasource", "uid": DS_UID}


def target(ref, tag, item, text=False):
    t = {"refId": ref, "datasource": DS, "queryType": "2" if text else "0",
         "group": {"filter": "Linux servers"}, "host": {"filter": "$host"},
         "itemTag": {"filter": tag}, "item": {"filter": item}, "functions": [],
         "options": {"showDisabledItems": False, "skipEmptyValues": False, "disableDataAlignment": False}}
    if text:
        t.update({"textFilter": "", "useCaptureGroups": False})
    return t


def panel(pid, title, kind, grid, targets, unit="", **extra):
    p = {"id": pid, "title": title, "type": kind, "datasource": DS, "gridPos": grid, "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit}, "overrides": []}, "options": {}}
    if kind == "timeseries":
        p["fieldConfig"]["defaults"]["custom"] = {"lineWidth": 2, "fillOpacity": 10}
        p["options"] = {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]}}
    p.update(extra)
    return p


def dashboard():
    panels = [
        panel(1, "CPU Load", "timeseries", {"x": 0, "y": 0, "w": 12, "h": 8},
              [target("A", "component: cpu", "/^CPU Load/")]),
        panel(2, "Memory usage", "timeseries", {"x": 12, "y": 0, "w": 12, "h": 8},
              [target("A", "component: memory", "/^(Used|Available) memory$/")], "bytes"),
        panel(3, "Network traffic", "timeseries", {"x": 0, "y": 8, "w": 12, "h": 8},
              [target("A", "component: network", "/^Network Traffic/")], "bps"),
        panel(4, "Disk space (/)", "bargauge", {"x": 12, "y": 8, "w": 12, "h": 8},
              [target("A", "component: filesystem", "/disk space/")], "bytes",
              fieldConfig={"defaults": {"unit": "bytes", "min": 0, "color": {"mode": "fixed", "fixedColor": "blue"}},
                           "overrides": []},
              options={"orientation": "horizontal", "displayMode": "gradient",
                       "reduceOptions": {"calcs": ["lastNotNull"], "values": False}}),
        panel(5, "System information", "table", {"x": 0, "y": 16, "w": 18, "h": 7},
              [target("A", "component: system", "/^(System name|System description|Agent version)$/", text=True)],
              transformations=[{"id": "reduce", "options": {"reducers": ["lastNotNull"], "mode": "seriesToRows"}},
                               {"id": "organize", "options": {"renameByName": {"Field": "Parameter",
                                                                               "Last *": "Value"}}}]),
        panel(6, "Agent ping", "stat", {"x": 18, "y": 16, "w": 6, "h": 7},
              [target("A", "component: zabbix-agent", "Zabbix agent ping")],
              options={"colorMode": "background", "graphMode": "none",
                       "reduceOptions": {"calcs": ["lastNotNull"], "values": False}},
              fieldConfig={"defaults": {"mappings": [{"type": "value", "options": {
                  "1": {"text": "UP", "color": "green"}, "0": {"text": "DOWN", "color": "red"}}},
                  {"type": "special", "options": {"match": "null", "result": {"text": "NO DATA", "color": "red"}}}],
                  "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None},
                                                               {"color": "green", "value": 1}]}},
                  "overrides": []}),
    ]
    model = {
        "uid": DASH_UID, "title": "IT-System-Monitoring (Zabbix)", "timezone": "browser",
        "time": {"from": "now-1h", "to": "now"}, "refresh": "1m", "schemaVersion": 39, "tags": ["zabbix", "lab5"],
        "templating": {"list": [{
            "name": "host", "label": "Host", "type": "query", "datasource": DS, "refresh": 1,
            "query": {"queryType": "host", "group": "Linux servers", "host": "/.*/"},
            "current": {"text": "linux-agent", "value": "linux-agent"}, "includeAll": False, "multi": False,
        }]},
        "panels": panels,
    }
    g("POST", "/api/dashboards/db", {"dashboard": model, "overwrite": True})


def alerting(threshold=1.5, hold="5m"):
    if not g("GET", f"/api/folders/{FOLDER_UID}"):
        g("POST", "/api/folders", {"uid": FOLDER_UID, "title": "SMAI lab 5"})
    cps = g("GET", "/api/v1/provisioning/contact-points?name=Lab%20email") or []
    cp = {"name": "Lab email", "type": "email", "settings": {"addresses": "admin@lab.local"}}
    if cps:
        g("PUT", f"/api/v1/provisioning/contact-points/{cps[0]['uid']}", dict(cp, uid=cps[0]["uid"]))
    else:
        g("POST", "/api/v1/provisioning/contact-points", cp)
    g("PUT", "/api/v1/provisioning/policies", {"receiver": "Lab email", "group_by": ["alertname"],
                                               "group_wait": "10s", "group_interval": "1m",
                                               "repeat_interval": "4h"})
    cpu = target("A", "component: cpu", "CPU Load (avg1)")
    cpu["host"] = {"filter": "linux-agent"}  # alert rules cannot use dashboard variables
    rule = {
        "uid": RULE_UID, "title": "CPU load is high", "folderUID": FOLDER_UID, "ruleGroup": "linux-agent",
        "condition": "C", "for": hold, "noDataState": "NoData", "execErrState": "Error",
        "labels": {"severity": "warning"},
        "annotations": {"summary": f"CPU Load (avg1) on linux-agent is above {threshold} for {hold}",
                        "__dashboardUid__": DASH_UID, "__panelId__": "1"},
        "data": [
            {"refId": "A", "datasourceUid": DS_UID, "relativeTimeRange": {"from": 600, "to": 0}, "model": cpu},
            {"refId": "B", "datasourceUid": "__expr__", "relativeTimeRange": {"from": 0, "to": 0},
             "model": {"refId": "B", "type": "reduce", "expression": "A", "reducer": "last",
                       "settings": {"mode": "dropNN"}}},
            {"refId": "C", "datasourceUid": "__expr__", "relativeTimeRange": {"from": 0, "to": 0},
             "model": {"refId": "C", "type": "threshold", "expression": "B",
                       "conditions": [{"evaluator": {"type": "gt", "params": [threshold]}}]}},
        ],
    }
    if g("GET", f"/api/v1/provisioning/alert-rules/{RULE_UID}"):
        g("PUT", f"/api/v1/provisioning/alert-rules/{RULE_UID}", rule)
    else:
        g("POST", "/api/v1/provisioning/alert-rules", rule)
    g("PUT", f"/api/v1/provisioning/folder/{FOLDER_UID}/rule-groups/linux-agent",
      {"title": "linux-agent", "interval": 60, "rules": [rule]})


def export():
    dash = g("GET", f"/api/dashboards/uid/{DASH_UID}")["dashboard"]
    for key in ("id", "version"):
        dash.pop(key, None)
    with open(os.path.join(HERE, "dashboard.json"), "w", encoding="utf-8") as f:
        json.dump(dash, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        zbx.login()
        zabbix_items()
        datasource(zabbix_reader())
        dashboard()
        alerting()
        print("ok")
    elif cmd == "dashboard":
        dashboard()
    elif cmd == "alert-test":
        alerting(0.001, "1m")
    elif cmd == "alert-prod":
        alerting()
    elif cmd == "export":
        export()
