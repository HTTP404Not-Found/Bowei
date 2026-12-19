"""Minimal deploy of CloudFormation+DynamoDB, Lambda, API Gateway, Step Functions, CloudTrail, Budgets.
Credentials come from env vars (AWS_ACCESS_KEY_ID etc). Region us-west-2. Idempotent-ish."""
import boto3, io, json, time, zipfile, pathlib
R = "us-west-2"; here = pathlib.Path(__file__).parent
acct = boto3.client("sts").get_caller_identity()["Account"]
import os
role = os.environ.get("ROLE_ARN", f"arn:aws:iam::{acct}:role/LabRole")  # 新帳號：自建角色 ARN 放 ROLE_ARN
def step(n):
    print("==", n)

step("CloudFormation -> DynamoDB")
cfn = boto3.client("cloudformation", R)
try:
    cfn.create_stack(StackName="hwyuan-demo", TemplateBody=(here/"demo-stack.cfn.yaml").read_text())
except cfn.exceptions.AlreadyExistsException: pass
cfn.get_waiter("stack_create_complete").wait(StackName="hwyuan-demo")

step("Lambda")
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z: z.write(here/"lambda_items.py", "lambda_items.py")
lam = boto3.client("lambda", R)
try:
    fn = lam.create_function(FunctionName="hwyuan-demo-items", Runtime="python3.12", Role=role,
        Handler="lambda_items.handler", Code={"ZipFile": buf.getvalue()}, Timeout=10)
except lam.exceptions.ResourceConflictException:
    fn = lam.update_function_code(FunctionName="hwyuan-demo-items", ZipFile=buf.getvalue())
fn_arn = fn["FunctionArn"]; time.sleep(5)

step("API Gateway")
ag = boto3.client("apigateway", R)
apis = [a for a in ag.get_rest_apis()["items"] if a["name"] == "hwyuan-demo-api"]
api = apis[0] if apis else ag.create_rest_api(name="hwyuan-demo-api")
root = [r for r in ag.get_resources(restApiId=api["id"])["items"] if r["path"] == "/"][0]["id"]
res = [r for r in ag.get_resources(restApiId=api["id"])["items"] if r["path"] == "/items"]
rid = res[0]["id"] if res else ag.create_resource(restApiId=api["id"], parentId=root, pathPart="items")["id"]
uri = f"arn:aws:apigateway:{R}:lambda:path/2015-03-31/functions/{fn_arn}/invocations"
for m in ("GET", "POST"):
    ag.put_method(restApiId=api["id"], resourceId=rid, httpMethod=m, authorizationType="NONE")
    ag.put_integration(restApiId=api["id"], resourceId=rid, httpMethod=m, type="AWS_PROXY", integrationHttpMethod="POST", uri=uri)
try:
    lam.add_permission(FunctionName="hwyuan-demo-items", StatementId="apigw", Action="lambda:InvokeFunction",
        Principal="apigateway.amazonaws.com", SourceArn=f"arn:aws:execute-api:{R}:{acct}:{api['id']}/*/*/items")
except lam.exceptions.ResourceConflictException: pass
ag.create_deployment(restApiId=api["id"], stageName="prod")
url = f"https://{api['id']}.execute-api.{R}.amazonaws.com/prod/items"
print("API URL:", url)

step("Step Functions")
sf = boto3.client("stepfunctions", R)
definition = json.dumps({"StartAt": "WriteItem", "States": {
  "WriteItem": {"Type": "Task", "Resource": fn_arn, "Next": "Done"},
  "Done": {"Type": "Succeed"}}})
sms = [s for s in sf.list_state_machines()["stateMachines"] if s["name"] == "hwyuan-demo-flow"]
sm_arn = sms[0]["stateMachineArn"] if sms else sf.create_state_machine(name="hwyuan-demo-flow", definition=definition, roleArn=role)["stateMachineArn"]
ex = sf.start_execution(stateMachineArn=sm_arn, input=json.dumps({"from": "step-functions"}))
print("SFN execution:", ex["executionArn"])

step("CloudTrail")
try:
    s3 = boto3.client("s3", R); b = f"hwyuan-trail-{acct}"
    s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": R})
    pol = {"Version": "2012-10-17", "Statement": [
      {"Sid": "a", "Effect": "Allow", "Principal": {"Service": "cloudtrail.amazonaws.com"}, "Action": "s3:GetBucketAcl", "Resource": f"arn:aws:s3:::{b}"},
      {"Sid": "w", "Effect": "Allow", "Principal": {"Service": "cloudtrail.amazonaws.com"}, "Action": "s3:PutObject", "Resource": f"arn:aws:s3:::{b}/AWSLogs/{acct}/*", "Condition": {"StringEquals": {"s3:x-amz-acl": "bucket-owner-full-control"}}}]}
    s3.put_bucket_policy(Bucket=b, Policy=json.dumps(pol))
    ct = boto3.client("cloudtrail", R)
    ct.create_trail(Name="hwyuan-trail", S3BucketName=b); ct.start_logging(Name="hwyuan-trail")
    print("trail started")
except Exception as e: print("CloudTrail FAILED:", e)

step("Budgets")
try:
    boto3.client("budgets", "us-east-1").create_budget(AccountId=acct, Budget={"BudgetName": "hwyuan-monthly",
        "BudgetLimit": {"Amount": "50", "Unit": "USD"}, "TimeUnit": "MONTHLY", "BudgetType": "COST"})
    print("budget created")
except Exception as e: print("Budgets:", str(e)[:150])
