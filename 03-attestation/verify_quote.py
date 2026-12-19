"""
03-attestation / verify_quote.py
================================

CONCEPTUAL DEMO: how a client verifies an Intel TDX attestation quote before
trusting a NEAR AI Private TEE with user data.

    pip install -r requirements.txt
    python verify_quote.py            # valid quote   -> "Verified Secure"
    python verify_quote.py --tamper   # modified quote -> rejected

THE PROBLEM
  NEAR AI says "your prompt runs inside a confidential VM that nobody, not even
  the cloud operator, can see into." Why should you believe that? You shouldn't
  have to. You VERIFY it.

THE IDEA
  An Intel TDX CPU can produce a signed "quote": a hardware-backed statement
  that says
     "I am a genuine Intel TDX CPU, and the VM I'm running has exactly
      THIS code measurement (MRTD/RTMRs), and it put THIS data (REPORT_DATA)
      in the report."
  The signature chains up to Intel's root certificate. If the chain checks out
  and the measurement matches the code you expect, you know what is running and
  where.

WHAT THIS SCRIPT DOES (real flow -> our simplified mock)
  1. Parse the quote's binary layout (header + TD report body). This mirrors
     the real TDX v4 quote format.
  2. Verify the signature chain:
       real: Intel Root CA -> PCK Platform CA -> PCK cert -> Quoting Enclave
             report -> attestation key
       mock: "Intel root" key -> attestation key   (one hop instead of four)
  3. Verify the attestation key's ECDSA-P256 signature over header + body.
  4. Check REPORT_DATA contains SHA-256(our nonce). This proves the quote is
     FRESH (not replayed from yesterday) and bound to this session.
  5. Check MRTD matches a known-good build measurement (an allowlist).
  6. All pass -> show the badge.

IN PRODUCTION: don't hand-roll this. Use Intel's DCAP Quote Verification
Library, or the verification tooling/endpoints NEAR AI provides, and pin
Intel's real root CA and check TCB status and revocation (CRLs). This file
exists so you understand what those tools are doing for you.
"""

import argparse
import hashlib
import os
import struct
import sys
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)

# ---------------------------------------------------------------------------
# TDX quote v4 layout (sizes in bytes)
# ---------------------------------------------------------------------------
HEADER_FMT = "<HHIHH16s20s"  # version, att_key_type, tee_type, qe_svn, pce_svn, qe_vendor_id, user_data
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 48
TD_REPORT_FIELDS = [  # (name, size): TD Report Body, 584 bytes total
    ("tee_tcb_svn", 16), ("mrseam", 48), ("mrsignerseam", 48),
    ("seam_attributes", 8), ("td_attributes", 8), ("xfam", 8),
    ("mrtd", 48), ("mrconfigid", 48), ("mrowner", 48), ("mrownerconfig", 48),
    ("rtmr0", 48), ("rtmr1", 48), ("rtmr2", 48), ("rtmr3", 48),
    ("report_data", 64),
]
TD_REPORT_SIZE = sum(size for _, size in TD_REPORT_FIELDS)  # 584
TEE_TYPE_TDX = 0x81
ATT_KEY_ECDSA_P256 = 2


@dataclass
class ParsedQuote:
    version: int
    att_key_type: int
    tee_type: int
    td_report: dict
    signed_bytes: bytes      # header + body: the bytes the signature covers
    signature: bytes         # 64 bytes, raw r||s
    attestation_key: bytes   # 64 bytes, raw x||y (uncompressed P-256 point minus 0x04)
    cert_data: bytes         # mock: root signature over attestation_key


# ---------------------------------------------------------------------------
# Small crypto helpers. TDX uses raw 64-byte r||s signatures, not DER.
# ---------------------------------------------------------------------------
def _sign_raw(priv: ec.EllipticCurvePrivateKey, data: bytes) -> bytes:
    r, s = decode_dss_signature(priv.sign(data, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _verify_raw(pub: ec.EllipticCurvePublicKey, sig: bytes, data: bytes) -> bool:
    der = encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
    try:
        pub.verify(der, data, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def _pub_raw(pub: ec.EllipticCurvePublicKey) -> bytes:
    return pub.public_numbers().x.to_bytes(32, "big") + pub.public_numbers().y.to_bytes(32, "big")


def _pub_from_raw(raw: bytes) -> ec.EllipticCurvePublicKey:
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04" + raw)


# ---------------------------------------------------------------------------
# MOCK "hardware" side. In reality the CPU and Intel's Quoting Enclave do this.
# We fake it so the demo runs on any laptop.
# ---------------------------------------------------------------------------
def make_mock_quote(intel_root: ec.EllipticCurvePrivateKey, mrtd: bytes, nonce: bytes) -> bytes:
    att_key = ec.generate_private_key(ec.SECP256R1())  # per-platform attestation key
    att_pub = _pub_raw(att_key.public_key())

    header = struct.pack(
        HEADER_FMT, 4, ATT_KEY_ECDSA_P256, TEE_TYPE_TDX, 0, 0,
        bytes.fromhex("939a7233f79c4ca9940a0db3957f0607"),  # Intel's QE vendor id
        b"\x00" * 20,
    )
    fields = {name: b"\x00" * size for name, size in TD_REPORT_FIELDS}
    fields["mrtd"] = mrtd
    # The workload inside the TEE puts hash(nonce) into REPORT_DATA. That binds
    # this quote to OUR request.
    fields["report_data"] = hashlib.sha256(nonce).digest() + b"\x00" * 32
    body = b"".join(fields[name] for name, _ in TD_REPORT_FIELDS)

    signature = _sign_raw(att_key, header + body)
    cert_data = _sign_raw(intel_root, att_pub)  # mock one-hop "cert chain"
    sig_section = signature + att_pub + cert_data
    return header + body + struct.pack("<I", len(sig_section)) + sig_section


# ---------------------------------------------------------------------------
# VERIFIER side: this is the part your client app does.
# ---------------------------------------------------------------------------
def parse_quote(raw: bytes) -> ParsedQuote:
    if len(raw) < HEADER_SIZE + TD_REPORT_SIZE + 4:
        raise ValueError("quote too short")
    version, att_key_type, tee_type, _qe_svn, _pce_svn, _vendor, _user = struct.unpack_from(HEADER_FMT, raw, 0)

    td_report, off = {}, HEADER_SIZE
    for name, size in TD_REPORT_FIELDS:
        td_report[name] = raw[off:off + size]
        off += size

    (sig_len,) = struct.unpack_from("<I", raw, off)
    sig_section = raw[off + 4: off + 4 + sig_len]
    if len(sig_section) != sig_len or sig_len < 128:
        raise ValueError("truncated signature section")

    return ParsedQuote(
        version=version,
        att_key_type=att_key_type,
        tee_type=tee_type,
        td_report=td_report,
        signed_bytes=raw[:HEADER_SIZE + TD_REPORT_SIZE],
        signature=sig_section[:64],
        attestation_key=sig_section[64:128],
        cert_data=sig_section[128:],
    )


def verify_quote(raw: bytes, trusted_root: ec.EllipticCurvePublicKey,
                 expected_mrtds: set, nonce: bytes) -> bool:
    q = parse_quote(raw)
    checks = []

    # 1. Is this a TDX quote we understand?
    checks.append(("Quote format is TDX v4 / ECDSA-P256",
                   q.version == 4 and q.tee_type == TEE_TYPE_TDX and q.att_key_type == ATT_KEY_ECDSA_P256))

    # 2. Does the attestation key chain back to the (pinned) Intel root?
    #    The root key is pinned in our code and never taken from the quote.
    #    Otherwise an attacker would just ship their own root.
    checks.append(("Attestation key chains to trusted Intel root",
                   _verify_raw(trusted_root, q.cert_data, q.attestation_key)))

    # 3. Did that attestation key sign THIS header + body? Flipping a single
    #    bit anywhere in the measured fields breaks this.
    checks.append(("Quote signature valid over header + TD report",
                   _verify_raw(_pub_from_raw(q.attestation_key), q.signature, q.signed_bytes)))

    # 4. Freshness: REPORT_DATA must contain hash(our nonce).
    checks.append(("REPORT_DATA binds our nonce (fresh, not replayed)",
                   q.td_report["report_data"][:32] == hashlib.sha256(nonce).digest()))

    # 5. Is the VM running code we actually trust? A genuine TEE running the
    #    WRONG code is still untrustworthy.
    checks.append(("MRTD matches a known-good build",
                   q.td_report["mrtd"] in expected_mrtds))

    print("\nTDX attestation checks")
    print("-" * 56)
    for label, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print(f"  MRTD: {q.td_report['mrtd'].hex()[:32]}...")
    return all(ok for _, ok in checks)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--tamper", action="store_true", help="flip a byte in MRTD to simulate a modified VM")
    args = ap.parse_args()

    # Setup (mock): Intel's root key, and the measurement of the build we trust.
    # In production, the MRTD allowlist comes from a reproducible build of the
    # serving stack, published by NEAR AI.
    intel_root = ec.generate_private_key(ec.SECP256R1())
    trusted_mrtd = hashlib.sha384(b"nearai-private-inference-image-v1").digest()

    # The client picks a fresh random nonce for every attestation request.
    nonce = os.urandom(32)

    quote = bytearray(make_mock_quote(intel_root, trusted_mrtd, nonce))
    if args.tamper:
        mrtd_offset = HEADER_SIZE + sum(s for n, s in TD_REPORT_FIELDS[:TD_REPORT_FIELDS.index(("mrtd", 48))])
        quote[mrtd_offset] ^= 0xFF
        print("(!) Tampered with MRTD byte 0, simulating a modified VM image")

    ok = verify_quote(bytes(quote), intel_root.public_key(), {trusted_mrtd}, nonce)

    print()
    if ok:
        print("  ╔══════════════════════════════════════╗")
        print("  ║   ✅  VERIFIED SECURE · Intel TDX     ║")
        print("  ║   Safe to send prompts to this TEE   ║")
        print("  ╚══════════════════════════════════════╝")
    else:
        print("  ❌  ATTESTATION FAILED. Do NOT send user data to this endpoint.")
        sys.exit(1)


if __name__ == "__main__":
    main()
