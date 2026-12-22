"""Offline dependency check for the frozen G0 1221.6 preview.
DEPRECATED: Use windows/adapter/doctor_v2.py (or `python -B -m zero_core.app --doctor`)
for the Stage 0 Windows 11 Gemini + oriel v0.1.3 environment check.
No installer, desktop access, device enumeration or capture.
"""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
LOCAL=ROOT/".local"
HOST=Path(os.environ.get("ZERO_VENV",ROOT/".venv"))/"Scripts/python.exe"
STT=Path(os.environ["ZERO_VOICE_VENV"])/"Scripts/python.exe" if os.environ.get("ZERO_VOICE_VENV") else HOST


def check():
    missing=[]
    def report(name,ok,optional=False):
        print(("ok" if ok else "optional unavailable" if optional else "FAILED"),name)
        if not ok and not optional:
            missing.append(name)
    def run(name,exe,*args):
        try:
            p=subprocess.run([str(exe),"-B",*args],cwd=HERE,capture_output=True,timeout=12,
                             env=dict(os.environ,QT_QPA_PLATFORM="offscreen"))
            report(name,p.returncode==0 and p.stdout.strip()==b"ready")
        except (OSError,subprocess.TimeoutExpired):
            report(name,False)
    for file,digest in [
        ("OpenDive-LICENSE.txt","0E9F947FDE9CFCE1A29B679842C7AE8D57F905A95D367957209F173EF9A37814"),
        ("opendive.js","806876F847452D443214FA3ED2D8E4E4C3907D5F0028F7F8CAB9AC7AD4E1FC19")]:
        path=HERE/"upstream"/file
        report(file,path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest().upper()==digest)
    if not missing:
        run("Qt, JavaScript and intent parser",HOST,"-c",
            "from bar import QApplication,Requests; a=QApplication([]); "
            "assert a.platformName()=='offscreen' and Requests().parse('please open a browser').kind=='browser'; print('ready')")
    report("windowless launcher",HOST.with_name("pythonw.exe").is_file())
    run("Windows executor and UI Automation",Path(sys._base_executable).with_name("python.exe"),
        "-I","-S",str(HERE/"target.py"),"--self-test")
    run("sherpa-onnx, NumPy and audio package",STT,"-c",
        "import voice,importlib.util; assert importlib.util.find_spec('sounddevice'); print('ready')")
    for file in ("encoder.int8.onnx","decoder.int8.onnx","joiner.int8.onnx","tokens.txt"):
        path=LOCAL/"int8"/file
        report("Parakeet "+file,path.is_file() and path.stat().st_size>0)
    report("Silero VAD",(LOCAL/"silero_vad_v6.2.3.onnx").is_file())
    report("Comet browser",(Path(os.environ["LOCALAPPDATA"])/"Perplexity/Comet/Application/comet.exe").is_file(),optional=True)
    import semantic
    report("llama.cpp and Gemma files",semantic.MODEL.is_file() and semantic.EXE.is_file(),True)
    report("local classifier memory check",semantic.available(),True)
    return int(bool(missing))


if __name__=="__main__":
    sys.exit(check())
