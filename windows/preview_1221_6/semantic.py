"""Local advisory classifier. Its only possible outputs select a clarification."""
from pathlib import Path
import os
import re
import json
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT/".local/llama/llama-completion.exe"
_MODEL_PATH = os.environ.get("ZERO_LOCAL_MODEL", "").strip()
MODEL = Path(_MODEL_PATH) if _MODEL_PATH else Path("")
PROMPT = ("What would the person like help with? Choose the closest topic by meaning, "
          "even when phrased indirectly. Return just its letter. B = browsing, going online or "
          "accessing the web. D = placing words in an input field, writing a message or dictation. "
          "R = recoloring letters. P = composing AI instructions. W = arranging app windows. "
          "N = unrelated, negated, unsafe or ambiguous. User: ")
OPTIONS = {
    "B":"Open Comet? Say “open it”",
    "D":"Which words? Say “the words are…”",
    "R":"Chat color unavailable · preview only",
    "P":"What’s the goal? Say “my goal is…”",
    "W":"Which app? Try “maximize Codex”",
}


def available():
    try:
        import psutil
    except ImportError:
        return False
    return (bool(_MODEL_PATH) and EXE.is_file() and MODEL.is_file()
            and psutil.virtual_memory().available>3500*1024*1024)


def args():
    return ["-m",str(MODEL),"--offline","--no-display-prompt","--no-warmup","-dev","none",
            "-ngl","0","-t","4","-tb","4","-c","768","-n","3","--temp","0",
            "--color","off","--conversation","--single-turn",
            "--grammar",'root ::= [BDRPWN]']


def question(text):
    return (PROMPT + json.dumps(text[:384],ensure_ascii=True)+"\n").encode()


def label(data):
    match = re.fullmatch(rb"\s*>?\s*([BDRPWN])\s*(?:\[end of text\])?\s*",data)
    return match[1].decode() if match else "N"


def clean_env():
    return {k:v for k,v in os.environ.items() if not k.upper().startswith(("LLAMA_", "HF_", "GGML_"))}


if __name__=="__main__":
    cases = [
        ("I need somewhere to surf the internet","B"),
        ("Put my exact words into that message box","D"),
        ("Could those letters be crimson instead","R"),
        ("Help me formulate an instruction for my coding assistant","P"),
        ("Don't bring up a browser","N"),
        ("The cake has cooled off","N")]
    times=[]
    errors=0
    for i,(s,want) in enumerate(cases):
        if not available():
            raise SystemExit("Insufficient free memory or runtime unavailable")
        start = time.monotonic()
        try:
            p=subprocess.run([str(EXE),*args()],input=question(s),capture_output=True,
                             env=clean_env(),timeout=18)
            got=label(p.stdout) if p.returncode==0 and p.stdout.strip() else "error"
        except subprocess.TimeoutExpired:
            got="timeout"
        times.append(round((time.monotonic()-start)*1000))
        errors+=int(got!=want)
        print(i,got,want,times[-1],flush=True)
    print("cold local process n",len(times),"errors",errors,"p50/p95 ms",sorted(times)[2],max(times))
    raise SystemExit(int(bool(errors)))
