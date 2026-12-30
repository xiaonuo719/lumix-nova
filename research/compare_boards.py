"""Compare public Panasonic kernel board metadata without extracting archives."""
import hashlib
from pathlib import Path
import sys
import tarfile


def read(path, board):
    root = "linux-4.19.124/arch/arm64/"
    files = {"config": root + f"configs/pvc04v_{board}_defconfig"}
    for suffix in (".dts", ".dtsi", "-gpio.h"):
        files[suffix] = root + "boot/dts/socionext/pvc04v-" + board + suffix
    with path.open("rb") as f:
        print(board, hashlib.file_digest(f, "sha256").hexdigest())
    result = {}
    with tarfile.open(path, "r|gz") as archive:
        for entry in archive:
            if entry.name in files.values() and entry.isfile() and entry.size < 2000000:
                raw = archive.extractfile(entry).read()
                result[entry.name] = raw.replace(board.encode(), b"MODEL").splitlines()
    return {k: result[name] for k, name in files.items()}


if __name__ == "__main__":
    a = read(Path(sys.argv[1]), "MC8223X")
    b = read(Path(sys.argv[2]), "MC8259")
    for name in a:
        print(name, "identical" if a[name] == b[name] else "different")
    configs = [[x for x in d["config"] if b"CONFIG_" in x] for d in (a, b)]
    for i, entries in enumerate(configs):
        print("unique", i, [x.decode() for x in entries if x not in configs[1-i]])
    shared = [[x for x in entries if x in configs[1-i]] for i, entries in enumerate(configs)]
    print("common config lines", len(shared[0]), "same order", shared[0] == shared[1])
