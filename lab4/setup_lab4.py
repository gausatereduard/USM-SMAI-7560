"""Lab 4: build the Zabbix configuration through the API (re-runnable: old objects are recreated).

Usage: python setup_lab4.py            -> template, host, graph, dashboard, triggers, action
       python setup_lab4.py test-on    -> lower thresholds on the host to fire the combined trigger
       python setup_lab4.py test-off   -> restore template thresholds
       python setup_lab4.py export     -> template XML and event/action journal next to this file
"""
import json
import os
import sys
import time

import zbx

HERE = os.path.dirname(os.path.abspath(__file__))
T = "Template IT-System-Monitoring"
HOST = "linux-agent"
DASH = "IT-System-Monitoring"
ACTION = "Notify: CPU and RAM high"
COMBINED = "CPU load and RAM usage are high"

AGENT, CALC, DEPENDENT = 0, 15, 18
FLOAT, TEXT, UINT = 0, 4, 3


def recreate():
    for d in zbx.call("dashboard.get", {"filter": {"name": DASH}, "output": ["dashboardid"]}):
        zbx.call("dashboard.delete", [d["dashboardid"]])
    for a in zbx.call("action.get", {"filter": {"name": ACTION}, "output": ["actionid"]}):
        zbx.call("action.delete", [a["actionid"]])
    if (h := zbx.one("host.get", {"host": HOST}, "hostid")):
        zbx.call("host.delete", [h])
    if (t := zbx.one("template.get", {"host": T}, "templateid")):
        zbx.call("template.delete", [t])


def item(name, key, units="", value_type=FLOAT, delay="30s", **extra):
    return {"name": name, "key_": key, "type": AGENT, "value_type": value_type,
            "units": units, "delay": delay, **extra}


def pre(kind, params=""):
    return {"type": kind, "params": params, "error_handler": 0, "error_handler_params": ""}


TOP5_JS = """var p = JSON.parse(value);
p.sort(function (a, b) { return b.rss - a.rss; });
return p.slice(0, 5).map(function (x, i) {
  return (i + 1) + '. ' + x.name + ' - ' + (x.rss / 1048576).toFixed(1) + ' MB RSS, ' + x.processes + ' proc';
}).join('\\n');"""


def build():
    tgroup = zbx.one("templategroup.get", {"name": "Templates/IT"}, "groupid") or \
        zbx.call("templategroup.create", {"name": "Templates/IT"})["groupids"][0]
    tid = zbx.call("template.create", {
        "host": T, "groups": [{"groupid": tgroup}],
        "description": "Lab 4: CPU, RAM, disk and network of a Linux host.",
        "macros": [{"macro": "{$CPU.LOAD.HIGH}", "value": "2"},
                   {"macro": "{$RAM.PUSED.HIGH}", "value": "80"}],
    })["templateids"][0]

    net = [pre(10), pre(1, "8")]  # bytes counter -> bits per second
    plain = [
        item("CPU Load (avg1)", "system.cpu.load[all,avg1]"),
        item("CPU Load (avg5)", "system.cpu.load[all,avg5]"),
        item("CPU Load (avg15)", "system.cpu.load[all,avg15]"),
        item("RAM Used %", "vm.memory.size[pused]", "%"),
        item("Disk Space Used % (/)", "vfs.fs.size[/,pused]", "%", delay="1m"),
        item("Network Traffic In (eth0)", "net.if.in[eth0]", "bps", UINT, preprocessing=net),
        item("Network Traffic Out (eth0)", "net.if.out[eth0]", "bps", UINT, preprocessing=net),
        item("Uptime (raw text)", "vfs.file.contents[/proc/uptime]", value_type=TEXT, delay="1m"),
        item("Processes (raw JSON)", "proc.get[,,,summary]", value_type=TEXT, delay="1m", history="1h"),
    ]
    ids = dict(zip([i["key_"] for i in plain],
                   zbx.call("item.create", [dict(i, hostid=tid) for i in plain])["itemids"]))

    zbx.call("item.create", [
        {"hostid": tid, "type": CALC, "value_type": FLOAT, "delay": "30s",
         "name": "RAM Used % / CPU Load (avg5)", "key_": "ram.cpu.ratio",
         "params": "last(//vm.memory.size[pused])/max(last(//system.cpu.load[all,avg5]),0.01)"},
        {"hostid": tid, "type": DEPENDENT, "master_itemid": ids["vfs.file.contents[/proc/uptime]"],
         "value_type": UINT, "units": "uptime", "name": "Uptime (seconds)", "key_": "uptime.seconds",
         "preprocessing": [pre(5, "^([0-9]+)\n\\1")]},
        {"hostid": tid, "type": DEPENDENT, "master_itemid": ids["proc.get[,,,summary]"],
         "value_type": TEXT, "name": "Top 5 processes by memory", "key_": "proc.top5",
         "preprocessing": [pre(21, TOP5_JS)]},
    ])

    cpu1 = f"/{T}/system.cpu.load[all,avg1]"
    zbx.call("trigger.create", [
        {"description": "High load", "priority": 2,
         "expression": f"avg({cpu1},5m)>2"},
        {"description": COMBINED, "priority": 4,
         "expression": f"(avg({cpu1},5m)>{{$CPU.LOAD.HIGH}} or last(/{T}/system.cpu.load[all,avg5])>{{$CPU.LOAD.HIGH}})"
                       f" and last(/{T}/vm.memory.size[pused])>{{$RAM.PUSED.HIGH}}"},
    ])
    zbx.call("graph.create", {
        "name": "CPU load and RAM usage", "width": 900, "height": 250,
        "gitems": [
            {"itemid": ids["system.cpu.load[all,avg1]"], "color": "1E88E5", "yaxisside": 0, "drawtype": 0},
            {"itemid": ids["system.cpu.load[all,avg5]"], "color": "43A047", "yaxisside": 0, "drawtype": 0},
            {"itemid": ids["vm.memory.size[pused]"], "color": "E53935", "yaxisside": 1, "drawtype": 0},
        ],
    })

    hgroup = zbx.one("hostgroup.get", {"name": "Linux servers"}, "groupid")
    hid = zbx.call("host.create", {
        "host": HOST, "groups": [{"groupid": hgroup}], "templates": [{"templateid": tid}],
        "interfaces": [{"type": 1, "main": 1, "useip": 0, "ip": "", "dns": HOST, "port": "10050"}],
    })["hostids"][0]
    return tid, hid


def notifications():
    mt = zbx.one("mediatype.get", {"name": "Email"}, "mediatypeid")
    zbx.call("mediatype.update", {"mediatypeid": mt, "status": 0, "smtp_server": "mailpit", "smtp_port": 1025,
                                  "smtp_helo": "zabbix.lab", "smtp_email": "zabbix@lab.local"})
    admin = zbx.one("user.get", {"username": "Admin"}, "userid")
    zbx.call("user.update", {"userid": admin, "medias": [
        {"mediatypeid": mt, "sendto": ["admin@lab.local"], "active": 0, "severity": 63,
         "period": "1-7,00:00-24:00"}]})
    trig = zbx.call("trigger.get", {"host": HOST, "filter": {"description": COMBINED}, "output": ["triggerid"]})
    usrgrp = zbx.one("usergroup.get", {"name": "Zabbix administrators"}, "usrgrpid")
    zbx.call("action.create", {
        "name": ACTION, "eventsource": 0, "status": 0, "esc_period": "1h",
        "filter": {"evaltype": 0, "conditions": [
            {"conditiontype": 2, "operator": 0, "value": trig[0]["triggerid"]}]},
        "operations": [{"operationtype": 0, "opmessage_grp": [{"usrgrpid": usrgrp}],
                        "opmessage": {"default_msg": 1, "mediatypeid": mt}}],
        "recovery_operations": [{"operationtype": 11, "opmessage": {"default_msg": 1}}],
    })


def dashboard():
    graph = zbx.call("graph.get", {"hostids": zbx.one("host.get", {"host": HOST}, "hostid"),
                                   "filter": {"name": "CPU load and RAM usage"}, "output": ["graphid"]})[0]
    top5 = zbx.call("item.get", {"host": HOST, "filter": {"key_": "proc.top5"}, "output": ["itemid"]})[0]
    widgets = [
        {"type": "graph", "name": "CPU load and RAM usage", "x": 0, "y": 0, "width": 36, "height": 5,
         "fields": [{"type": 0, "name": "source_type", "value": 0},
                    {"type": 6, "name": "graphid.0", "value": graph["graphid"]}]},
        {"type": "itemhistory", "name": "Top 5 processes", "x": 36, "y": 0, "width": 36, "height": 5,
         "fields": [{"type": 1, "name": "columns.0.name", "value": "Top 5 processes by memory"},
                    {"type": 4, "name": "columns.0.itemid", "value": top5["itemid"]},
                    {"type": 0, "name": "show_lines", "value": 1}]},
        {"type": "problemsbysv", "name": "Alert summary", "x": 0, "y": 5, "width": 36, "height": 3,
         "fields": []},
        {"type": "actionlog", "name": "Actions", "x": 36, "y": 5, "width": 36, "height": 3, "fields": []},
        {"type": "problems", "name": "Problems", "x": 0, "y": 8, "width": 72, "height": 4, "fields": []},
    ]
    zbx.call("dashboard.create", {"name": DASH, "display_period": 30, "auto_start": 1,
                                  "pages": [{"widgets": widgets}]})


def set_test(on):
    hid = zbx.one("host.get", {"host": HOST}, "hostid")
    macros = [{"macro": "{$CPU.LOAD.HIGH}", "value": "0.05"}, {"macro": "{$RAM.PUSED.HIGH}", "value": "5"}]
    zbx.call("host.update", {"hostid": hid, "macros": macros if on else []})


def export():
    tid = zbx.one("template.get", {"host": T}, "templateid")
    xml = zbx.call("configuration.export", {"format": "xml", "options": {"templates": [tid]}})
    with open(os.path.join(HERE, "template-it-system-monitoring.xml"), "w", encoding="utf-8") as f:
        f.write(xml)
    events = zbx.call("event.get", {"output": ["eventid", "clock", "name", "value", "severity"],
                                    "source": 0, "object": 0, "sortfield": "clock", "sortorder": "ASC",
                                    "selectHosts": ["host"]})
    alerts = zbx.call("alert.get", {"output": ["clock", "eventid", "sendto", "subject", "status", "error"],
                                    "selectMediatypes": ["name"], "sortfield": "clock", "sortorder": "ASC"})
    lines = ["time (UTC)\tsource\tdetails"]
    for e in events:
        state = "PROBLEM" if e["value"] == "1" else "RESOLVED"
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(int(e['clock'])))}\tevent #{e['eventid']}"
                     f"\t{state} [{e['hosts'][0]['host'] if e['hosts'] else '-'}] {e['name']}")
    for a in alerts:
        status = {"0": "not sent", "1": "sent", "2": "failed", "3": "new"}[a["status"]]
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(int(a['clock'])))}\taction (event #{a['eventid']})"
                     f"\t{a['mediatypes'][0]['name'] if a['mediatypes'] else '-'} to {a['sendto']}: {a['subject']} ({status})")
    lines[1:] = sorted(lines[1:])
    with open(os.path.join(HERE, "events.tsv"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    zbx.login()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        recreate()
        print("template/host:", build())
        notifications()
        dashboard()
        print("ok")
    elif cmd in ("test-on", "test-off"):
        set_test(cmd == "test-on")
    elif cmd == "export":
        export()
    elif cmd == "dashboard":
        for d in zbx.call("dashboard.get", {"filter": {"name": DASH}, "output": ["dashboardid"]}):
            zbx.call("dashboard.delete", [d["dashboardid"]])
        dashboard()
