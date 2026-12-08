"""Envoie les captures iOS sur la fiche App Store (API App Store Connect).

Usage : python3 scripts/asc-screenshots.py <dossier-captures> <bundle-id> <fichier>...
Le dossier contient en/ et fr/ ; chaque <fichier> (ex. 03-timers.png) est cherché
dans les deux. Les captures 6,9 pouces existantes de la version en préparation
sont remplacées. Variables : ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_PATH.
"""
import hashlib
import os
import sys
import time

import jwt
import requests

API = 'https://api.appstoreconnect.apple.com/v1'
LOCALES = {'en': 'en-US', 'fr': 'fr-FR'}
DISPLAY = 'APP_IPHONE_67'  # catégorie 6,9 pouces (1320 x 2868)


def token():
    key = open(os.environ['ASC_KEY_PATH']).read()
    now = int(time.time())
    return jwt.encode(
        {'iss': os.environ['ASC_ISSUER_ID'], 'iat': now, 'exp': now + 1200, 'aud': 'appstoreconnect-v1'},
        key, algorithm='ES256', headers={'kid': os.environ['ASC_KEY_ID'], 'typ': 'JWT'})


S = requests.Session()
S.headers['Authorization'] = 'Bearer ' + token()


def call(method, path, **kw):
    url = path if path.startswith('http') else API + path
    r = S.request(method, url, **kw)
    if r.status_code >= 400:
        sys.exit(f'{method} {path} -> {r.status_code} {r.text[:500]}')
    return r.json() if r.text else {}


def main():
    folder, bundle, files = sys.argv[1], sys.argv[2], sys.argv[3:]
    app = call('GET', '/apps', params={'filter[bundleId]': bundle})['data'][0]
    versions = call('GET', f"/apps/{app['id']}/appStoreVersions",
                    params={'filter[platform]': 'IOS', 'filter[appStoreState]': 'PREPARE_FOR_SUBMISSION'})['data']
    if not versions:
        sys.exit('aucune version en préparation')
    version = versions[0]
    print('version', version['attributes']['versionString'])
    locs = call('GET', f"/appStoreVersions/{version['id']}/appStoreVersionLocalizations")['data']
    for short, code in LOCALES.items():
        loc = next((l for l in locs if l['attributes']['locale'] == code), None)
        if not loc:
            print('pas de localisation', code)
            continue
        sets = call('GET', f"/appStoreVersionLocalizations/{loc['id']}/appScreenshotSets")['data']
        sset = next((s for s in sets if s['attributes']['screenshotDisplayType'] == DISPLAY), None)
        if sset:
            for shot in call('GET', f"/appScreenshotSets/{sset['id']}/appScreenshots")['data']:
                call('DELETE', f"/appScreenshots/{shot['id']}")
        else:
            sset = call('POST', '/appScreenshotSets', json={'data': {
                'type': 'appScreenshotSets', 'attributes': {'screenshotDisplayType': DISPLAY},
                'relationships': {'appStoreVersionLocalization': {'data': {'type': 'appStoreVersionLocalizations', 'id': loc['id']}}}}})['data']
        for name in files:
            path = os.path.join(folder, short, name)
            if not os.path.exists(path):
                print('absent', path)
                continue
            data = open(path, 'rb').read()
            shot = call('POST', '/appScreenshots', json={'data': {
                'type': 'appScreenshots', 'attributes': {'fileName': f'{short}-{name}', 'fileSize': len(data)},
                'relationships': {'appScreenshotSet': {'data': {'type': 'appScreenshotSets', 'id': sset['id']}}}}})['data']
            for op in shot['attributes']['uploadOperations']:
                part = data[op['offset']:op['offset'] + op['length']]
                headers = {h['name']: h['value'] for h in op.get('requestHeaders', [])}
                r = requests.request(op['method'], op['url'], data=part, headers=headers)
                r.raise_for_status()
            call('PATCH', f"/appScreenshots/{shot['id']}", json={'data': {
                'type': 'appScreenshots', 'id': shot['id'],
                'attributes': {'uploaded': True, 'sourceFileChecksum': hashlib.md5(data).hexdigest()}}})
            print('envoyée', code, name)


main()
