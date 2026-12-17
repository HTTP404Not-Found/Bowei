import secrets, string, subprocess, json, os
# 產生符合 policy 的隨機密碼（不列印）
def gen():
    while True:
        p = (secrets.choice(string.ascii_uppercase) + secrets.choice(string.ascii_lowercase)
             + secrets.choice(string.digits) + secrets.choice("!@$%^&*"))
        p += ''.join(secrets.choice(string.ascii_letters+string.digits+"!@$%^&*") for _ in range(12))
        return p
env = dict(os.environ, AWS_PROFILE="hwyuan", AWS_DEFAULT_REGION="us-west-2", AWS_PAGER="")
def run(*a):
    r = subprocess.run(["aws", *a], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr
tmp = gen()
rc, out, err = run("cognito-idp", "admin-create-user", "--user-pool-id", "us-west-2_XAPWZNwj1",
    "--username", "test@example.com", "--user-attributes", "Name=email,Value=test@example.com",
    "--temporary-password", tmp)
print("admin-create-user rc=", rc)
print(json.dumps(json.loads(out)["User"], ensure_ascii=False, indent=1) if rc==0 else err.strip()[:500])
if rc==0:
    perm = gen()
    rc2, out2, err2 = run("cognito-idp", "admin-set-user-password", "--user-pool-id", "us-west-2_XAPWZNwj1",
        "--username", "test@example.com", "--password", perm, "--permanent")
    print("admin-set-user-password rc=", rc2, err2.strip()[:300] if rc2 else "OK (永久密碼已設定，值未顯示)")
    # 記錄密码指紋供重測（只存 SHA256 前 8 碼）
    import hashlib
    open("pw_fingerprint.txt","w").write(hashlib.sha256(perm.encode()).hexdigest()[:8])
