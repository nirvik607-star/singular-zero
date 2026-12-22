"""Scoped text-only driver for Oriel v0.1.3. A new lease is required for every effect."""
from __future__ import annotations

import hashlib
import re
from zero_core.platform_adapter import ActionResult

PIN = "350815098524e8407029e81ac61fd235709e64358893b64e08cc6c3dbb83d9f7"
TOOLS = {"tree", "text", "invoke", "set", "scroll", "focus"}
DENY = re.compile(r"\b(?:send|submit|allow|approve|confirm|yes|sign.?in|log.?in|pay|buy|purchase|delete|remove|"
                  r"discard|erase|password|security|credential|publish|share|install|grant|execute|upload|run|"
                  r"accept|authorize|reset|close|save|checkout|order|agree|transfer|post|clear|download)\b", re.I)
PRIVATE = re.compile(r"incognito|private browsing|inprivate|password|bitwarden|1password|keepass|credential|vault|"
                     r"windows security|sign.?in|authentication|keychain|jump master|zero ·", re.I)


def decode(tool, result):
    items = result.get("content", [])
    if result.get("isError") or len(items) != 1 or items[0].get("type") != "text":
        raise ValueError("unavailable_tool_result")
    # Preserve leading/trailing whitespace, particularly when checking emptiness.
    match = re.fullmatch(r"(.*)\n\(" + re.escape(tool) + r" took [0-9]+ ms\)", items[0]["text"], re.S)
    if not match:
        raise ValueError("unexpected_tool_output")
    return match[1]


def parse_tree(text, window):
    lines = text.split("\n")
    if not lines[0].startswith("window [" + window + "] ") or PRIVATE.search(lines[0]):
        raise ValueError("wrong_or_private_window")
    # The text protocol carries no element bounds. These rows are for semantic
    # addressing only and must never be used for hit testing or drawing.
    rows = [dict(n=1, role="window", label="Selected window", ref=window, x=0, y=0, w=1, h=1)]
    roles = {"tabitem":"tab", "text":"statictext", "edit":"textfield", "hyperlink":"link"}
    seen = set()
    for line in lines[1:]:
        match = re.fullmatch(r' *\[([a-z]{3}\d+)\] (\w+)(?: "([^"]*)")?(.*)', line)
        if not match:
            continue
        ref, role, label, flags = match.groups()
        if ref in seen:
            raise ValueError("ambiguous_reference")
        seen.add(ref)
        if "(password)" in flags or "(off screen)" in flags or PRIVATE.search(label or ""):
            continue
        if '"' in flags.split(' value="')[0]:
            continue
        name = roles.get(role.lower(), role.lower())
        if name not in {"tab","button","checkbox","combobox","radiobutton","link","menuitem","textfield",
                        "treeitem","listitem","statictext","document","pane","group","list","table"}:
            continue
        row = dict(n=len(rows)+1, ref=ref, role=name, label=(label or "")[:120], enabled="(disabled)" not in flags,
                   x=0, y=len(rows), w=1, h=1)
        state = re.sub(r' value=".*"', '', flags)
        position = re.search(r"\(scrolled (\d{1,3})%", state)
        if position:
            row["scroll_percent"] = int(position.group(1))
        if name == "checkbox":
            row["checked"] = "on" in flags.split()
        if name in {"tab", "listitem", "treeitem", "radiobutton"}:
            row["selected"] = "selected" in flags.split()
        rows.append(row)
    return rows


class OrielSession:
    """Carry only stable native refs from observation to approved action."""
    def __init__(self, rpc, window, guard=lambda: True, foreground=lambda: ""):
        if not window.isdecimal():
            raise ValueError("window_handle_required")
        self.rpc, self.window, self.guard, self.foreground = rpc, window, guard, foreground
        self.seq = 0
        self.signature = None
        self.rows = {}
        self.used = False
        self.readback = False
        self.reason = ""

    def observe(self):
        text = self.rpc("tree", {"window":self.window, "max_elements":140})
        rows = parse_tree(text, self.window)
        active = self.foreground() == self.window
        signature = hashlib.sha256(text.encode()).digest(), active
        if self.signature != signature:
            self.signature = signature
            self.seq += 1
        self.rows = {row["n"]:row for row in rows}
        return {"schema":"zero.uia.raw.v1", "table":"oriel", "frame_seq":self.seq,
                "window_id":self.window, "coordinate_space":"screen_points",
                "display":{"points":[1,150],"pixels":[1,150]}, "elements":rows,
                "focus":{"window":self.window, "element":1 if active else None, "frontmost":active},
                "app":{"frontmost":active}, "truncated":"(stopped at " in text}

    def is_interrupted(self):
        return (False, "") if self.guard() else (True, "USER_TAKEOVER")

    def is_sensitive_window(self):
        return not self.guard()

    def describe(self, step):
        row = self.rows.get(step.target)
        if not row or not row.get("enabled", True) or DENY.search(row["label"]):
            raise ValueError("protected_or_missing_target")
        name, role = step.action, row["role"]
        if name == "focus" and role == "window" and not step.args:
            return "focus", {"window":self.window}
        if name == "scroll" and (role == "window" or "scroll_percent" in row) and set(step.args) == {"direction"} and step.args["direction"] in ("up", "down"):
            args = {"window":self.window, "direction":step.args["direction"], "amount":"page", "changes":False}
            if role != "window":
                args["id"] = row["ref"]
            return "scroll", args
        if name == "activate" and not step.args and role in {"checkbox","tab","radiobutton","listitem","treeitem","button","link"} and row["label"]:
            return "invoke", {"id":row["ref"], "changes":False}
        if name == "type" and role == "textfield" and set(step.args) == {"text"}:
            value = step.args["text"]
            if isinstance(value, str) and 0 < len(value) <= 500 and value.isprintable():
                return "set", {"id":row["ref"], "value":value, "changes":False}
        raise ValueError("unsupported_or_unsafe_action")

    def act(self, step):
        if self.used or not self.guard():
            return ActionResult(False, "USER_STOP")
        self.used = True
        tool, args = self.describe(step)
        if tool == "set" and self.rpc("text", {"id":args["id"]}) != "":
            self.reason = "Field is not empty. Nothing written."
            return ActionResult(False, "FIELD_NOT_EMPTY")
        if not self.guard():
            return ActionResult(False, "USER_TAKEOVER")
        self.rpc(tool, args)
        if tool == "set":
            self.readback = self.rpc("text", {"id":args["id"]}) == args["value"]
        return ActionResult(True, "OK")

    def verify_effect(self, step, before, after):
        if before.window_id != after.window_id:
            return False
        if step.action == "focus":
            return after.focus["frontmost"] and not before.focus["frontmost"]
        old = before.get(step.target)
        new = next((r for r in after.elements if r.get("ref") == old.get("ref")), None)
        if step.action == "type":
            return bool(new and new["role"] == old["role"] and self.readback)
        if step.action == "scroll":
            def positions(scene):
                return {e["ref"]:e["scroll_percent"] for e in scene.elements if "scroll_percent" in e}
            a, b = positions(before), positions(after)
            ref = old["ref"]
            if step.target == 1 and len(a) == 1:
                ref = next(iter(a))
            direction = 1 if step.args["direction"] == "down" else -1
            return ref in a and ref in b and (b[ref]-a[ref])*direction > 0
        if step.action == "activate" and new:
            return any(k in old and k in new and old[k] != new[k] for k in ("checked","selected"))
        # New labels alone cannot prove a scroll, navigation or goal completion.
        return False
