import json, uuid, boto3
t = boto3.resource("dynamodb").Table("hwyuan-demo-items")

def handler(event, ctx):
    if event.get("httpMethod") == "POST":
        item = {"id": str(uuid.uuid4()), "body": event.get("body") or ""}
        t.put_item(Item=item)
        out = item
    elif event.get("httpMethod") == "GET":
        out = t.scan(Limit=20)["Items"]
    else:  # called from Step Functions
        item = {"id": str(uuid.uuid4()), "body": json.dumps(event)}
        t.put_item(Item=item)
        out = item
    return {"statusCode": 200, "headers": {"content-type": "application/json"}, "body": json.dumps(out)}
