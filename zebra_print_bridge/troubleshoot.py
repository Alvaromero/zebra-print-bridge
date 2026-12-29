"""The viewer's "Not printing?" page: checks one printer from inside the running service.

Every check is a code with parameters, not a sentence, so the viewer can show it in the user's
language (`help.<code>` in static/i18n.js) with buttons for what can be fixed from there. The
command line counterpart, with the raw data, is diagnose.py. Nothing is printed.
"""

from . import diagnose
from .diagnose import FAIL, INFO, OK, WARN, ZEBRA_DRIVER

# What the viewer and the MCP server may send to a printer to fix it. A closed list on purpose.
COMMANDS = {"calibrate": "~JC", "resume": "~PS"}

# Error flags with their own advice; the rest share "flag_other", which names them.
KNOWN_FLAGS = ("media_out", "ribbon_out", "head_open", "paused")
LEVELS = (FAIL, WARN, OK, INFO)


def _check(code: str, level: str, actions=(), **params) -> dict:
    return {"code": code, "level": level, "actions": list(actions), "params": params}


def usb_checks(config: dict, sysfs: str = "/sys", dev: str = "/dev") -> list:
    """Problems of the Zebras plugged in by USB, whether or not the bridge can see them."""
    devices = diagnose.usb_devices(sysfs, dev)
    if devices and not config["usb"].get("enabled", True):
        return [_check("usb_off", WARN)]
    checks = []
    for device in devices:
        name = device["product"] or f"Zebra {device['product_id']}"
        interfaces = [i for i in device["interfaces"] if i["class"] == diagnose.PRINTER_CLASS]
        bound = [i for i in interfaces if i["driver"] == ZEBRA_DRIVER]
        if not bound:
            taken = any(i["driver"] for i in interfaces)
            checks.append(_check("usb_taken" if taken else "usb_no_driver", FAIL, ["recheck"], name=name))
        elif any(not (n["exists"] and n["readable"] and n["writable"]) for i in bound for n in i["nodes"]):
            checks.append(_check("usb_no_access", FAIL, ["recheck"], name=name))
    if devices and diagnose.cups_zebra_queues():
        checks.append(_check("cups_queue", WARN))
    return checks


def printer_checks(info, virtual: bool, status: dict) -> list:
    """What the printer itself answered (~HI and ~HQES)."""
    checks = [_check("virtual", WARN, name=info.name)] if virtual else []
    state = status.get("state")
    if state == "offline":
        code = "offline_network" if info.connection == "network" else "offline"
        checks.append(_check(code, FAIL, ["recheck"], name=info.name, error=status.get("error", "")))
    elif state == "no_response":
        checks.append(_check("no_response", WARN, ["test_label"], name=info.name))
    elif state == "unsupported":
        checks.append(_check("print_only", INFO, ["test_label"], name=info.name))
    elif state == "ready":
        checks.append(_check("ready", OK, ["test_label"], name=info.name))
    errors, warnings = status.get("errors") or [], status.get("warnings") or []
    for flag in KNOWN_FLAGS:
        if flag in errors:
            checks.append(_check(f"flag_{flag}", FAIL, ["resume" if flag == "paused" else "recheck"]))
    others = [flag for flag in errors if flag not in KNOWN_FLAGS]
    if others:
        checks.append(_check("flag_other", FAIL, ["recheck"], flags=diagnose.flag_labels(others)))
    if "need_calibrate" in warnings:
        checks.append(_check("flag_need_calibrate", WARN, ["calibrate"]))
    others = [flag for flag in warnings if flag != "need_calibrate"]
    if others:
        checks.append(_check("flag_warning", WARN, flags=diagnose.flag_labels(others)))
    return checks


def job_checks(jobs: list, uid: str) -> list:
    """Whether labels reach the bridge, and this printer, at all."""
    labels = [job for job in jobs if job["kind"] == "label"]
    mine = [job for job in labels if job["uid"] == uid]
    checks = []
    if labels and labels[-1]["uid"] != uid:
        checks.append(_check("other_printer", WARN, other=labels[-1]["printer"], time=labels[-1]["time"]))
    if not mine:
        return checks or [_check("no_labels", INFO)]
    last = mine[-1]
    if last["error"]:
        checks.append(_check("last_failed", FAIL, ["test_label"], error=last["error"], time=last["time"]))
        return checks
    checks.append(_check("last_sent", OK, time=last["time"]))
    if last["warnings"]:
        checks.append(_check("encoding", WARN, job_id=last["id"]))
    return checks


def run(server, uid: str = None, sysfs: str = "/sys", dev: str = "/dev") -> dict:
    """{"uid": the printer checked (None: there is none), "checks": worst first}."""
    checks = [
        _check("origin_pending", FAIL, ["allow_origin"], origin=entry["origin"]) for entry in server.origins.pending()
    ]
    denied = server.registry.settings.snapshot()["origins"]["denied"]
    checks += [_check("origin_denied", INFO, ["settings"], origin=origin) for origin in denied]
    checks += usb_checks(server.config, sysfs, dev)

    printers = {info.uid: info for info in server.registry.available()}
    if uid not in printers:
        default = server.registry.default()
        uid = default.uid if default else None
    virtual = {u: server.registry.label_settings(u)["virtual"] for u in printers}
    if all(virtual.values()):
        checks.append(_check("no_real_printer", FAIL, ["recheck", "settings"]))
    if uid is not None:
        status = server.status.refresh({uid}).get(uid, {})
        checks += printer_checks(printers[uid], virtual[uid], status)
        checks += job_checks(server.jobs.summaries(), uid)
    checks.sort(key=lambda check: LEVELS.index(check["level"]))  # stable: keeps the order above
    return {"uid": uid, "checks": checks}
