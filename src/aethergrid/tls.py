"""Local private CA and SAN-bound server certificate. No system trust changes."""
from datetime import datetime,timedelta,timezone
import hashlib
import ipaddress
import os
from pathlib import Path
import ssl
import hmac
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID

def _private(path,data):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())

def fingerprint(cert):
    return x509.load_pem_x509_certificate(Path(cert).read_bytes()).fingerprint(hashes.SHA256()).hex()

def create_pki(root,host):
    ip=ipaddress.ip_address(host)
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    if any((root/p).exists() for p in ("ca.pem","server.pem","server-key.pem")):
        raise FileExistsError("PKI already exists; no implicit rotation")
    ca_key=ec.generate_private_key(ec.SECP256R1())
    key=ec.generate_private_key(ec.SECP256R1())
    now=datetime.now(timezone.utc)
    ca_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"AetherGrid private CA")])
    ca=(x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False,content_commitment=False,key_encipherment=False,data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,encipher_only=False,decipher_only=False),critical=True)
        .sign(ca_key,hashes.SHA256()))
    subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)])
    cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(ca_name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip)]),critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
        .sign(ca_key,hashes.SHA256()))
    _private(root/"ca.pem",ca.public_bytes(serialization.Encoding.PEM))
    _private(root/"server.pem",cert.public_bytes(serialization.Encoding.PEM))
    _private(root/"server-key.pem",key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    # CA key intentionally not retained: rotation is explicit reinitialization of trust.
    return fingerprint(root/"server.pem")

def server_context(root):
    root=Path(root)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(root/"server.pem",root/"server-key.pem")
    return ctx

def client_context(ca):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cafile=str(ca))
    return ctx

def check_peer(socket,pin):
    if not isinstance(pin,str) or not hmac.compare_digest(hashlib.sha256(socket.getpeercert(binary_form=True)).hexdigest(),pin):
        raise ssl.SSLError("coordinator certificate fingerprint mismatch")
