"""Compose a bounded intent from speech. Keep target tokens out of literal rewriting."""
from pathlib import Path
import re
from PySide6.QtQml import QJSEngine
from engine import plan, Intent, clean, DANGER, APP, APPS
from copilot import direct


class Requests:
    def __init__(self):
        self.js=QJSEngine()
        source=Path(__file__).with_name("upstream")/"opendive.js"
        result=self.js.evaluate(source.read_text(encoding="utf-8-sig"))
        if result.isError():
            raise RuntimeError("OpenDive module failed validation")

    def call(self,name,*args):
        result=self.js.globalObject().property(name).call([self.js.toScriptValue(a) for a in args])
        if result.isError():
            raise RuntimeError("Upstream helper failed")
        return result.toVariant()

    def position(self,area):
        return self.call("placeZero",area.x(),area.y(),area.width(),area.height())

    def parse(self,raw):
        raw=self.call("withoutCommandPrefix",raw.lstrip())
        raw=re.sub(r"^(?:(?:would|will|could|can) you(?: mind)?|i(?:'d| would) like (?:you )?to|i need you to|please)[, ]+",
                   "",raw,count=1,flags=re.I)
        gerunds={"entering":"enter","typing":"type","opening":"open","writing":"write","putting":"put",
                 "launching":"launch","bringing":"bring","drafting":"draft","switching":"switch"}
        raw=re.sub(r"^("+ "|".join(gerunds) +r")(?= )",lambda m:gerunds[m[1].casefold()],raw,flags=re.I)
        s=clean(self.call("trimSentence",raw))
        if re.match(r"(?:type|dictate) literally ",raw,re.I):
            return plan(raw)
        if re.search(DANGER,s) or re.search(r"\b(?:don't|do not|never|instead|except|cancel|stop|avoid|unless)\b",s):
            return Intent()
        if self.call("followUp",raw):
            return Intent(kind="followup")
        if re.fullmatch(r"(?:what|who|which (?:app|agent|window)) needs (?:my )?attention|check (?:my )?(?:agents|coding windows)",s):
            return Intent(kind="attention")
        authored=re.fullmatch(r"(?:type|compose|prepare|generate) (?:a |an )?(?:detailed |coding )?prompt (?:to|for|about|that) (.+)",raw,re.I)
        if authored:
            return Intent(kind="author",value=authored[1])
        capability=direct(s)
        if capability:
            return capability
        here=re.fullmatch(r"(?:snap|move|put) (?:this|it|the current|the active)(?: window)? (?:to )?(?:the )?(left|right)(?: half| side)?",s)
        if here:
            return Intent(layout="snap "+here[1])
        size=re.fullmatch(r"(restore|maximi[sz]e) (?:the )?(?:"+APP+r"|this|the current|the active)(?: window)?",s)
        if size:
            return Intent(APPS.get(size[2],""),layout="normal" if size[1]=="restore" else "maximize")
        focus=re.fullmatch(r"(?:bring|put|get) (?:the )?"+APP+r"(?: window)? (?:forward|in front|to the front|to the foreground)",s)
        if focus:
            return Intent(APPS[focus[1]],layout="focus")
        snap=re.fullmatch(r"(?:snap|move|put) (?:the )?"+APP+r"(?: window)? (?:to )?(?:the )?(left|right)(?: half| side)?",s)
        if snap:
            return Intent(APPS[snap[1]],layout="snap "+snap[2])
        if re.fullmatch(r"(?:open|launch|show|start|bring|pull|fire|pop|get|give me|switch to|take me to)"
                        r"(?: up)? (?:(?:the|a|an|my|your|new|fresh|default|internet|web) )*"
                        r"(?:browser|comet|comet browser)(?: (?:app|window|up|for me))?(?:,? please)?",s):
            return Intent(kind="browser")
        if re.match(r"^(?:type|dictate|enter|insert|write|put) ",s):
            if re.search(r"\b(?:actually|and then|and (?:open|launch|click|press|run|switch|type|make|change))\b",s):
                return Intent()
            field=re.fullmatch(r"(?:type|enter|insert|write(?: out)?|put|dictate) (.+?) (?:in|into|inside) "
                               r"(?:(?:the|this|my|current|active) )?(?:(?:current|active) )?"
                               r"(?:chat|message|input|prompt|text)(?: (?:box|field|composer|area))?[.!?]?",raw,re.I|re.S)
            if field:
                if clean(field[1]) in ("it","this","that",""):
                    return Intent(kind="referent")
                return Intent(kind="literal",value=field[1])
            target=re.fullmatch(r"(?:type|enter|insert|write|put|dictate) (.+?) (?:in|into|inside) (?:the |my )?"+
                    APP+r"(?: (?:chat|message|input|prompt|text))?(?: (?:box|field|composer))?[.!?]?", raw,re.I|re.S)
            if target and clean(target[1]) not in ("it","this","that") and not re.search(r"\b(?:actually|and then)\b",s):
                return Intent(APPS[clean(target[2])],kind="literal",value=target[1])
            quoted=re.fullmatch(r'(?:type|enter|insert|write|dictate) ["“](.+?)["”][.!?]?',raw,re.I|re.S)
            if quoted:
                return Intent(kind="literal",value=quoted[1])
            if re.search(r"\b(?:into|inside) | in (?:my|the|this|that) .*(?:app|window|chat|field|box)\b",s):
                return Intent(kind="referent")
        # Parakeet adds sentence punctuation to an unquoted spoken command.
        # Keep quoted, "literally", and multiword payloads verbatim.
        word = re.fullmatch(r"(type|dictate) ([^\W\d_]+)[.!?]",raw,re.I)
        return plan(raw[:-1] if word else raw)
