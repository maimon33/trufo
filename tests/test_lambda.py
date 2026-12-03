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


def test_access_returns_object_type_and_name(lf):
    _, created = create(lf, 'a@example.com', name='db password', content='hunter2')
    obj = created['object']
    response, data = call(lf, 'GET', '/api/objects', query={'token': obj['token'], 'secret': obj['accessSecret']})
    assert response['statusCode'] == 200
    assert data['type'] == 'string'
    assert data['name'] == 'db password'
    assert data['content'] == 'hunter2'


def access(lf, obj, **extra):
    return call(lf, 'GET', '/api/objects', query={'token': obj['token'], 'secret': obj['accessSecret'], **extra})


def test_one_time_access_warns_viewer_and_owner(lf):
    _, created = create(lf, 'a@example.com', securityType='basic', oneTimeAccess=True)
    response, data = access(lf, created['object'])
    assert response['statusCode'] == 200
    assert 'never be shown again' in data['warning']
    alert = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data']
    assert 'one-time secret' in alert
    assert access(lf, created['object'])[0]['statusCode'] == 404


def test_one_time_secret_is_served_once_even_if_delete_lags(lf, monkeypatch):
    _, created = create(lf, 'a@example.com', oneTimeAccess=True, securityType='none')
    monkeypatch.setattr(lf.s3_client, 'delete_object', lambda **_: None)
    assert access(lf, created['object'])[0]['statusCode'] == 200
    assert access(lf, created['object'])[0]['statusCode'] == 404


def request_approval(lf, obj):
    response, data = call(lf, 'POST', '/api/access-requests', {'token': obj['token'], 'secret': obj['accessSecret']})
    assert response['statusCode'] == 201
    text = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data']
    sig = text.split('?sig=')[1].split()[0]
    return data['requestId'], sig


def test_approval_flow_releases_content_once(lf):
    _, created = create(lf, 'owner@example.com', securityType='approval', content='s3cret')
    obj = created['object']

    response, data = access(lf, obj)
    assert response['statusCode'] == 403 and data['requiresApproval']

    request_id, sig = request_approval(lf, obj)
    assert lf.ses_client.send_email.call_args.kwargs['Destination']['ToAddresses'] == ['owner@example.com']
    assert access(lf, obj, requestId=request_id)[1]['status'] == 'pending'

    response, info = call(lf, 'GET', f'/api/access-requests/{request_id}', query={'sig': sig})
    assert response['statusCode'] == 200 and info['name'] == 'n' and info['status'] == 'pending'

    assert call(lf, 'POST', f'/api/access-requests/{request_id}/decision', {'sig': 'forged', 'decision': 'approve'})[0]['statusCode'] == 403
    assert call(lf, 'POST', f'/api/access-requests/{request_id}/decision', {'sig': sig, 'decision': 'approve'})[0]['statusCode'] == 200

    response, data = access(lf, obj, requestId=request_id)
    assert response['statusCode'] == 200 and data['content'] == 's3cret'
    response, data = access(lf, obj, requestId=request_id)
    assert response['statusCode'] == 403 and data['requiresApproval']


def test_approval_denied_and_single_pending_request(lf):
    _, created = create(lf, 'owner@example.com', securityType='approval')
    obj = created['object']
    request_id, sig = request_approval(lf, obj)

    response, _ = call(lf, 'POST', '/api/access-requests', {'token': obj['token'], 'secret': obj['accessSecret']})
    assert response['statusCode'] == 429

    assert call(lf, 'POST', f'/api/access-requests/{request_id}/decision', {'sig': sig, 'decision': 'deny'})[0]['statusCode'] == 200
    response, data = access(lf, obj, requestId=request_id)
    assert response['statusCode'] == 403 and data['denied']
    assert call(lf, 'POST', '/api/access-requests', {'token': obj['token'], 'secret': obj['accessSecret']})[0]['statusCode'] == 201


def test_approval_request_needs_valid_link_secret(lf):
    _, created = create(lf, 'owner@example.com', securityType='approval')
    response, _ = call(lf, 'POST', '/api/access-requests', {'token': created['object']['token'], 'secret': 'wrong'})
    assert response['statusCode'] == 403
    lf.ses_client.send_email.assert_not_called()


def test_totp_access(lf):
    _, created = create(lf, 'a@example.com', securityType='totp')
    obj, totp = created['object'], created['security']['totpSecret']
    response, data = access(lf, obj)
    assert response['statusCode'] == 403 and data['requiresTOTP']
    assert access(lf, obj, totpCode='000000')[0]['statusCode'] == 403
    code = lf.generate_totp_for_time(totp, int(time.time() // 30))
    assert access(lf, obj, totpCode=code)[0]['statusCode'] == 200
    recovery = created['security']['recoveryCodes'][0]
    assert access(lf, obj, totpCode=recovery)[0]['statusCode'] == 200


def test_sign_in_code_resend_is_throttled(lf, monkeypatch):
    monkeypatch.setattr(lf, 'analyze_bot_behavior', lambda _: False)
    assert call(lf, 'POST', '/api/validate-email', {'email': 'a@example.com'})[0]['statusCode'] == 200
    assert call(lf, 'POST', '/api/validate-email', {'email': 'a@example.com'})[0]['statusCode'] == 429
    assert call(lf, 'POST', '/api/send-magic-link', {'email': 'b@example.com'})[0]['statusCode'] == 200
    assert call(lf, 'POST', '/api/send-magic-link', {'email': 'b@example.com'})[0]['statusCode'] == 429


def test_listing_is_paginated(lf):
    for i in range(1005):
        lf.s3_client.put_object(Bucket=lf.BUCKET_NAME, Key=f'users/x/string/{i}.json', Body=b'{}')
    assert len(lf.list_all('users/x/')['Contents']) == 1005


def test_cors_is_limited_to_app_origin(lf):
    response, _ = call(lf, 'OPTIONS', '/api/objects')
    assert response['headers']['Access-Control-Allow-Origin'] == 'https://trufo.maimons.dev'


def test_missing_pwa_asset_is_404_not_index(lf):
    response, _ = call(lf, 'GET', '/app/assets/index-gone.js')
    assert response['statusCode'] == 404


def update(lf, email, s3_key, **fields):
    return call(lf, 'POST', '/api/update-object',
                {'email': email, 'session': lf.generate_owner_session(email), 's3Key': s3_key, **fields})


def owned_key(lf, email, token):
    _, listed = call(lf, 'POST', '/api/list-secrets', {'email': email, 'session': lf.generate_owner_session(email)})
    return next(s for s in listed['secrets'] if s['token'] == token)


def test_update_edits_all_fields_and_keeps_link(lf):
    _, created = create(lf, 'a@example.com', name='old', content='c1')
    obj = created['object']
    key = owned_key(lf, 'a@example.com', obj['token'])['s3_key']
    response, _ = update(lf, 'a@example.com', key, name='new', content='c2', ttlHours=48, oneTimeAccess=True)
    assert response['statusCode'] == 200
    listed = owned_key(lf, 'a@example.com', obj['token'])
    assert listed['name'] == 'new' and listed['one_time'] is True
    assert listed['ttl'] > (time.time() + 47 * 3600) * 1000
    response, data = access(lf, obj)
    assert response['statusCode'] == 200 and data['content'] == 'c2'


def test_update_switching_to_totp_returns_new_key_and_away_clears_it(lf):
    _, created = create(lf, 'a@example.com', name='db pass', securityType='none')
    obj = created['object']
    key = owned_key(lf, 'a@example.com', obj['token'])['s3_key']
    response, data = update(lf, 'a@example.com', key, securityType='totp')
    assert response['statusCode'] == 200
    totp = data['security']['totpSecret']
    assert data['security']['totpQR'] == f'otpauth://totp/Trufo:db%20pass?secret={totp}&issuer=Trufo'
    assert len(data['security']['recoveryCodes']) == 8
    assert owned_key(lf, 'a@example.com', obj['token'])['totp_qr'] == data['security']['totpQR']
    assert access(lf, obj)[1]['requiresTOTP']
    response, data = update(lf, 'a@example.com', key, securityType='none')
    assert 'security' not in data
    listed = owned_key(lf, 'a@example.com', obj['token'])
    assert listed['totp_secret'] is None and listed['totp_qr'] is None
    assert access(lf, obj)[0]['statusCode'] == 200


@pytest.mark.parametrize('fields', [{'name': ' '}, {'securityType': 'bogus'}, {'ttlHours': 0}, {'ttlHours': 'x'}])
def test_update_rejects_invalid_fields(lf, fields):
    _, created = create(lf, 'a@example.com')
    key = owned_key(lf, 'a@example.com', created['object']['token'])['s3_key']
    assert update(lf, 'a@example.com', key, **fields)[0]['statusCode'] == 400


def test_update_rejects_other_owner(lf):
    _, created = create(lf, 'a@example.com')
    key = owned_key(lf, 'a@example.com', created['object']['token'])['s3_key']
    assert update(lf, 'b@example.com', key, content='x')[0]['statusCode'] == 403
