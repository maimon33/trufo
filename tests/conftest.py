import importlib
import os
import sys
from unittest.mock import MagicMock

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

os.environ.update({
    'AWS_ACCESS_KEY_ID': 'testing',
    'AWS_SECRET_ACCESS_KEY': 'testing',
    'AWS_DEFAULT_REGION': 'us-east-1',
    'S3_BUCKET_NAME': 'trufo-test',
    'ENCRYPTION_KEY': 'test-encryption-key',
    'SESSION_SIGNING_KEY': 'test-session-key',
})


@pytest.fixture
def lf():
    with mock_aws():
        boto3.client('s3').create_bucket(Bucket='trufo-test')
        import lambda_function
        module = importlib.reload(lambda_function)
        module.ses_client = MagicMock()
        module.cloudwatch_client = MagicMock()
        module.RECIPIENT_SEND_MIN_SECONDS = 0
        yield module
