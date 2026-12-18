"""Transaction & logs analysis: CloudWatch Logs Insights over the demo Lambda (API Gateway backend) logs."""
import boto3, time
lg = boto3.client("logs", "us-west-2"); G = "/aws/lambda/hwyuan-demo-items"
now = int(time.time())
def q(title, query):
    qid = lg.start_query(logGroupName=G, startTime=now-86400, endTime=now, queryString=query)["queryId"]
    while (r := lg.get_query_results(queryId=qid))["status"] in ("Running", "Scheduled"): time.sleep(1)
    print("##", title)
    for row in r["results"]: print("  ", {c["field"]: c["value"] for c in row if c["field"] != "@ptr"})
q("invocations & avg duration (ms)", "filter @type='REPORT' | stats count() as invocations, avg(@duration) as avg_ms, max(@maxMemoryUsed/1024/1024) as max_mb")
q("errors", "filter @message like /ERROR|Traceback/ | stats count() as errors")
q("recent REPORT lines", "filter @type='REPORT' | fields @timestamp, @requestId, @duration | sort @timestamp desc | limit 5")
