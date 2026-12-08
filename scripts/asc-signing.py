"""Certificat de distribution et profil App Store temporaires, par l'API App Store Connect.

La clé API « App Manager » n'a pas droit à la signature dans le cloud de Xcode :
on crée donc un certificat et un profil le temps du build, puis on les supprime.
(Révoquer un certificat de distribution ne touche pas les builds déjà envoyés.)

  python3 scripts/asc-signing.py create <bundle-id> <dossier>
      -> <dossier>/key.pem, cert.cer, profile.mobileprovision, ids.txt
  python3 scripts/asc-signing.py delete <dossier>
Variables : ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_PATH.
"""
import base64
import os
import sys
import time

import jwt
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

API = 'https://api.appstoreconnect.apple.com/v1'


def session():
    key = open(os.environ['ASC_KEY_PATH']).read()
    now = int(time.time())
    tok = jwt.encode({'iss': os.environ['ASC_ISSUER_ID'], 'iat': now, 'exp': now + 1200, 'aud': 'appstoreconnect-v1'},
                     key, algorithm='ES256', headers={'kid': os.environ['ASC_KEY_ID'], 'typ': 'JWT'})
    s = requests.Session()
    s.headers['Authorization'] = 'Bearer ' + tok
    return s


def call(s, method, path, **kw):
    r = s.request(method, API + path, **kw)
    if r.status_code >= 400:
        sys.exit(f'{method} {path} -> {r.status_code} {r.text[:800]}')
    return r.json() if r.text else {}


def create(bundle, out):
    s = session()
    os.makedirs(out, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    open(f'{out}/key.pem', 'wb').write(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, 'multi-timer CI'),
        x509.NameAttribute(NameOID.COUNTRY_NAME, 'FR')])).sign(key, hashes.SHA256())
    csr_b64 = base64.b64encode(csr.public_bytes(serialization.Encoding.DER)).decode()
    cert = call(s, 'POST', '/certificates', json={'data': {'type': 'certificates', 'attributes': {
        'certificateType': 'DISTRIBUTION', 'csrContent': csr_b64}}})['data']
    open(f'{out}/cert.cer', 'wb').write(base64.b64decode(cert['attributes']['certificateContent']))
    bid = call(s, 'GET', '/bundleIds', params={'filter[identifier]': bundle})['data']
    bid = next(b for b in bid if b['attributes']['identifier'] == bundle)
    name = f'multitimer-ci-{int(time.time())}'
    prof = call(s, 'POST', '/profiles', json={'data': {'type': 'profiles', 'attributes': {
        'name': name, 'profileType': 'IOS_APP_STORE'}, 'relationships': {
        'bundleId': {'data': {'type': 'bundleIds', 'id': bid['id']}},
        'certificates': {'data': [{'type': 'certificates', 'id': cert['id']}]}}}})['data']
    open(f'{out}/profile.mobileprovision', 'wb').write(base64.b64decode(prof['attributes']['profileContent']))
    open(f'{out}/ids.txt', 'w').write(f"{cert['id']} {prof['id']} {prof['attributes']['uuid']} {name}\n")
    print('certificat', cert['id'], 'profil', name)


def delete(out):
    s = session()
    cert_id, prof_id, *_ = open(f'{out}/ids.txt').read().split()
    for path in (f'/profiles/{prof_id}', f'/certificates/{cert_id}'):
        r = s.delete(API + path)
        print('DELETE', path, r.status_code)


if sys.argv[1] == 'create':
    create(sys.argv[2], sys.argv[3])
else:
    delete(sys.argv[2])
