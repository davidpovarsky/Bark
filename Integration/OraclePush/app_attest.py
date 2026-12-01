"""App Attest verification for the private iTorah TestFlight distribution.
No acceptance of unsigned clients; production trust anchor is pinned.
"""
import base64
import datetime as dt
import hashlib
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import cbor2
from asn1crypto import core
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from OpenSSL import crypto

APP_ID = "NA6HPWARQ2.com.itorah.shortcuts.hub"
ROOT = Path(__file__).with_name("Apple_App_Attestation_Root_CA.pem")
ROOT_SHA256 = "1cb9823ba28ba6ad2d33a006941de2ae4f513ef1d4e831b9f7e0fa7b6242c932"
RECEIPT_ROOT = Path(__file__).with_name("AppleRootCA-G3.pem")
RECEIPT_ROOT_SHA256 = "63343abfb89a6a03eb b57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179".replace(" ", "")
RECEIPT_SIGNER_OID = x509.ObjectIdentifier("1.2.840.113635.100.12.15")
RP_ID = hashlib.sha256(APP_ID.encode()).digest()
AAGUID = b"appattest" + bytes(7)

class InvalidProof(ValueError):
    pass

def need(condition):
    if not condition:
        raise InvalidProof("Invalid App Attest evidence")

def sha(data):
    return hashlib.sha256(data).digest()

def b64(value, max_len=65536):
    need(isinstance(value, str) and len(value) <= max_len * 2)
    raw = base64.b64decode(value, validate=True)
    need(0 < len(raw) <= max_len and base64.b64encode(raw).decode() == value)
    return raw

def decode_cbor(data):
    stream = io.BytesIO(data)
    value = cbor2.CBORDecoder(stream, read_size=1).decode()
    need(stream.read(1) == b"")
    return value

def root_certificate(root_path=ROOT):
    cert = x509.load_pem_x509_certificate(Path(root_path).read_bytes())
    if root_path == ROOT:
        need(cert.fingerprint(hashes.SHA256()).hex() == ROOT_SHA256)
    elif root_path == RECEIPT_ROOT:
        need(cert.fingerprint(hashes.SHA256()).hex() == RECEIPT_ROOT_SHA256)
    return cert

def validate_chain(chain, root_path=ROOT):
    need(isinstance(chain, list) and 2 <= len(chain) <= 4 and all(isinstance(c, bytes) for c in chain))
    store = crypto.X509Store()
    store.add_cert(crypto.X509.from_cryptography(root_certificate(root_path)))
    leaf, *intermediates = [crypto.load_certificate(crypto.FILETYPE_ASN1, c) for c in chain]
    crypto.X509StoreContext(store, leaf, intermediates).verify_certificate()
    cert = leaf.to_cryptography()
    need(not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
    key = cert.public_key()
    need(isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1))
    return cert, key

def point(key):
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

class Nonce(core.Sequence):
    _fields = [("nonce", core.OctetString, {"explicit": 1})]

class ReceiptAttribute(core.Sequence):
    _fields = [("type", core.Integer), ("version", core.Integer), ("value", core.OctetString)]

class ReceiptPayload(core.SetOf):
    _child_spec = ReceiptAttribute

def receipt_fields(payload):
    attributes = {}
    for field in ReceiptPayload.load(payload, strict=True):
        t = field["type"].native
        need(t not in attributes)
        attributes[t] = field["value"].native
    return attributes

def validate_receipt(receipt, leaf, client_hash, root_path=RECEIPT_ROOT):
    need(isinstance(receipt, bytes) and 0 < len(receipt) <= 32000)
    root_certificate(root_path)
    with TemporaryDirectory(prefix="itorah-attest-") as tmp:
        out = Path(tmp) / "receipt.payload"
        signer_path = Path(tmp) / "signer.pem"
        # Restrict trust to the exact pinned Apple root, not the OS CA store.
        proc = subprocess.run(["openssl", "cms", "-verify", "-binary", "-inform", "DER",
            "-CAfile", str(root_path), "-no-CApath", "-no-CAstore", "-purpose", "any",
            "-out", str(out), "-signer", str(signer_path)], input=receipt, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5)
        need(proc.returncode == 0)
        signers = x509.load_pem_x509_certificates(signer_path.read_bytes())
        need(len(signers) == 1)
        signer = signers[0]
        need(not signer.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
        need(signer.extensions.get_extension_for_class(x509.KeyUsage).value.digital_signature)
        need(signer.extensions.get_extension_for_oid(RECEIPT_SIGNER_OID).value.value == b"\x05\x00")
        attrs = receipt_fields(out.read_bytes())
    need(attrs[2] == APP_ID.encode() and attrs[6] == b"ATTEST")
    # The attested public-key field is a DER certificate in Apple's sample.
    try:
        receipt_key = x509.load_der_x509_certificate(attrs[3]).public_key()
    except ValueError:
        receipt_key = serialization.load_der_public_key(attrs[3])
    need(isinstance(receipt_key, ec.EllipticCurvePublicKey) and point(receipt_key) == point(leaf.public_key()))
    need(attrs[4] == client_hash or attrs[4].lower() == client_hash.hex().encode())
    created = dt.datetime.fromisoformat(attrs[12].decode().replace("Z", "+00:00"))
    need(created.tzinfo is not None and -60 <= (dt.datetime.now(dt.timezone.utc) - created).total_seconds() <= 300)

def distribution(ext, allowed_versions):
    need(isinstance(ext, dict))
    # Apple's published 2026 binary sample encodes this UInt32 as four
    # little-endian bytes. Also accept the documented integer encoding.
    category = ext.get("apple_validation_category_01")
    if isinstance(category, bytes):
        need(len(category) == 4)
        category = int.from_bytes(category, "little")
    need(type(category) is int and category == 2)
    version = ext.get("apple_bundle_version_01")
    need(isinstance(version, str) and version in allowed_versions)
    return version

def auth_data(data, *, attestation, allowed_versions, key_id=None, key=None):
    need(isinstance(data, bytes) and len(data) >= 38 and data[:32] == RP_ID)
    flags = data[32]
    counter = int.from_bytes(data[33:37], "big")
    stream = io.BytesIO(data[37:])
    decoder = cbor2.CBORDecoder(stream, read_size=1)
    if attestation:
        need(flags & 0x40 and counter == 0)
        need(stream.read(16) == AAGUID and stream.read(2) == b"\x00\x20")
        need(stream.read(32) == key_id)
        cose = decoder.decode()
        need(isinstance(cose, dict) and cose.get(1) == 2 and cose.get(3) == -7 and cose.get(-1) == 1)
        need(b"\x04" + cose[-2] + cose[-3] == point(key))
    else:
        need(not flags & 0x40 and counter > 0)
    version = distribution(decoder.decode(), allowed_versions)
    need(stream.read(1) == b"")
    return counter, version

def verify_attestation(proof, key_id, client_data, allowed_versions, *, root_path=ROOT, receipt_root_path=RECEIPT_ROOT):
    obj = decode_cbor(proof)
    need(isinstance(obj, dict) and obj.get("fmt") == "apple-appattest")
    stmt = obj["attStmt"]
    auth = obj["authData"]
    leaf, key = validate_chain(stmt["x5c"], root_path)
    need(sha(point(key)) == key_id)
    nonce = leaf.extensions.get_extension_for_oid(x509.ObjectIdentifier("1.2.840.113635.100.8.2")).value.value
    client_hash = sha(client_data)
    need(Nonce.load(nonce, strict=True)["nonce"].native == sha(auth + client_hash))
    _, version = auth_data(auth, attestation=True, allowed_versions=allowed_versions, key_id=key_id, key=key)
    validate_receipt(stmt["receipt"], leaf, client_hash, receipt_root_path)
    return point(key), stmt["receipt"], version

def verify_assertion(proof, public_key, client_data, previous_counter, allowed_versions):
    obj = decode_cbor(proof)
    need(isinstance(obj, dict) and isinstance(obj.get("signature"), bytes))
    auth = obj["authenticatorData"]
    counter, version = auth_data(auth, attestation=False, allowed_versions=allowed_versions)
    need(counter > previous_counter)
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_key)
    # App Attest signs SHA256(authenticatorData || SHA256(clientData)).
    key.verify(obj["signature"], sha(auth + sha(client_data)), ec.ECDSA(utils.Prehashed(hashes.SHA256())))
    return counter, version
