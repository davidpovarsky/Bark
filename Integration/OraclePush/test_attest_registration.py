#!/usr/bin/env python3
"""App Attest protocol, trust-chain, state, and isolation tests.

Test CA keys exist only in memory. Production trusts the two pinned Apple
roots; no test root or verifier replacement is reachable from HTTP.
"""
import base64
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cbor2
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
import app_attest as a
import public_gateway as g


def make_cert(key, name, issuer, issuer_key, *, ca=False, extra=()):
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = dt.datetime.now(dt.timezone.utc)
    b = (x509.CertificateBuilder().subject_name(subject)
         .issuer_name(issuer.subject if issuer else subject)
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now-dt.timedelta(minutes=5))
         .not_valid_after(now+dt.timedelta(days=2))
         .add_extension(x509.BasicConstraints(ca=ca,path_length=None),critical=True)
         .add_extension(x509.KeyUsage(digital_signature=not ca,content_commitment=False,
             key_encipherment=False,data_encipherment=False,key_agreement=False,
             key_cert_sign=ca,crl_sign=ca,encipher_only=None,decipher_only=None),critical=True))
    for oid, value in extra:
        b = b.add_extension(x509.UnrecognizedExtension(oid,value),critical=False)
    return b.sign(issuer_key or key,hashes.SHA256())


def b64(x): return base64.b64encode(x).decode()
def der(c): return c.public_bytes(serialization.Encoding.DER)
def keypair(): return ec.generate_private_key(ec.SECP256R1())
def extensions(category=2, version="2"):
    return cbor2.dumps({"apple_validation_category_01":category.to_bytes(4,"little"),
                        "apple_bundle_version_01":version})


class AttestRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root_key=keypair()
        self.root=make_cert(self.root_key,"Fixture App Attestation Root",None,None,ca=True)
        self.inter_key=keypair()
        self.inter=make_cert(self.inter_key,"Fixture Attestation CA",self.root,self.root_key,ca=True)
        self.receipt_key=keypair()
        self.receipt_root=make_cert(self.receipt_key,"Fixture Receipt Root",None,None,ca=True)
        self.signer_key=keypair()
        self.signer=make_cert(self.signer_key,"Fixture Receipt Signer",self.receipt_root,self.receipt_key,
                              extra=[(a.RECEIPT_SIGNER_OID,b"\x05\x00")])
        self.root_path=Path(self.tmp.name)/"attest.pem"
        self.receipt_path=Path(self.tmp.name)/"receipt.pem"
        self.root_path.write_bytes(self.root.public_bytes(serialization.Encoding.PEM))
        self.receipt_path.write_bytes(self.receipt_root.public_bytes(serialization.Encoding.PEM))
        self.dev=keypair()
        self.kid=b64(a.sha(a.point(self.dev.public_key())))
        self.secret="a"*64
        self.token="b"*64
        self.native_ok=True
        self.native_calls=[]
        self.addCleanup(patch.stopall)
        patch.object(g,"DB",Path(self.tmp.name)/"gateway.sqlite").start()
        patch.object(g,"AUTO_ENROLL",True).start()
        patch.object(g,"ATTEST_VERSIONS",frozenset({"2"})).start()
        patch.object(g,"DELIVERY",True).start()
        patch.object(g,"backend",side_effect=self.backend).start()
        original=a.verify_attestation
        patch.object(a,"verify_attestation",side_effect=lambda *args,**kw: original(
            *args,**kw,root_path=self.root_path,receipt_root_path=self.receipt_path)).start()

    def backend(self,path,obj=None):
        import json
        self.native_calls.append((path,dict(obj or {})))
        if not self.native_ok: return 503,b""
        return 200,json.dumps({"code":200,"data":{"device_key":obj.get("device_key")}}).encode()

    def challenge(self,secret=None,token=None,kid=None):
        fields={"installation_secret":secret or self.secret,"devicetoken":token or self.token,
                "key_id":kid or self.kid}
        status,body=g.attest_challenge(fields)
        self.assertEqual(status,200,body)
        fields["challenge"]=body["data"]["challenge"]
        mode=body["data"]["mode"]
        client_data="\n".join(("itorah-registration-v2",mode,fields["challenge"],
                                fields["installation_secret"],fields["devicetoken"].lower(),
                                fields["key_id"])).encode()
        return fields,mode,client_data

    def attestation(self,client_data,*,key=None,category=2,version="2",bad_nonce=False,
                    env=a.AAGUID,rp=a.RP_ID,wrong_receipt=False):
        key=key or self.dev
        point=a.point(key.public_key())
        kid=a.sha(point)
        auth=rp+b"\x40"+bytes(4)+env+b"\x00\x20"+kid+cbor2.dumps(
            {1:2,3:-7,-1:1,-2:point[1:33],-3:point[33:]})+extensions(category,version)
        nonce=a.sha(auth+a.sha(client_data))
        if bad_nonce: nonce=bytes(32)
        leaf=make_cert(key,"Fixture Device",self.inter,self.inter_key,extra=[
            (x509.ObjectIdentifier("1.2.840.113635.100.8.2"),a.Nonce({"nonce":nonce}).dump())])
        attrs={2:a.APP_ID.encode(),3:der(leaf),4:a.sha(client_data),6:b"ATTEST",
               12:dt.datetime.now(dt.timezone.utc).isoformat().encode()}
        if wrong_receipt: attrs[2]=b"other.app"
        payload=a.ReceiptPayload([a.ReceiptAttribute({"type":k,"version":1,"value":v})
                                  for k,v in attrs.items()]).dump()
        receipt=(pkcs7.PKCS7SignatureBuilder().set_data(payload)
                 .add_signer(self.signer,self.signer_key,hashes.SHA256())
                 .sign(serialization.Encoding.DER,[pkcs7.PKCS7Options.Binary]))
        return cbor2.dumps({"fmt":"apple-appattest","attStmt":{"x5c":[der(leaf),der(self.inter)],
                           "receipt":receipt},"authData":auth})

    def assertion(self,client_data,counter,*,key=None,category=2,version="2"):
        auth=a.RP_ID+b"\x00"+counter.to_bytes(4,"big")+extensions(category,version)
        sig=(key or self.dev).sign(a.sha(auth+a.sha(client_data)),
                                  ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        return cbor2.dumps({"signature":sig,"authenticatorData":auth})

    def enroll(self):
        fields,mode,data=self.challenge()
        self.assertEqual(mode,"attest")
        fields["proof"]=b64(self.attestation(data))
        status,body=g.attest_register(fields)
        self.assertEqual(status,200,body)
        return body["data"]["key"],fields

    def test_root_pins(self):
        self.assertEqual(a.root_certificate().fingerprint(hashes.SHA256()).hex(),a.ROOT_SHA256)
        self.assertEqual(a.root_certificate(a.RECEIPT_ROOT).fingerprint(hashes.SHA256()).hex(),
                         a.RECEIPT_ROOT_SHA256)

    def test_enroll_assert_rotate_token_and_replay(self):
        key,fields=self.enroll()
        self.assertEqual(g.attest_register(fields)[0],403)
        self.assertEqual(g.register({"installation_secret":self.secret,"devicetoken":self.token})[0],403)
        fields,mode,data=self.challenge(token="c"*64)
        self.assertEqual(mode,"assert")
        fields["proof"]=b64(self.assertion(data,1))
        result=g.attest_register(fields)
        self.assertEqual(result[0],200,result)
        self.assertEqual(result[1]["data"]["key"],key)
        self.assertEqual(self.native_calls[-1][1]["device_token"],"c"*64)
        fields,_,data=self.challenge(token="c"*64)
        fields["proof"]=b64(self.assertion(data,1))
        self.assertEqual(g.attest_register(fields)[0],403)

    def test_bad_attestations(self):
        # Every failed attempt consumes its challenge and never grants a key.
        for kw in ({"bad_nonce":True},{"category":3},{"version":"1"},
                   {"env":b"appattestdevelop"},{"rp":bytes(32)},{"wrong_receipt":True}):
            fields,_,data=self.challenge()
            fields["proof"]=b64(self.attestation(data,**kw))
            self.assertEqual(g.attest_register(fields)[0],403,kw)
            self.assertEqual(g.attest_register(fields)[0],403)
        self.assertFalse(self.native_calls)

    def test_bad_signature_and_cross_installation(self):
        key,_=self.enroll()
        fields,_,data=self.challenge()
        fields["proof"]=b64(self.assertion(data,1,key=keypair()))
        self.assertEqual(g.attest_register(fields)[0],403)
        self.assertEqual(g.attest_challenge({"installation_secret":"d"*64,
            "devicetoken":self.token,"key_id":self.kid})[0],403)
        second=keypair()
        fields,_,data=self.challenge(secret="d"*64,kid=b64(a.sha(a.point(second.public_key()))))
        fields["proof"]=b64(self.attestation(data,key=second))
        self.assertEqual(g.attest_register(fields)[0],403)
        self.assertEqual(len(self.native_calls),1)

    def test_challenge_binding_and_expiry(self):
        fields,_,data=self.challenge()
        fields["proof"]=b64(self.attestation(data))
        fields["devicetoken"]="c"*64
        self.assertEqual(g.attest_register(fields)[0],403)
        fields["devicetoken"]=self.token
        with g.connect() as c:
            c.execute("UPDATE attest_challenges SET expires=0")
        self.assertEqual(g.attest_register(fields)[0],403)
        self.assertFalse(self.native_calls)

    def test_backend_unavailable_retry(self):
        self.native_ok=False
        fields,_,data=self.challenge()
        fields["proof"]=b64(self.attestation(data))
        self.assertEqual(g.attest_register(fields)[0],503)
        with g.connect() as c:
            key,approved=c.execute("SELECT push_key,approved FROM devices").fetchone()
        self.assertEqual(approved,0)
        self.assertEqual(g.push({"device_key":key,"body":"test"})[0],401)
        self.native_ok=True
        fields,mode,data=self.challenge()
        self.assertEqual(mode,"assert")
        fields["proof"]=b64(self.assertion(data,1))
        result=g.attest_register(fields)
        self.assertEqual(result[0],200,result)
        self.assertEqual(result[1]["data"]["key"],key)

    def test_legacy_migration_and_revoke(self):
        status,body=g.register({"installation_secret":self.secret,"devicetoken":self.token})
        self.assertEqual(status,202)
        g.approve(body["data"]["pairing_code"])
        status,body=g.register({"installation_secret":self.secret,"devicetoken":self.token})
        self.assertEqual(status,200)
        legacy_key=body["data"]["key"]
        key,_=self.enroll()
        self.assertEqual(key,legacy_key)
        with g.connect() as c:
            c.execute("INSERT INTO oauth_tokens VALUES(?,?,?,?,?,?)",
                      (g.hash_token("fixture-token"),"fixture",key,"mcp",g.now()+100,"access"))
        self.assertIsNotNone(g.verify_bearer("Bearer fixture-token"))
        g.revoke_installation(g.hash_secret(self.secret))
        self.assertIsNone(g.verify_bearer("Bearer fixture-token"))
        self.assertEqual(g.push({"device_key":key,"body":"test"})[0],401)
        self.assertEqual(g.attest_challenge({"installation_secret":self.secret,
            "devicetoken":self.token,"key_id":self.kid})[0],403)

    def test_reinstallation_rotates_only_with_recovery_credential(self):
        original,_=self.enroll()
        newkey=keypair()
        kid=b64(a.sha(a.point(newkey.public_key())))
        fields={"installation_secret":self.secret,"devicetoken":self.token,"key_id":kid}
        self.assertEqual(g.attest_challenge(fields)[0],403)
        fields["recovery_key"]="e"*64
        self.assertEqual(g.attest_challenge(fields)[0],403)
        fields["recovery_key"]=original
        status,body=g.attest_challenge(fields)
        self.assertEqual(status,200,body)
        self.assertEqual(body["data"]["mode"],"rotate")
        fields["challenge"]=body["data"]["challenge"]
        data="\n".join(("itorah-registration-v2","rotate",fields["challenge"],self.secret,self.token,kid)).encode()
        del fields["recovery_key"]
        fields["proof"]=b64(self.attestation(data,key=newkey))
        result=g.attest_register(fields)
        self.assertEqual(result[0],200,result)
        self.assertEqual(result[1]["data"]["key"],original)
        self.assertEqual(g.attest_challenge({"installation_secret":self.secret,
            "devicetoken":self.token,"key_id":self.kid,"recovery_key":original})[0],403)
        self.dev=newkey
        self.kid=kid
        fields,mode,data=self.challenge()
        self.assertEqual(mode,"assert")
        fields["proof"]=b64(self.assertion(data,1))
        self.assertEqual(g.attest_register(fields)[0],200)

    def test_closed_by_default(self):
        with patch.object(g,"AUTO_ENROLL",False):
            self.assertEqual(g.attest_challenge({})[0],503)
            self.assertEqual(g.attest_register({})[0],503)
        self.assertFalse(self.native_calls)


if __name__=="__main__":
    unittest.main(verbosity=2)
