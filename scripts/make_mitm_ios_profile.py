#!/usr/bin/env python3
"""Create iOS .mobileconfig for mitmproxy cert (easier than .cer on iPhone)."""
from __future__ import annotations

import base64
import plistlib
import uuid
from pathlib import Path

HOME = Path.home()
CER = HOME / ".mitmproxy" / "mitmproxy-ca-cert.cer"
OUT_DIRS = [
    HOME / "OneDrive" / "デスクトップ",
    Path.home() / "Desktop",
]

def main() -> int:
    if not CER.exists():
        print("ERROR: run start_mitm_capture.ps1 first")
        return 1

    cert_data = CER.read_bytes()
    payload_uuid = str(uuid.uuid4())
    profile_uuid = str(uuid.uuid4())

    mobileconfig = {
        "PayloadContent": [
            {
                "PayloadCertificateFileName": "mitmproxy-ca-cert.cer",
                "PayloadContent": cert_data,
                "PayloadDescription": "mitmproxy CA for p-town setup",
                "PayloadDisplayName": "mitmproxy",
                "PayloadIdentifier": "org.mitmproxy.cert",
                "PayloadType": "com.apple.security.root",
                "PayloadUUID": payload_uuid,
                "PayloadVersion": 1,
            }
        ],
        "PayloadDisplayName": "mitmproxy",
        "PayloadIdentifier": "org.mitmproxy.profile",
        "PayloadRemovalDisallowed": False,
        "PayloadType": "Configuration",
        "PayloadUUID": profile_uuid,
        "PayloadVersion": 1,
    }

    data = plistlib.dumps(mobileconfig)
    written = 0
    for d in OUT_DIRS:
        if not d.exists():
            continue
        out = d / "mitmproxy-iphone.mobileconfig"
        out.write_bytes(data)
        print(f"Created: {out}")
        written += 1

    if not written:
        print("ERROR: desktop not found")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
