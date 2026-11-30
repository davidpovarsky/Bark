#!/usr/bin/env python3
"""Switch the generated iTorah Xcode project to Apple automatic signing for portal provisioning.
Run only after the normal integration and iTorah identity overlays.
"""
import re
from pathlib import Path
p=Path(__file__).resolve().parents[2]/"Bark.xcodeproj/project.pbxproj"
s=p.read_text()
assert "com.itorah.shortcuts.hub;" in s
assert s.count("CODE_SIGN_STYLE = Manual;") >= 8
s=s.replace("CODE_SIGN_STYLE = Manual;","CODE_SIGN_STYLE = Automatic;")
s=s.replace("ProvisioningStyle = Manual;","ProvisioningStyle = Automatic;")
s=re.sub(r'(?m)^\s*(?:"PROVISIONING_PROFILE_SPECIFIER\[[^"]+\]"|PROVISIONING_PROFILE_SPECIFIER|PROVISIONING_PROFILE)\s*=\s*[^;]*;', '', s)
s=re.sub(r'(?m)^\s*(?:"CODE_SIGN_IDENTITY\[[^"]+\]"|CODE_SIGN_IDENTITY)\s*=\s*[^;]*;', '', s)
p.write_text(s)
print("Automatic signing configured in generated project; Xcode must provision real IDs/profiles.")
