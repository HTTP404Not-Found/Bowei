import secrets, string, subprocess, os, json, hashlib
def gen():
    return (secrets.choice(string.ascii_uppercase)+secrets.choice(string.ascii_lowercase)
            +secrets.choice(string.digits)+secrets.choice("!@$%^&*")
            +''.join(secrets.choice(string.ascii_letters+string.digits+"!@$%^&*") for _ in range(12)))
env = dict(os.environ, AWS_PROFILE="hwyuan", AWS_DEFAULT_REGION="us-west-2", AWS_PAGER="")
POOL="us-west-2_XAPWZNwj1"; CLIENT="43imsqu445q9202lagpnidgnu1"; USER="test@example.com"
pw = gen()
r = subprocess.run(["aws","cognito-idp","admin-set-user-password","--user-pool-id",POOL,
    "--username",USER,"--password",pw,"--permanent"], env=env, capture_output=True, text=True)
assert r.returncode==0, r.stderr
print("admin-set-user-password: OK")

import boto3
from pycognito.aws_srp import AWSSRP
cli = boto3.client("cognito-idp")
srp = AWSSRP(**{"username": USER, "password": pw}, pool_id=POOL, client_id=CLIENT, client=cli)
resp = srp.authenticate_user()
tokens = resp["AuthenticationResult"]
print("SRP authenticate_user: OK, keys:", sorted(tokens.keys()))

import jwt
from jwt import PyJWKClient
jwks_url = f"https://cognito-idp.us-west-2.amazonaws.com/{POOL}/.well-known/jwks.json"
jwks = json.load(open("jwks.json"))
for name in ("IdToken","AccessToken"):
    t = tokens[name]
    hdr = jwt.get_unverified_header(t)
    key = next(k for k in jwks["keys"] if k["kid"]==hdr["kid"])
    pub = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key))
    claims = jwt.decode(t, pub, algorithms=["RS256"],
        audience=CLIENT,
        issuer=f"https://cognito-idp.us-west-2.amazonaws.com/{POOL}",
        options={"verify_aud": name=="id_token"})
    print(f"{name}: sig verified, claims:",
          {k:claims[k] for k in ("iss","aud","sub","token_use","auth_time","exp","scope","version","email","event_id") if k in claims})
json.dump({"sub":claims.get("sub")}, open("token_meta.json","w"))
print("token 內容未輸出（依全域規則）")
