"""Imita homr: stessi messaggi su stderr, stesso nome del file di uscita."""

import os
import sys
import time
from pathlib import Path


def log(text):
    print(text, file=sys.stderr, flush=True)


mode, *images = sys.argv[1:]
if mode == "fallback":
    log("Going on without GPU support")
for number, image in enumerate(images):
    assert Path(image).is_file() and not os.path.isabs(image)
    log(f"Processing {image}")
    if mode == "slow":
        time.sleep(60)
    if mode == "crash":
        log(f"An error occurred while processing {image}: boom")
        sys.exit(1)
    if mode == "empty" or (mode == "first-empty" and number == 0):
        log(f"Skipping empty page ({image}): No staffs found")
        continue
    log(f"Finished {image}")
if mode == "empty":
    sys.exit(2)
Path(images[0]).with_suffix(".musicxml").write_text(" ".join(images), encoding="utf-8")
