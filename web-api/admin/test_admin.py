import importlib
import json
import boto3
import pytest
from moto import mock_aws
from unittest.mock import Mock


@pytest.fixture
def request_api(monkeypatch):
    for k,v in dict(AWS_ACCESS_KEY_ID='testing', AWS_SECRET_ACCESS_KEY='testing',
                    AWS_DEFAULT_REGION='ap-southeast-1', CLIENT_ID='app', TABLE='test-users').items():
        monkeypatch.setenv(k,v)
    with mock_aws():
        boto3.client('dynamodb').create_table(TableName='test-users', BillingMode='PAY_PER_REQUEST',
            KeySchema=[dict(AttributeName='PK',KeyType='HASH'),dict(AttributeName='SK',KeyType='RANGE')],
            AttributeDefinitions=[dict(AttributeName=x,AttributeType='S') for x in ['PK','SK']])
        app=importlib.import_module('api.app')
        ses=Mock()
        ses.get_account.return_value={'ProductionAccessEnabled':False}
        ses.get_email_identity.return_value={'VerificationStatus':'SUCCESS'}
        monkeypatch.setattr(app,'ses',ses)
        def call(method='GET',body=None,groups='[Admins]',token='access',path='/subscriptions'):
            claims={'cognito:groups':groups,'client_id':'app','sub':'user','token_use':token}
            out=app.handler({'rawPath':path,'body':json.dumps(body or {}),
                'requestContext':{'http':{'method':method},'authorizer':{'jwt':{'claims':claims}}}},None)
            return out['statusCode'], json.loads(out['body'])
        call.ses=ses
        yield call


record=dict(email='first@example.com',region='dl-bmt',active=True,consent=True,direction='ABOVE',threshold=75000)


def test_access(request_api):
    assert request_api(groups='[NotAdmins]')[0]==403
    assert request_api(token='id')[0]==403
    assert request_api(groups=[])[0]==403
    assert request_api(groups=['Admins'])==(200,[])


def test_crud(request_api):
    call=request_api
    assert call('POST',record)[0]==200
    assert call('POST',record)[0]==409
    row=call()[1][0]
    assert row['threshold']=='75000'
    edit=dict(row,threshold=70000,oldRegion='dl-bmt',active=False)
    assert call('PUT',edit)[0]==200
    assert call('PUT',edit)[0]==409
    row=call()[1][0]
    assert not row['active']
    move=dict(row,oldRegion=row['region'],region='gl-pl',email='new@example.com',direction='')
    assert call('PUT',move)[0]==200
    rows=call()[1]
    assert len(rows)==1 and rows[0]['region']=='gl-pl'
    assert call('DELETE',dict(rows[0],oldRegion='gl-pl'))[0]==200
    assert call()==(200,[])


def test_sandbox(request_api):
    request_api.ses.get_email_identity.return_value={'VerificationStatus':'PENDING'}
    assert request_api('POST',record)[0]==400
    assert request_api('POST',dict(record,active=False))[0]==200
    assert request_api('POST',record,path='/verification')==(200,{'state':'PENDING'})
    request_api.ses.create_email_identity.assert_not_called()


@pytest.mark.parametrize('bad',[dict(consent=False),dict(region='fake'),dict(threshold=-1),dict(email='bad')])
def test_validation(request_api,bad):
    assert request_api('POST',{**record,**bad})[0]==400
