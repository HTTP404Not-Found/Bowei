import json, os
import boto3

sns = boto3.client('sns', region_name='us-west-2')
TOPIC = os.environ['SNS_TOPIC_ARN']  # 由 Terraform lab-misc 注入

def handler(event, context):
    body = event.get('body') or '{}'
    try:
        alerts = json.loads(body)
    except Exception:
        alerts = []
    if isinstance(alerts, dict):
        alerts = [alerts]
    lines = []
    for a in alerts:
        lbl = a.get('labels', {}) or {}
        ann = a.get('annotations', {}) or {}
        desc = ann.get('description') or ann.get('summary') or ''
        lines.append("[%s] %s ns=%s sev=%s %s" % (
            str(a.get('status', '?')).upper(), lbl.get('alertname', '?'),
            lbl.get('namespace', '-'), lbl.get('severity', '-'), desc))
    msg = "\n".join(lines) if lines else "(empty alert set)"
    resp = sns.publish(TopicArn=TOPIC, Subject='Alertmanager via UA4 bridge'[:100], Message=msg[:2000])
    return {'statusCode': 200, 'body': json.dumps({'messageId': resp['MessageId'], 'count': len(lines)})}
