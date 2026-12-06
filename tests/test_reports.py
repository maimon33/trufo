import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


def test_report_dimension_lists_match_emitted_values():
    import reports
    importlib.reload(reports)

    assert reports.OBJECT_TYPES == ['string', 'boolean', 'toggle']

    assert set(reports.EMAIL_TYPES) == {'verification', 'access_alert', 'magic_link', 'approval_request', 'recipient_verification', 'self_destruct'}

    # security_label() emits 'none' or '+'-joined flags in order notify, totp, approval, recipient
    for label in ('none', 'notify', 'totp', 'approval', 'notify+totp', 'totp+approval', 'notify+totp+approval', 'recipient', 'notify+recipient'):
        assert label in reports.SECURITY_LABELS
