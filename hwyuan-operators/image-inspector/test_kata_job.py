"""Kata Job manifest 產生器測試（任務 1.36）。以 pyyaml 解析驗證結構。"""

from __future__ import annotations

import yaml

import inspector
import kata_job

IMAGE_REF = "registry.example.com/app/web"
DIGEST = "sha256:" + "ab12cd34" * 8  # 64 hex


def _job(doc: str) -> dict:
    return yaml.safe_load(doc)


def test_job_is_batch_v1_with_expected_metadata():
    doc = kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST, namespace="ns-1")
    parsed = _job(doc)
    assert parsed["apiVersion"] == "batch/v1"
    assert parsed["kind"] == "Job"
    assert parsed["metadata"]["name"] == "inspect-" + DIGEST.split(":")[1][:12]
    assert parsed["metadata"]["namespace"] == "ns-1"


def test_runtime_class_kata_and_restart_never():
    parsed = _job(kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST))
    pod = parsed["spec"]["template"]["spec"]
    assert pod["runtimeClassName"] == "kata"
    assert pod["restartPolicy"] == "Never"
    assert parsed["spec"]["backoffLimit"] == 1
    assert parsed["spec"]["ttlSecondsAfterFinished"] == 600


def test_no_service_account_token_and_no_host_network():
    pod = _job(kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST))[
        "spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["hostNetwork"] is False
    assert "serviceAccountName" not in pod


def test_digest_pinned_in_args_and_env():
    parsed = _job(kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST))
    container = parsed["spec"]["template"]["spec"]["containers"][0]
    pinned = f"{IMAGE_REF}@{DIGEST}"
    assert pinned in container["args"]
    env = {e["name"]: e["value"] for e in container["env"]}
    assert env["HWYUAN_IMAGE_REF"] == pinned


def test_security_context_hardened():
    pod = _job(kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST))[
        "spec"]["template"]["spec"]
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
    container = pod["containers"][0]
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]


def test_resources_are_quoted_strings():
    parsed = _job(kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST))
    res = parsed["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert res["requests"] == {"cpu": "250m", "memory": "256Mi"}
    assert res["limits"] == {"cpu": "1", "memory": "1Gi"}
    # cpu limit "1" 必須是字串而非整數
    assert isinstance(res["limits"]["cpu"], str)


def test_network_policy_blocks_private_cidrs():
    job_name = kata_job._job_name_for(DIGEST)
    parsed = yaml.safe_load(kata_job.build_egress_network_policy(job_name))
    assert parsed["kind"] == "NetworkPolicy"
    egress = parsed["spec"]["egress"]
    internet_rule = egress[0]
    block = internet_rule["to"][0]["ipBlock"]
    assert block["cidr"] == "0.0.0.0/0"
    assert block["except"] == kata_job.EGRESS_BLOCKED_CIDRS
    ports = {p["port"] for p in internet_rule["ports"]}
    assert ports == {443, 80}
    # DNS 規則限縮到 kube-system
    dns_rule = egress[1]
    assert dns_rule["to"][0]["namespaceSelector"]["matchLabels"][
        "kubernetes.io/metadata.name"] == "kube-system"
    assert {p["port"] for p in dns_rule["ports"]} == {53}


def test_blocked_cidrs_match_inspector_private_ranges():
    samples = {
        "127.0.0.0/8": "127.0.0.1",
        "10.0.0.0/8": "10.1.2.3",
        "172.16.0.0/12": "172.20.0.5",
        "192.168.0.0/16": "192.168.1.1",
        "169.254.0.0/16": "169.254.169.254",
    }
    assert sorted(kata_job.EGRESS_BLOCKED_CIDRS) == sorted(
        str(net) for net in inspector._PRIVATE_V4_NETWORKS)
    for cidr in kata_job.EGRESS_BLOCKED_CIDRS:
        assert inspector.is_private_address(samples[cidr]) is True
    assert inspector.is_private_address("8.8.8.8") is False


def test_invalid_inputs_rejected():
    with __import__("pytest").raises(ValueError):
        kata_job.build_kata_inspection_job(IMAGE_REF, "sha256:short")
    with __import__("pytest").raises(ValueError):
        kata_job.build_kata_inspection_job('bad ref"quote', DIGEST)
    with __import__("pytest").raises(ValueError):
        kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST, job_name="Bad_Name")
    with __import__("pytest").raises(ValueError):
        kata_job.build_kata_inspection_job(IMAGE_REF, DIGEST, namespace="NS!")


def test_bundle_contains_job_and_policy():
    bundle = kata_job.build_inspection_bundle(IMAGE_REF, DIGEST)
    docs = [d for d in bundle.split("\n---\n") if d.strip()]
    assert len(docs) == 2
    kinds = {yaml.safe_load(d)["kind"] for d in docs}
    assert kinds == {"Job", "NetworkPolicy"}


def test_deterministic_output():
    a = kata_job.build_inspection_bundle(IMAGE_REF, DIGEST)
    b = kata_job.build_inspection_bundle(IMAGE_REF, DIGEST)
    assert a == b


def test_custom_job_name_and_resources():
    doc = kata_job.build_kata_inspection_job(
        IMAGE_REF, DIGEST, job_name="my-inspect",
        cpu_request="500m", memory_limit="2Gi", ttl_seconds=120, backoff_limit=0)
    parsed = _job(doc)
    assert parsed["metadata"]["name"] == "my-inspect"
    assert parsed["spec"]["backoffLimit"] == 0
    assert parsed["spec"]["ttlSecondsAfterFinished"] == 120
    res = parsed["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert res["requests"]["cpu"] == "500m"
    assert res["limits"]["memory"] == "2Gi"