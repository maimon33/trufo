import json
import time

import pytest


def call(lf, method, path, body=None, query=None):
    event = {'httpMethod': method, 'path': path, 'queryStringParameters': query}
    if body is not None:
        event['body'] = json.dumps(body)
    response = lf.lambda_handler(event, None)
    data = json.loads(response['body']) if response['headers'].get('Content-Type') == 'application/json' else response['body']
    return response, data


def create(lf, email, **overrides):
    body = {'name': 'n', 'type': 'string', 'content': 'c', 'ttlHours': 1,
            'email': email, 'session': lf.generate_owner_session(email)}
    body.update(overrides)
    return call(lf, 'POST', '/api/objects', body)


@pytest.mark.parametrize('method,path', [
    ('GET', '/api/user-objects'),
    ('DELETE', '/api/objects'),
    ('POST', '/api/toggle'),
    ('POST', '/api/cleanup'),
    ('GET', '/api/check-auth'),
])
def test_removed_routes_return_404(lf, method, path):
    response, _ = call(lf, method, path, {'email': 'a@example.com', 'cleanup_key': 'x'}, {'email': 'a@example.com', 'id': '1'})
    assert response['statusCode'] == 404


def test_legacy_pages_redirect_to_pwa(lf):
    response, _ = call(lf, 'GET', '/access/abc123', query={'secret': 's3cr3t'})
    assert response['statusCode'] == 302
    assert response['headers']['Location'] == '/app/access/abc123?secret=s3cr3t'
    assert call(lf, 'GET', '/')[0]['headers']['Location'] == '/app/'
    assert call(lf, 'GET', '/manage')[0]['headers']['Location'] == '/app/'


@pytest.mark.parametrize('url,expected', [
    ('https://trufo.maimons.dev/app/', 'https://trufo.maimons.dev/app/'),
    ('/app/', 'https://trufo.maimons.dev/app/'),
    ('https://evil.example/app/', 'https://trufo.maimons.dev/app/'),
    ('//evil.example/app/', 'https://trufo.maimons.dev/app/'),
    ('https://trufo.maimons.dev@evil.example/', 'https://trufo.maimons.dev/app/'),
    ('http://trufo.maimons.dev/app/', 'https://trufo.maimons.dev/app/'),
    ('javascript:alert(1)', 'https://trufo.maimons.dev/app/'),
    (None, 'https://trufo.maimons.dev/app/'),
])
def test_safe_return_url(lf, url, expected):
    assert lf.safe_return_url(url) == expected


def test_magic_link_uses_validated_return_url(lf):
    response, _ = call(lf, 'POST', '/api/send-magic-link', {'email': 'a@example.com', 'returnUrl': 'https://evil.example/'})
    assert response['statusCode'] == 200
    sent = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data']
    assert 'evil.example' not in sent
    assert 'https://trufo.maimons.dev/app/?auth=' in sent


def test_otp_attempt_limit(lf):
    lf.put_auth_record('otp', lf.hashlib.md5(b'a@example.com').hexdigest(),
                       {'email': 'a@example.com', 'code': '123456', 'expires': time.time() + 300})
    for _ in range(lf.MAX_OTP_ATTEMPTS - 1):
        assert call(lf, 'POST', '/api/verify-code', {'email': 'a@example.com', 'code': '000000'})[0]['statusCode'] == 400
    assert call(lf, 'POST', '/api/verify-code', {'email': 'a@example.com', 'code': '000000'})[0]['statusCode'] == 429
    response, data = call(lf, 'POST', '/api/verify-code', {'email': 'a@example.com', 'code': '123456'})
    assert response['statusCode'] == 400
    assert data['error'] == 'No code found for this email'


def test_otp_correct_code_returns_session(lf):
    lf.put_auth_record('otp', lf.hashlib.md5(b'a@example.com').hexdigest(),
                       {'email': 'a@example.com', 'code': '123456', 'expires': time.time() + 300})
    response, data = call(lf, 'POST', '/api/verify-code', {'email': 'a@example.com', 'code': '123456'})
    assert response['statusCode'] == 200
    assert lf.verify_user_auth({'email': 'a@example.com', 'session': data['session']})[0]


def test_create_requires_session(lf):
    response, _ = call(lf, 'POST', '/api/objects', {'name': 'n', 'type': 'string', 'content': 'c', 'ttlHours': 1,
                                                     'email': 'a@example.com', 'session': 'forged.sig'})
    assert response['statusCode'] == 401


def test_create_uses_authenticated_email_for_owner_and_limit(lf):
    for _ in range(30):
        assert create(lf, 'full@example.com')[0]['statusCode'] == 201

    response, _ = create(lf, 'other@example.com', ownerEmail='full@example.com')
    assert response['statusCode'] == 201

    response, _ = create(lf, 'full@example.com', ownerEmail='other@example.com')
    assert response['statusCode'] == 400

    _, data = call(lf, 'POST', '/api/list-secrets', {'email': 'other@example.com', 'session': lf.generate_owner_session('other@example.com')})
    assert data['total'] == 1


def test_scheduled_cleanup_deletes_only_expired(lf):
    _, fresh = create(lf, 'a@example.com')
    _, stale = create(lf, 'a@example.com')
    s3 = lf.s3_client
    key = json.loads(s3.get_object(Bucket=lf.BUCKET_NAME, Key=f"tokens/{stale['object']['token']}.json")['Body'].read())['s3_key']
    obj = json.loads(s3.get_object(Bucket=lf.BUCKET_NAME, Key=key)['Body'].read())
    obj['ttl'] = 0
    s3.put_object(Bucket=lf.BUCKET_NAME, Key=key, Body=json.dumps(obj))

    response = lf.lambda_handler({'trufoTask': 'cleanup'}, None)
    assert json.loads(response['body'])['deleted_count'] == 1
    _, data = call(lf, 'POST', '/api/list-secrets', {'email': 'a@example.com', 'session': lf.generate_owner_session('a@example.com')})
    assert [s['token'] for s in data['secrets']] == [fresh['object']['token']]


def test_errors_do_not_leak_details(lf, monkeypatch):
    monkeypatch.setattr(lf, 'analyze_bot_behavior', lambda _: False)
    lf.ses_client.send_email.side_effect = RuntimeError('internal boom')
    response, data = call(lf, 'POST', '/api/validate-email', {'email': 'a@example.com'})
    assert response['statusCode'] == 500
    assert 'internal boom' not in json.dumps(data)
