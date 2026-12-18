"""Cost Explorer: print this month's cost per service (Lab allows ce:GetCostAndUsage)."""
import boto3, datetime
d = datetime.date.today()
r = boto3.client("ce", "us-east-1").get_cost_and_usage(
    TimePeriod={"Start": d.replace(day=1).isoformat(), "End": d.isoformat()}, Granularity="MONTHLY",
    Metrics=["UnblendedCost"], GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}])
for g in r["ResultsByTime"][0]["Groups"]:
    print(f'{g["Keys"][0]:50s} {float(g["Metrics"]["UnblendedCost"]["Amount"]):10.2f} USD')
