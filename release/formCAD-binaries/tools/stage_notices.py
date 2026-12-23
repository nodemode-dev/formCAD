#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fcbin

HERE = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser(description="write the notice files into a staged archive folder")
    ap.add_argument("--kind", choices=fcbin.all_kinds(), required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--release", required=True, type=fcbin.release_arg)
    ap.add_argument("--triple", choices=fcbin.TRIPLES, required=True)
    ap.add_argument("--strict", action="store_true", help="stop when a shared library has no row in the library table")
    args = ap.parse_args()
    stage = Path(args.stage)
    unknown = fcbin.write_notices(args.kind, stage, args.release, args.triple, HERE)
    print(f"notices written into {stage}")
    if unknown:
        text = f"{len(unknown)} shared libraries have no row in templates/{fcbin.spec_of(args.kind)['libraries']}; add them before this release is published: {', '.join(unknown)}"
        if args.strict:
            sys.exit(text)
        print(f"::warning::{text}")


if __name__ == "__main__":
    main()
