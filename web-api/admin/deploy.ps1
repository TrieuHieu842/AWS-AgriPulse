# Run under PowerShell 7 with the AWS CLI profile for INT.
param([ValidateSet('all','ui','api')][string]$Part='all')
Set-Location $PSScriptRoot
$env:AWS_DEFAULT_REGION='ap-southeast-1'
$ErrorActionPreference='Stop'
function Invoke-AgriCommand { $res=aws @args --output json; if ($LASTEXITCODE -ne 0) {throw 'AWS command failed'}; if ($res) {($res -join "`n")|ConvertFrom-Json -Depth 100} }
$pool='ap-southeast-1_X41mcFB2u'
$domain='agripulse-int-admin-x41mcfb2u'
$site='https://d2escos1j99vfn.cloudfront.net'
$fn='agripulse-int-admin'
$bucket='agripulse-int-application-frontendbucket-npwvearrsxx2'
$client='3jidukqv654n7pp83av3t99f2f'
$table='agripulse-int-notification-Notifications-1SEZBK5D7YL6R'
$roleName='agripulse-int-admin-execution'
$account='828776174296'

$api='8y9p8kn3lb'
$auth='2ajgp8'
$role="arn:aws:iam::${account}:role/$roleName"

if((Invoke-AgriCommand sts get-caller-identity).Account -ne $account){throw 'Wrong AWS account'}
if($Part -ne 'ui'){
    Compress-Archive -Path api/app.py -DestinationPath function.zip -Force
    $config=Invoke-AgriCommand lambda get-function-configuration --function-name $fn
    if($config.Environment.Variables.TABLE -ne $table){throw 'Unexpected table'}
    $null=Invoke-AgriCommand lambda update-function-code --function-name $fn --revision-id $config.RevisionId --zip-file fileb://function.zip
    aws lambda wait function-updated-v2 --function-name $fn
    if($LASTEXITCODE){throw 'Lambda update failed'}
}
if($Part -ne 'api'){
Push-Location ui
try{
npm run build
if($LASTEXITCODE){throw 'Build failed'}
aws s3 cp dist/admin-assets "s3://$bucket/admin-assets/" --recursive --cache-control 'public,max-age=31536000,immutable' --only-show-errors
if($LASTEXITCODE){throw 'Asset upload failed'}
foreach ($path in 'admin','admin/'){
aws s3api put-object --bucket $bucket --key $path --body dist/index.html --content-type 'text/html; charset=utf-8' --cache-control 'no-store,max-age=0' --query ETag
if($LASTEXITCODE){throw 'Page upload failed'}
}
(Invoke-AgriCommand cloudfront create-invalidation --distribution-id E2DIQ79GGHAWJG --paths '/admin' '/admin/').Invalidation.Id
}finally{Pop-Location}
}
