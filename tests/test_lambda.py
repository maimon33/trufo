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
    ('GET', '/api/info/sometoken'),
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


def emitted_metrics(lf):
    return [m for c in lf.cloudwatch_client.put_metric_data.call_args_list for m in c.kwargs['MetricData']]


def metric_by_type(lf, metric_name, dimension_value):
    return any(m['MetricName'] == metric_name and m.get('Dimensions', [{}])[0].get('Value') == dimension_value
               for m in emitted_metrics(lf))


def test_magic_link_email_is_metered(lf):
    call(lf, 'POST', '/api/send-magic-link', {'email': 'a@example.com'})
    assert any(m['MetricName'] == 'TotalEmailSent' for m in emitted_metrics(lf))
    assert metric_by_type(lf, 'EmailSentByType', 'magic_link')


def test_toggle_access_is_metered(lf):
    _, created = create(lf, 'a@example.com', type='toggle', content=True)
    access(lf, created['object'])
    assert any(m['MetricName'] == 'TotalObjectToggled' for m in emitted_metrics(lf))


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


def test_load_key_prefers_env_then_secrets_manager(lf, monkeypatch):
    arn = lf.secretsmanager_client.create_secret(
        Name='test-enc', SecretString=json.dumps({'encryptionKey': 'sm-value'}))['ARN']
    monkeypatch.setenv('ARN_TEST', arn)
    monkeypatch.delenv('DIRECT_TEST', raising=False)
    assert lf._load_key('DIRECT_TEST', 'ARN_TEST', 'encryptionKey') == 'sm-value'
    monkeypatch.setenv('DIRECT_TEST', 'direct-value')
    assert lf._load_key('DIRECT_TEST', 'ARN_TEST', 'encryptionKey') == 'direct-value'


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


def test_content_is_aes_encrypted_at_rest_and_round_trips(lf):
    enc = lf.encrypt_content('hunter2')
    assert enc.startswith('g1:')
    assert 'hunter2' not in lf.base64.b64decode(enc[3:]).decode('latin-1')  # ciphertext, not plaintext
    assert lf.decrypt_content(enc) == 'hunter2'


def test_decrypt_reads_legacy_base64_objects(lf):
    legacy = lf.base64.b64encode(lf.json.dumps({'k': 'v'}).encode()).decode()
    assert lf.decrypt_content(legacy) == {'k': 'v'}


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


def test_totp_access_locks_out_after_repeated_wrong_codes(lf):
    _, created = create(lf, 'a@example.com', securityType='totp')
    obj, totp = created['object'], created['security']['totpSecret']
    for _ in range(lf.MAX_TOTP_ATTEMPTS):
        assert access(lf, obj, totpCode='000000')[0]['statusCode'] == 403
    code = lf.generate_totp_for_time(totp, int(time.time() // 30))
    assert access(lf, obj, totpCode=code)[0]['statusCode'] == 429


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


def test_responses_carry_security_headers(lf):
    response, _ = call(lf, 'OPTIONS', '/api/objects')
    h = response['headers']
    assert h['X-Content-Type-Options'] == 'nosniff'
    assert h['X-Frame-Options'] == 'DENY'
    assert h['Referrer-Policy'] == 'no-referrer'
    assert 'max-age=' in h['Strict-Transport-Security']
    assert "frame-ancestors 'none'" in h['Content-Security-Policy']
    redirect = call(lf, 'GET', '/manage')[0]
    assert redirect['statusCode'] == 302
    assert 'max-age=' in redirect['headers']['Strict-Transport-Security']


def test_pwa_files_carry_security_headers(lf, tmp_path, monkeypatch):
    (tmp_path / 'index.html').write_text('<html></html>')
    monkeypatch.setattr(lf, '_PWA_DIR', str(tmp_path))
    response, _ = call(lf, 'GET', '/app/')
    assert response['statusCode'] == 200
    csp = response['headers']['Content-Security-Policy']
    assert "frame-ancestors 'none'" in csp
    assert "script-src 'self' 'nonce-" in csp
    assert call(lf, 'GET', '/app/')[0]['headers']['Content-Security-Policy'] != csp


def test_missing_pwa_asset_is_404_not_index(lf):
    response, _ = call(lf, 'GET', '/app/assets/index-gone.js')
    assert response['statusCode'] == 404


def update(lf, email, s3_key, **fields):
    return call(lf, 'POST', '/api/update-object',
                {'email': email, 'session': lf.generate_owner_session(email), 's3Key': s3_key, **fields})


def owned_key(lf, email, token):
    _, listed = call(lf, 'POST', '/api/list-secrets', {'email': email, 'session': lf.generate_owner_session(email)})
    return next(s for s in listed['secrets'] if s['token'] == token)


def test_share_link_puts_secret_in_fragment(lf):
    _, created = create(lf, 'a@example.com')
    url = owned_key(lf, 'a@example.com', created['object']['token'])['access_url']
    assert '#secret=' in url and '?secret=' not in url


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


def test_update_turning_totp_on_returns_new_key_and_off_clears_it(lf):
    _, created = create(lf, 'a@example.com', name='db pass', securityType='none')
    obj = created['object']
    key = owned_key(lf, 'a@example.com', obj['token'])['s3_key']
    response, data = update(lf, 'a@example.com', key, requireTotp=True)
    assert response['statusCode'] == 200
    totp = data['security']['totpSecret']
    assert data['security']['totpQR'] == f'otpauth://totp/Trufo:db%20pass?secret={totp}&issuer=Trufo'
    assert len(data['security']['recoveryCodes']) == 8
    listed = owned_key(lf, 'a@example.com', obj['token'])
    assert listed['totp_qr'] == data['security']['totpQR'] and listed['require_totp'] is True
    assert access(lf, obj)[1]['requiresTOTP']
    assert 'security' not in update(lf, 'a@example.com', key, requireApproval=True)[1]
    assert owned_key(lf, 'a@example.com', obj['token'])['totp_secret'] == totp
    response, data = update(lf, 'a@example.com', key, requireTotp=False, requireApproval=False)
    assert 'security' not in data
    listed = owned_key(lf, 'a@example.com', obj['token'])
    assert listed['totp_secret'] is None and listed['totp_qr'] is None
    assert access(lf, obj)[0]['statusCode'] == 200


def test_totp_and_approval_together_need_code_before_request(lf):
    _, created = create(lf, 'owner@example.com', requireTotp=True, requireApproval=True, notifyOnView=False, content='both')
    obj, setup = created['object'], created['security']
    response, data = access(lf, obj)
    assert response['statusCode'] == 403 and data['requiresApproval'] and data['requiresTOTP']
    base = {'token': obj['token'], 'secret': obj['accessSecret']}
    assert call(lf, 'POST', '/api/access-requests', base)[0]['statusCode'] == 403
    assert call(lf, 'POST', '/api/access-requests', {**base, 'totpCode': '000000'})[0]['statusCode'] == 403
    lf.ses_client.send_email.assert_not_called()
    response, data = call(lf, 'POST', '/api/access-requests', {**base, 'totpCode': setup['recoveryCodes'][0]})
    assert response['statusCode'] == 201
    sig = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data'].split('?sig=')[1].split()[0]
    call(lf, 'POST', f"/api/access-requests/{data['requestId']}/decision", {'sig': sig, 'decision': 'approve'})
    response, result = access(lf, obj, requestId=data['requestId'])
    assert response['statusCode'] == 200 and result['content'] == 'both'
    used = setup['recoveryCodes'][0]
    assert call(lf, 'POST', '/api/access-requests', {**base, 'totpCode': used})[0]['statusCode'] == 403


def test_notify_flag_controls_access_email(lf):
    _, quiet = create(lf, 'a@example.com', notifyOnView=False)
    access(lf, quiet['object'])
    lf.ses_client.send_email.assert_not_called()
    _, loud = create(lf, 'a@example.com', notifyOnView=True)
    access(lf, loud['object'])
    lf.ses_client.send_email.assert_called_once()


def test_legacy_security_type_objects_still_work(lf):
    _, created = create(lf, 'a@example.com', securityType='totp')
    key = owned_key(lf, 'a@example.com', created['object']['token'])['s3_key']
    stored = json.loads(lf.s3_client.get_object(Bucket=lf.BUCKET_NAME, Key=key)['Body'].read())
    totp = stored['totpSecret']
    for field in ('notifyOnView', 'requireTotp', 'requireApproval'):
        stored.pop(field)
    stored['securityType'] = 'totp'
    lf.s3_client.put_object(Bucket=lf.BUCKET_NAME, Key=key, Body=json.dumps(stored))
    listed = owned_key(lf, 'a@example.com', created['object']['token'])
    assert listed['require_totp'] is True and listed['notify_on_view'] is False
    assert access(lf, created['object'])[1]['requiresTOTP']
    assert 'security' not in update(lf, 'a@example.com', key, notifyOnView=True)[1]
    assert owned_key(lf, 'a@example.com', created['object']['token'])['totp_secret'] == totp


@pytest.mark.parametrize('fields', [{'name': ' '}, {'requireTotp': 'yes'}, {'ttlHours': 0}, {'ttlHours': 'x'}])
def test_update_rejects_invalid_fields(lf, fields):
    _, created = create(lf, 'a@example.com')
    key = owned_key(lf, 'a@example.com', created['object']['token'])['s3_key']
    assert update(lf, 'a@example.com', key, **fields)[0]['statusCode'] == 400


def test_update_rejects_other_owner(lf):
    _, created = create(lf, 'a@example.com')
    key = owned_key(lf, 'a@example.com', created['object']['token'])['s3_key']
    assert update(lf, 'b@example.com', key, content='x')[0]['statusCode'] == 403


def test_mask_email(lf):
    assert lf.mask_email('john.doe@example.com') == 'j***@e***.com'
    assert lf.mask_email('a@b.co.uk') == 'a***@b***.uk'


def test_create_with_recipient_stores_encrypted_and_lists_it(lf):
    _, created = create(lf, 'o@example.com', recipientEmail=' Bob@Example.com ')
    assert created['object']['recipientHint'] == 'b***@e***.com'
    raw = lf.s3_client.get_object(Bucket='trufo-test', Key=owned_key(lf, 'o@example.com', created['object']['token'])['s3_key'])['Body'].read().decode()
    assert 'bob@example.com' not in raw
    _, listed = call(lf, 'POST', '/api/list-secrets', {'email': 'o@example.com', 'session': lf.generate_owner_session('o@example.com')})
    assert listed['secrets'][0]['recipient_email'] == 'bob@example.com'


@pytest.mark.parametrize('bad', ['nope', 'a@b', 123])
def test_invalid_recipient_rejected(lf, bad):
    assert create(lf, 'o@example.com', recipientEmail=bad)[0]['statusCode'] == 400


def test_update_sets_changes_and_clears_recipient(lf):
    _, created = create(lf, 'o@example.com')
    key = owned_key(lf, 'o@example.com', created['object']['token'])['s3_key']
    update(lf, 'o@example.com', key, recipientEmail='r@example.com')
    assert access(lf, created['object'])[1]['requiresRecipient']
    update(lf, 'o@example.com', key, recipientEmail='')
    assert access(lf, created['object'])[0]['statusCode'] == 200


def send_verification(lf, obj, email, **extra):
    lf.ses_client.send_email.reset_mock()
    response, data = call(lf, 'POST', '/api/recipient-verifications',
                          {'token': obj['token'], 'secret': obj['accessSecret'], 'email': email, **extra})
    sent = lf.ses_client.send_email.call_args
    text = sent.kwargs['Message']['Body']['Text']['Data'] if sent else ''
    code = text.split('Your code: ')[1][:6] if text else None
    rsig = text.split('rsig=')[1].split()[0] if text else None
    return response, data, code, rsig


def recipient_secret(lf, **extra):
    _, created = create(lf, 'o@example.com', recipientEmail='r@example.com', notifyOnView=False, content='s3cret', **extra)
    return created


def other_code(code):
    return '000000' if code != '000000' else '111111'


def test_recipient_access_requires_verification(lf):
    response, data = access(lf, recipient_secret(lf)['object'])
    assert response['statusCode'] == 403 and data['requiresRecipient'] and data['recipientHint'] == 'r***@e***.com'


def test_recipient_code_unlocks_one_view(lf):
    obj = recipient_secret(lf)['object']
    response, data, code, _ = send_verification(lf, obj, 'r@example.com')
    assert response['statusCode'] == 202
    assert lf.ses_client.send_email.call_args.kwargs['Destination']['ToAddresses'] == ['r@example.com']
    assert 's3cret' not in str(lf.ses_client.send_email.call_args)
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=other_code(code))[0]['statusCode'] == 403
    response, result = access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)
    assert response['statusCode'] == 200 and result['content'] == 's3cret'
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403


def test_recipient_wrong_address_sends_nothing_same_response(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf)['object']
    wrong, wrong_data, _, _ = send_verification(lf, obj, 'x@example.com')
    lf.ses_client.send_email.assert_not_called()
    right, right_data, _, _ = send_verification(lf, obj, 'r@example.com')
    assert wrong['statusCode'] == right['statusCode'] == 202
    assert wrong_data.keys() == right_data.keys() and wrong_data['message'] == right_data['message']


def test_recipient_address_match_is_normalized(lf):
    obj = recipient_secret(lf)['object']
    send_verification(lf, obj, '  R@Example.COM ')
    lf.ses_client.send_email.assert_called_once()


def test_recipient_link_sig_unlocks(lf):
    obj = recipient_secret(lf)['object']
    _, data, _, rsig = send_verification(lf, obj, 'r@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig='forged')[0]['statusCode'] == 403
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig=rsig)[1]['content'] == 's3cret'


def test_recipient_code_and_link_share_one_claim(lf):
    obj = recipient_secret(lf)['object']
    _, data, code, rsig = send_verification(lf, obj, 'r@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig=rsig)[0]['statusCode'] == 200
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403


def test_recipient_request_bound_to_token(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    a, b = recipient_secret(lf)['object'], recipient_secret(lf)['object']
    _, data, code, _ = send_verification(lf, a, 'r@example.com')
    assert access(lf, b, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403


def test_recipient_send_is_throttled_even_for_wrong_address(lf):
    obj = recipient_secret(lf)['object']
    send_verification(lf, obj, 'x@example.com')
    assert send_verification(lf, obj, 'r@example.com')[0]['statusCode'] == 429


def test_recipient_wrong_codes_lock_out(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf)['object']
    for _ in range(lf.MAX_TOTP_ATTEMPTS):
        _, data, code, _ = send_verification(lf, obj, 'r@example.com')
        access(lf, obj, recipientRequestId=data['requestId'], recipientCode=other_code(code))
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 429


def test_recipient_with_totp_needs_code_before_email(lf):
    created = recipient_secret(lf, requireTotp=True)
    obj = created['object']
    assert send_verification(lf, obj, 'r@example.com')[0]['statusCode'] == 403
    lf.ses_client.send_email.assert_not_called()
    _, data, code, _ = send_verification(lf, obj, 'r@example.com', totpCode=created['security']['recoveryCodes'][0])
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[1]['content'] == 's3cret'


def test_recipient_raw_access_is_refused(lf):
    assert access(lf, recipient_secret(lf)['object'], raw='true')[0]['statusCode'] == 403


def test_recipient_and_approval_together(lf):
    obj = recipient_secret(lf, requireApproval=True)['object']
    response, data = access(lf, obj)
    assert data['requiresApproval'] and data['requiresRecipient']
    base = {'token': obj['token'], 'secret': obj['accessSecret']}
    assert call(lf, 'POST', '/api/access-requests', base)[0]['statusCode'] == 403
    _, ver, code, _ = send_verification(lf, obj, 'r@example.com')
    lf.ses_client.send_email.reset_mock()
    response, req = call(lf, 'POST', '/api/access-requests', {**base, 'recipientRequestId': ver['requestId'], 'recipientCode': code})
    assert response['statusCode'] == 201
    assert lf.ses_client.send_email.call_args.kwargs['Destination']['ToAddresses'] == ['o@example.com']
    sig = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data'].split('?sig=')[1].split()[0]
    call(lf, 'POST', f"/api/access-requests/{req['requestId']}/decision", {'sig': sig, 'decision': 'approve'})
    assert access(lf, obj, requestId=req['requestId'])[1]['content'] == 's3cret'


def test_notify_mentions_verified_recipient(lf):
    _, created = create(lf, 'o@example.com', recipientEmail='r@example.com', notifyOnView=True)
    obj = created['object']
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)
    assert 'verified recipient' in lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data']


def test_recipient_send_failure_looks_like_success(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    lf.ses_client.send_email.side_effect = Exception('SES down')
    obj = recipient_secret(lf)['object']
    right = call(lf, 'POST', '/api/recipient-verifications', {'token': obj['token'], 'secret': obj['accessSecret'], 'email': 'r@example.com'})
    wrong = call(lf, 'POST', '/api/recipient-verifications', {'token': obj['token'], 'secret': obj['accessSecret'], 'email': 'x@example.com'})
    assert right[0]['statusCode'] == wrong[0]['statusCode'] == 202


def test_recipient_send_takes_fixed_minimum_time(lf, monkeypatch):
    slept = []
    monkeypatch.setattr(lf, 'RECIPIENT_SEND_MIN_SECONDS', 1.5)
    monkeypatch.setattr(lf.time, 'sleep', slept.append)
    send_verification(lf, recipient_secret(lf)['object'], 'x@example.com')
    assert slept and 0 < slept[0] <= 1.5


def test_recipient_change_revokes_codes_sent_to_old_address(lf):
    created = recipient_secret(lf)
    obj = created['object']
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    update(lf, 'o@example.com', owned_key(lf, 'o@example.com', obj['token'])['s3_key'], recipientEmail='new@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403


def test_recipient_decoy_request_code_never_unlocks(lf):
    obj = recipient_secret(lf)['object']
    _, data, _, _ = send_verification(lf, obj, 'x@example.com')
    record = lf.get_auth_record('recipient', data['requestId'])
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=record['code'])[0]['statusCode'] == 403


def test_recipient_request_allows_three_code_attempts(lf):
    obj = recipient_secret(lf)['object']
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    for _ in range(lf.RECIPIENT_CODE_ATTEMPTS):
        access(lf, obj, recipientRequestId=data['requestId'], recipientCode=other_code(code))
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403


@pytest.mark.parametrize('address', ['bob+work@example.com', 'josé@example.com'])
def test_recipient_accepts_plus_and_unicode_addresses(lf, address):
    response, created = create(lf, 'o@example.com', recipientEmail=address, notifyOnView=False, content='s3cret')
    assert response['statusCode'] == 201
    _, data, code, _ = send_verification(lf, created['object'], address.upper())
    assert access(lf, created['object'], recipientRequestId=data['requestId'], recipientCode=code)[1]['content'] == 's3cret'


def test_recipient_typed_garbage_is_a_quiet_mismatch(lf):
    response, _, _, _ = send_verification(lf, recipient_secret(lf)['object'], 'not an address+')
    assert response['statusCode'] == 202


def totp_secret(lf, n, **extra):
    _, created = create(lf, 'o@example.com', requireTotp=True, notifyOnView=False, content='s3cret', maxFailedAttempts=n, **extra)
    return created


def test_self_destruct_after_n_wrong_totp_codes(lf):
    obj = totp_secret(lf, 3)['object']
    assert [access(lf, obj, totpCode='000000')[0]['statusCode'] for _ in range(3)] == [403, 403, 410]
    assert access(lf, obj)[0]['statusCode'] == 404
    email = lf.ses_client.send_email.call_args.kwargs
    assert email['Destination']['ToAddresses'] == ['o@example.com'] and 'deleted after 3 failed attempts' in email['Message']['Body']['Text']['Data']
    assert lf.fail_count(obj['token']) == 0


def test_self_destruct_counts_recipient_codes(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf, maxFailedAttempts=3)['object']
    statuses = []
    for _ in range(3):
        _, data, code, _ = send_verification(lf, obj, 'r@example.com')
        statuses.append(access(lf, obj, recipientRequestId=data['requestId'], recipientCode=other_code(code))[0]['statusCode'])
    assert statuses == [403, 403, 410]


def test_self_destruct_ignores_wrong_address(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf, maxFailedAttempts=3)['object']
    for _ in range(4):
        send_verification(lf, obj, 'x@example.com')
    assert lf.fail_count(obj['token']) == 0


def test_self_destruct_below_limit_still_opens(lf):
    created = totp_secret(lf, 3)
    access(lf, created['object'], totpCode='000000')
    assert access(lf, created['object'], totpCode=created['security']['recoveryCodes'][0])[1]['content'] == 's3cret'


def test_self_destruct_counts_distinct_markers(lf):
    obj = totp_secret(lf, 5)['object']
    for _ in range(2):
        access(lf, obj, totpCode='000000')
    assert lf.fail_count(obj['token']) == 2


@pytest.mark.parametrize('bad', [4, True, 'x', -1])
def test_self_destruct_rejects_invalid_values(lf, bad):
    assert create(lf, 'o@example.com', requireTotp=True, maxFailedAttempts=bad)[0]['statusCode'] == 400


def test_self_destruct_cleared_without_code_checks(lf):
    _, created = create(lf, 'o@example.com', maxFailedAttempts=3)
    assert owned_key(lf, 'o@example.com', created['object']['token'])['max_failed_attempts'] is None


def test_self_destruct_lowered_limit_applies_on_next_failure(lf):
    obj = totp_secret(lf, 10)['object']
    for _ in range(4):
        access(lf, obj, totpCode='000000')
    listed = owned_key(lf, 'o@example.com', obj['token'])
    assert listed['failed_attempts'] == 4 and listed['max_failed_attempts'] == 10
    update(lf, 'o@example.com', listed['s3_key'], maxFailedAttempts=3)
    assert access(lf, obj)[0]['statusCode'] == 403
    assert access(lf, obj, totpCode='000000')[0]['statusCode'] == 410


def test_delete_paths_remove_fail_markers(lf):
    obj = totp_secret(lf, 5)['object']
    access(lf, obj, totpCode='000000')
    key = owned_key(lf, 'o@example.com', obj['token'])['s3_key']
    call(lf, 'POST', '/api/delete-object', {'email': 'o@example.com', 'session': lf.generate_owner_session('o@example.com'), 's3Key': key, 'objectId': 'x'})
    assert lf.fail_count(obj['token']) == 0


def test_self_destruct_reserves_attempt_before_checking_code(lf):
    created = totp_secret(lf, 3)
    obj = created['object']
    for i in range(3):  # wrong guesses from a parallel burst, already recorded
        lf.s3_client.put_object(Bucket='trufo-test', Key=f"fails/{obj['token']}/burst{i}.json", Body=b'{}')
    response, _ = access(lf, obj, totpCode=created['security']['recoveryCodes'][0])
    assert response['statusCode'] == 410
    assert access(lf, obj)[0]['statusCode'] == 404


def test_self_destruct_correct_code_releases_its_reservation(lf):
    created = totp_secret(lf, 3)
    access(lf, created['object'], totpCode=created['security']['recoveryCodes'][0])
    assert lf.fail_count(created['object']['token']) == 0


def test_peek_does_not_consume(lf):
    _, created = create(lf, 'o@example.com', content='s3cret', oneTimeAccess=True, viewSeconds=10)
    obj = created['object']
    resp, data = access(lf, obj, peek='true')
    assert resp['statusCode'] == 200 and data == {'oneTime': True, 'viewSeconds': 10, 'holdToView': False, 'requiresCheck': False}
    resp, data = access(lf, obj)
    assert data['content'] == 's3cret' and data['viewSeconds'] == 10


def test_peek_reports_checks(lf):
    obj = totp_secret(lf, 3)['object']
    assert access(lf, obj, peek='true')[1]['requiresCheck'] is True


def test_peek_requires_valid_link(lf):
    _, created = create(lf, 'o@example.com', content='s3cret')
    obj = dict(created['object'], accessSecret='0' * 64)
    assert access(lf, obj, peek='true')[0]['statusCode'] == 403


@pytest.mark.parametrize('bad', [5, True, 'x', -10])
def test_view_seconds_rejects_invalid(lf, bad):
    assert create(lf, 'o@example.com', oneTimeAccess=True, viewSeconds=bad)[0]['statusCode'] == 400


def test_view_seconds_dropped_without_one_time(lf):
    _, created = create(lf, 'o@example.com', oneTimeAccess=True, viewSeconds=30)
    listed = owned_key(lf, 'o@example.com', created['object']['token'])
    assert listed['view_seconds'] == 30
    update(lf, 'o@example.com', listed['s3_key'], oneTimeAccess=False)
    assert owned_key(lf, 'o@example.com', created['object']['token'])['view_seconds'] is None


def test_raw_refused_for_hold_to_view(lf):
    created = totp_secret(lf, 3, holdToView=True)
    obj = created['object']
    code = created['security']['recoveryCodes'][0]
    resp, _ = access(lf, obj, raw='true', totpCode=code)
    assert resp['statusCode'] == 403 and lf.fail_count(obj['token']) == 0
    assert access(lf, obj, totpCode=code)[1]['holdToView'] is True
