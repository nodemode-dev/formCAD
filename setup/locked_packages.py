import importlib.metadata
import re
import sys


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: locked_packages.py <lock file>")
    with open(sys.argv[1], encoding="utf-8") as handle:
        names = re.findall(r"^([A-Za-z0-9._-]+)==", handle.read(), re.M)
    if not names:
        sys.exit(f"[formCAD] error: no packages are listed in {sys.argv[1]}")
    for name in names:
        try:
            importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            print(f"[formCAD] {name} is in the lock file but not installed here, so its licence files are not copied", file=sys.stderr)
        else:
            print(name)


if __name__ == "__main__":
    main()
