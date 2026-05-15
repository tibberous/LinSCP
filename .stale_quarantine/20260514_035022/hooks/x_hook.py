"""
Hook File: x_hook.py

What it does:
X / Twitter API helper that builds OAuth1 headers, checks the current account, posts tweets, and tests bearer or client-credential flows.

How to use it:
Configure valid X credentials first, then call get_me_oauth1, post_tweet_oauth1, get_me_bearer, or client_credentials_test.

Primary entry points:
_enc, _oauth1_header, get_me_oauth1, post_tweet_oauth1, get_me_bearer, client_credentials_test

Relevant URL(s):
- https://api.x.com/2
- https://api.x.com/2/oauth2/token

Notes:
This comment block documents the current code in this file. Review credentials, paths, and local dependencies before production use.
"""

import json, time, hmac, hashlib, base64, secrets
from urllib.parse import quote

import requests

# X / Twitter credentials
CONSUMER_KEY = 'zmyfqXh3ajnRoTv1fQm4kzK2f'
CONSUMER_SECRET = '2VE5iXa80TxSIEpG92j0O6ItjKTOrXtwIgGqjenKE0Wfn4dU7K'
BEARER_TOKEN = 'AAAAAAAAAAAAAAAAAAAAAI%2FK8QEAAAAAwJRqSVtgBRk2hQEY%2BaiEEHeabDw%3DPNNqDd0TzZEkZBIYEeV2nSsU1cuAXdBeFhLp2JdelJCf19TJmX'
OAUTH1_ACCESS_TOKEN = '87243983-8pZ9ITKnrRQ06z8fCfzgeDdBHqpNSFgX53cqUVC1x'
OAUTH1_ACCESS_TOKEN_SECRET = 'D8fml5QGmIwOVGnyK4FtaMkvUJqwfRHZHxXhLYJINkiG3'
CLIENT_ID = 'NVVPdmhwNlF2eDI1QzJ5NVVIN3k6MTpjaQ'
CLIENT_SECRET = 'n6lmINySKArGZpLAGI5T9GHUzU8V2o4CEmywFZIHcrjuzvZZyP'

API_V2 = 'https://api.x.com/2'
TOKEN_URL = 'https://api.x.com/2/oauth2/token'


def _enc(s):
    return quote(str(s), safe='~-._')


def _oauth1_header(method, url, token=None, token_secret='', extra_params=None):
    oauth = {
        'oauth_consumer_key': CONSUMER_KEY,
        'oauth_nonce': secrets.token_hex(16),
        'oauth_signature_method': 'HMAC-SHA1',
        'oauth_timestamp': str(int(time.time())),
        'oauth_version': '1.0',
    }
    if token:
        oauth['oauth_token'] = token

    sig_params = dict(oauth)
    if extra_params:
        for k, v in extra_params.items():
            sig_params[k] = v

    items = []
    for k in sorted(sig_params):
        items.append(f"{_enc(k)}={_enc(sig_params[k])}")
    param_str = '&'.join(items)
    base_str = '&'.join([method.upper(), _enc(url), _enc(param_str)])
    signing_key = f"{_enc(CONSUMER_SECRET)}&{_enc(token_secret)}"
    sig = base64.b64encode(hmac.new(signing_key.encode(), base_str.encode(), hashlib.sha1).digest()).decode()
    oauth['oauth_signature'] = sig
    parts = ', '.join(f'{_enc(k)}="{_enc(v)}"' for k, v in sorted(oauth.items()))
    return 'OAuth ' + parts


def get_me_oauth1():
    url = f'{API_V2}/users/me'
    headers = {
        'Authorization': _oauth1_header('GET', url, OAUTH1_ACCESS_TOKEN, OAUTH1_ACCESS_TOKEN_SECRET),
        'User-Agent': 'gtp-x-hook/1.1'
    }
    r = requests.get(url, headers=headers, timeout=30)
    return {'status': r.status_code, 'body': r.text}


def post_tweet_oauth1(text):
    url = f'{API_V2}/tweets'
    headers = {
        'Authorization': _oauth1_header('POST', url, OAUTH1_ACCESS_TOKEN, OAUTH1_ACCESS_TOKEN_SECRET),
        'Content-Type': 'application/json',
        'User-Agent': 'gtp-x-hook/1.1'
    }
    r = requests.post(url, headers=headers, json={'text': text}, timeout=30)
    return {'status': r.status_code, 'body': r.text}


def get_me_bearer():
    url = f'{API_V2}/users/me'
    headers = {
        'Authorization': f'Bearer {BEARER_TOKEN}',
        'User-Agent': 'gtp-x-hook/1.1'
    }
    r = requests.get(url, headers=headers, timeout=30)
    return {'status': r.status_code, 'body': r.text}


def client_credentials_test():
    basic = base64.b64encode(f'{CLIENT_ID}:{CLIENT_SECRET}'.encode()).decode()
    headers = {
        'Authorization': f'Basic {basic}',
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'gtp-x-hook/1.1'
    }
    data = {
        'grant_type': 'client_credentials',
    }
    r = requests.post(TOKEN_URL, headers=headers, data=data, timeout=30)
    return {'status': r.status_code, 'body': r.text}


if __name__ == '__main__':
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    results = {
        'oauth1_get_me': get_me_oauth1(),
        'bearer_get_me': get_me_bearer(),
        'oauth1_post_test': post_tweet_oauth1('GTP test post via OAuth 1.0a at ' + stamp),
        'client_credentials_test': client_credentials_test(),
    }
    print(json.dumps(results, indent=2))
