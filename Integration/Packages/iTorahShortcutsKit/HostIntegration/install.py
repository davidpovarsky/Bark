#!/usr/bin/env python3
"""Install the single generated App Intents binding into a host app source directory."""
import argparse
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("destination",type=Path)
a=p.parse_args()
a.destination.mkdir(parents=True,exist_ok=True)
source=Path(__file__).with_name("HostBindings.swift.template")
out=a.destination/"HostBindings.swift"
if out.exists() and not out.read_text().startswith("// GENERATED from iTorahShortcutsKit/"):
    raise SystemExit("Refusing to overwrite a non-generated host binding")
out.write_bytes(source.read_bytes())
print(out)
