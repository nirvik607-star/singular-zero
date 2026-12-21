import argparse
from pathlib import Path
import sys


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--reduced",action="store_true")
    p.add_argument("--loopback-port",type=int)
    p.add_argument("--model")
    p.add_argument("--check-codex",action="store_true")
    p.add_argument("--recoverable",action="store_true")
    p.add_argument("--trace",action="store_true",help="Arm one 5-minute memory-only trace on the next mic tap")
    launch = p.add_mutually_exclusive_group()
    launch.add_argument("--ready",action="store_true",help="Open practice with the microphone off")
    launch.add_argument("--listen",action="store_true",help="Open top bar with local listening")
    launch.add_argument("--bar",action="store_true",help="Open top bar with microphone off")
    p.add_argument("--idle",type=int,choices=range(10,301),metavar="10..300",default=45)
    args = p.parse_args()
    if args.trace and (not args.bar or args.check_codex or args.loopback_port):
        p.error("--trace requires a muted local --bar start")
    if args.listen and (args.loopback_port or args.check_codex):
        p.error("--listen is local only")
    if args.check_codex:
        import subprocess,time
        print("Read only. Focus one empty Codex editor within five seconds.",flush=True)
        time.sleep(5)
        try:
            r = subprocess.run([sys.executable,"-B","-c","from windows import inspect_codex; print(inspect_codex())"],
                               cwd=Path(__file__).parent,timeout=4,capture_output=True,text=True)
            if not r.returncode:
                print(r.stdout.strip())
                return
        except subprocess.TimeoutExpired:
            pass
        sys.exit("Observation unavailable · manual review only")
    from windows import Guard
    from studio import Studio,QApplication,Writer
    from recovery import Slot
    app = QApplication([])
    guard = Guard()
    if args.listen or args.bar:
        from bar import Bar
        from trial_trace import Trial
        host = Bar(guard=guard,reduced=args.reduced,idle=args.idle,trial=Trial() if args.trace else None)
        host.show()
        host.prepare_test(args.listen)
        return app.exec()
    host = Studio(guard=guard,reduced=args.reduced,writer=Writer(args.loopback_port,args.model),
                  slot=Slot() if args.recoverable else None,idle=args.idle)
    host.compact()
    host.show()
    if args.ready or args.listen:
        host.prepare_test(args.listen)
    return app.exec()


if __name__=="__main__":
    sys.exit(main())
