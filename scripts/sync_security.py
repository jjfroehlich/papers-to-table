"""Package the canonical security module; --check is read-only."""
from pathlib import Path
import argparse
ROOT=Path(__file__).resolve().parents[1]
TARGETS=["app/backend/src/backend/app/_security.py", "tools/eval/paper_eval/_security.py", "tools/optimizer/paper_optimizer/_security.py", "skills/papers-to-table-agent-kit/scripts/_security.py"]
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--check",action="store_true");args=parser.parse_args()
    source=(ROOT/"shared/security.py").read_bytes()
    for relative in TARGETS:
        path=ROOT/relative
        if args.check:
            if not path.exists() or path.read_bytes()!=source: raise SystemExit("Security module drift: "+relative)
        else: path.write_bytes(source)
if __name__=="__main__":main()
