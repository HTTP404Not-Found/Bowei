"""濫用防護進階服務（工作包 Z，任務 2.3）。

四個 DoD 項目的後端落點：

1. **高風險映像清單**：``data/abuse.yaml`` 的 ``high_risk_images``
   （設定檔＋查詢 API ``GET /v1/abuse/high-risk-images``、
   ``POST /v1/abuse/check-image``）。比對採「不區分大小寫子字串」，
   正式准入應在 Kyverno／image-inspector 以 digest 比對（未解決，
   見 WORKPKG-Z.md）。
2. **出網流量異常告警**：``evaluate_egress`` — 單租戶每小時出網
   GiB 超過門檻即告警，並寫 AuditLog（action ``abuse.alert_raised``）。
3. **CPU 長時間滿載告警**：``evaluate_cpu`` — 使用率 ≥ 門檻且持續
   分鐘數 ≥ 門檻才告警（單次取樣不告警，避免合法 batch 誤報）。
4. **手機驗證 skeleton**：``start_phone_verification``／
   ``verify_phone_code`` — OTP 產生（secrets）、雜湊入庫、有效期限、
   嘗試次數鎖定；送達走 ``SmsSender`` Protocol，預設 ``MockSmsSender``
   **不真的送 SMS**、簡訊內容不落 AuditLog（只寫事件，不寫驗證碼）。

門檻值全部來自 ``data/abuse.yaml``（【推定】值，待營運定案）。
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

import yaml
from sqlalchemy.orm import Session

from app.models import AuditLog, PhoneVerification, Tenant, TrustLevel
from app.services import trust as trust_svc
from app.services.alerts import notify_alert

DEFAULT_ABUSE_PATH = Path(__file__).resolve().parents[2] / "data" / "abuse.yaml"

PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")


class AbuseConfigError(Exception):
    """abuse.yaml 不符合-schema 時擲出。"""


class PhoneVerificationError(Exception):
    """手機驗證失敗（格式、過期、嘗試次數鎖死、碼錯誤）。"""

    def __init__(self, reason: str, *, locked: bool = False):
        self.reason = reason
        self.locked = locked
        super().__init__(reason)


# ---------- 設定載入 ----------

REQUIRED_ALERT_KEYS = {"egress_gib_per_hour", "cpu_sustained_percent",
                       "cpu_sustained_minutes"}
REQUIRED_OTP_KEYS = {"code_length", "ttl_seconds", "max_attempts"}


def load_abuse_config(path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else DEFAULT_ABUSE_PATH
    if not p.exists():
        raise AbuseConfigError(f"abuse 設定檔不存在：{p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}

    images = raw.get("high_risk_images")
    if not isinstance(images, list) or not images:
        raise AbuseConfigError("high_risk_images 必須為非空 list")
    for i, entry in enumerate(images):
        if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str) \
                or not entry["pattern"].strip():
            raise AbuseConfigError(f"high_risk_images[{i}] 需含非空 pattern")
        if entry.get("severity") not in ("deny", "review"):
            raise AbuseConfigError(f"high_risk_images[{i}].severity 需為 deny|review")

    alerts = raw.get("alerts")
    if not isinstance(alerts, dict) or not REQUIRED_ALERT_KEYS <= set(alerts):
        raise AbuseConfigError(f"alerts 缺少鍵：{sorted(REQUIRED_ALERT_KEYS)}")
    for key in REQUIRED_ALERT_KEYS:
        if not isinstance(alerts[key], (int, float)) or alerts[key] <= 0:
            raise AbuseConfigError(f"alerts.{key} 需為正數")

    otp = raw.get("otp")
    if not isinstance(otp, dict) or not REQUIRED_OTP_KEYS <= set(otp):
        raise AbuseConfigError(f"otp 缺少鍵：{sorted(REQUIRED_OTP_KEYS)}")
    for key in REQUIRED_OTP_KEYS:
        if not isinstance(otp[key], int) or otp[key] <= 0:
            raise AbuseConfigError(f"otp.{key} 需為正整數")

    return {"high_risk_images": images, "alerts": alerts, "otp": otp}


_config: Optional[Dict[str, Any]] = None


def get_abuse_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """模組級單例（惰性載入）。測試可传 path 或 monkeypatch。"""
    global _config
    if _config is None:
        _config = load_abuse_config(path)
    return _config


# ---------- 1. 高風險映像清單 ----------

def list_high_risk_images() -> List[Dict[str, str]]:
    return list(get_abuse_config()["high_risk_images"])


def check_high_risk_image(image: str) -> Optional[Dict[str, str]]:
    """比對映像引用；命中回傳該清單條目（含 pattern/reason/severity），
    未命中回 None。比對：不區分大小寫子字串。"""
    lowered = (image or "").lower()
    for entry in get_abuse_config()["high_risk_images"]:
        if entry["pattern"].lower() in lowered:
            return dict(entry)
    return None


# ---------- 2/3. 告警门槛检制 ----------

class AlertDecision:
    """告警評估結果。"""

    def __init__(self, *, alerted: bool, alert_type: Optional[str],
                 threshold: Optional[float], value: float, detail: str):
        self.alerted = alerted
        self.alert_type = alert_type
        self.threshold = threshold
        self.value = value
        self.detail = detail

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alerted": self.alerted,
            "alert_type": self.alert_type,
            "threshold": self.threshold,
            "value": self.value,
            "detail": self.detail,
        }


def evaluate_egress(tenant_id: str, egress_gib_per_hour: float,
                    db: Optional[Session] = None) -> AlertDecision:
    """出網流量異常：單租戶每小時出網 GiB > 門檻 → 告警。

    ``db`` 给定時且告警成立，寫 AuditLog（action ``abuse.alert_raised``）。
    """
    threshold = float(get_abuse_config()["alerts"]["egress_gib_per_hour"])
    alerted = egress_gib_per_hour > threshold
    detail = (
        f"租戶 {tenant_id} 出網流量 {egress_gib_per_hour} GiB/h 超過門檻 {threshold} GiB/h"
        if alerted else
        f"租戶 {tenant_id} 出網流量 {egress_gib_per_hour} GiB/h 未超過門檻 {threshold} GiB/h"
    )
    decision = AlertDecision(alerted=alerted, alert_type="egress_anomaly",
                             threshold=threshold, value=egress_gib_per_hour,
                             detail=detail)
    if alerted and db is not None:
        _record_alert(db, tenant_id, decision)
    return decision


def evaluate_cpu(tenant_id: str, cpu_percent: float, duration_minutes: float,
                 db: Optional[Session] = None) -> AlertDecision:
    """CPU 長時間滿載：使用率 ≥ 門檻 **且** 持續分鐘數 ≥ 門檻才告警。

    單次取樣（duration_minutes 小於門檻）不告警——合法 batch 工作負載
    也會短暫滿載（phase2-remaining.md §1.5）。
    """
    cfg = get_abuse_config()["alerts"]
    pct_threshold = float(cfg["cpu_sustained_percent"])
    min_threshold = float(cfg["cpu_sustained_minutes"])
    alerted = cpu_percent >= pct_threshold and duration_minutes >= min_threshold
    detail = (
        f"租戶 {tenant_id} CPU {cpu_percent}% 持續 {duration_minutes} 分鐘，"
        f"達門檻 {pct_threshold}%／{min_threshold} 分鐘"
        if alerted else
        f"租戶 {tenant_id} CPU {cpu_percent}% 持續 {duration_minutes} 分鐘，"
        f"未達門檻 {pct_threshold}%／{min_threshold} 分鐘"
    )
    decision = AlertDecision(alerted=alerted, alert_type="cpu_sustained",
                             threshold=pct_threshold, value=cpu_percent,
                             detail=detail)
    if alerted and db is not None:
        _record_alert(db, tenant_id, decision)
    return decision


def _record_alert(db: Session, tenant_id: str, decision: AlertDecision) -> None:
    db.add(AuditLog(
        tenant_id=tenant_id,
        actor="system",
        action="abuse.alert_raised",
        target=decision.alert_type,
        detail=decision.to_dict(),
    ))
    db.commit()
    # 工作包 IZ（2.3）：AuditLog 之外再經可插拔 notifier 發外部通知
    # （預設 logging；ABUSE_ALERT_BACKEND=boto3 時送真 SNS）。
    # best-effort：通知失敗不影響 AuditLog 與 API 回應。
    notify_alert(
        decision.alert_type or "unknown",
        tenant_id,
        {**decision.to_dict(), "tenant_id": tenant_id},
    )


# ---------- 4. 手機驗證 skeleton（OTP，不真送 SMS） ----------

class SmsSender(Protocol):
    """簡訊送達介面。真實供應商（待 1.47 同批確認【推定】）實作同介面。"""

    def send(self, phone: str, message: str) -> None: ...


class MockSmsSender:
    """本地模擬送達：只把訊息記在記憶體，不送任何外部請求。"""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, phone: str, message: str) -> None:
        self.sent.append((phone, message))


_sms_sender: SmsSender = MockSmsSender()


def set_sms_sender(sender: SmsSender) -> None:
    global _sms_sender
    _sms_sender = sender


def get_sms_sender() -> SmsSender:
    return _sms_sender


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    """SQLite 回傳 naive datetime；一律視為 UTC 再比較。"""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def start_phone_verification(db: Session, tenant: Tenant,
                             phone: str) -> PhoneVerification:
    """開始手機驗證：產生 OTP、入庫（只存雜湊）、經 MockSmsSender 送達。

    回傳的 ``PhoneVerification`` 不含可回放代碼；驗證碼只存在訊息內
    （MockSmsSender.sent 供測試／開發檢視），**不寫入 AuditLog**。
    """
    if not PHONE_RE.match(phone or ""):
        raise PhoneVerificationError("手機號碼格式不合法（8–15 位數字，可帶 +）")

    otp_cfg = get_abuse_config()["otp"]
    code = "".join(secrets.choice("0123456789") for _ in range(otp_cfg["code_length"]))
    now = datetime.now(timezone.utc)

    # 同一租戶舊的未驗證記錄作廢（只保留最新一筆 pending）
    stale = db.query(PhoneVerification).filter(
        PhoneVerification.tenant_id == tenant.id,
        PhoneVerification.verified_at.is_(None),
    ).all()
    for row in stale:
        row.expires_at = now  # 立即過期

    pv = PhoneVerification(
        tenant_id=tenant.id,
        phone_number=phone,
        code_hash=_hash_code(code),
        expires_at=now + timedelta(seconds=otp_cfg["ttl_seconds"]),
        attempts=0,
    )
    db.add(pv)
    db.add(AuditLog(
        tenant_id=tenant.id,
        actor="system",
        action="abuse.phone_otp_sent",
        target=phone,
        detail={"code_length": otp_cfg["code_length"],
                "ttl_seconds": otp_cfg["ttl_seconds"]},
    ))
    db.commit()
    db.refresh(pv)

    get_sms_sender().send(phone, f"【hwyuan】驗證碼：{code}（{otp_cfg['ttl_seconds'] // 60} 分鐘內有效）")
    return pv


def verify_phone_code(db: Session, tenant: Tenant, code: str) -> PhoneVerification:
    """驗證最新一筆 pending OTP。

    - 過期／無 pending → PhoneVerificationError
    - 碼錯誤 → attempts+1；達 max_attempts 鎖定（locked=True）
    - 正確 → verified_at 落章；TrustLevel 由 new 升級為 standard
      （完整信任聯動含付款驗證屬 1.49，見 WORKPKG-Z.md）
    """
    otp_cfg = get_abuse_config()["otp"]
    pv = db.query(PhoneVerification).filter(
        PhoneVerification.tenant_id == tenant.id,
        PhoneVerification.verified_at.is_(None),
    ).order_by(PhoneVerification.created_at.desc()).first()
    if pv is None:
        raise PhoneVerificationError("沒有待驗證的手機驗證請求")

    now = datetime.now(timezone.utc)
    if _as_utc(pv.expires_at) <= now:
        raise PhoneVerificationError("驗證碼已過期")
    if pv.attempts >= otp_cfg["max_attempts"]:
        raise PhoneVerificationError("嘗試次數已達上限，驗證已鎖定", locked=True)

    if not secrets.compare_digest(_hash_code(code or ""), pv.code_hash):
        pv.attempts += 1
        db.commit()
        if pv.attempts >= otp_cfg["max_attempts"]:
            raise PhoneVerificationError("驗證碼錯誤且嘗試次數已達上限，已鎖定",
                                         locked=True)
        raise PhoneVerificationError("驗證碼錯誤")

    pv.verified_at = now
    upgraded = False
    if tenant.trust_level == TrustLevel.NEW:
        tenant.trust_level = TrustLevel.STANDARD
        upgraded = True
    db.add(AuditLog(
        tenant_id=tenant.id,
        actor="system",
        action="abuse.phone_verified",
        target=pv.phone_number,
        detail={"trust_upgraded": upgraded},
    ))
    db.commit()
    db.refresh(pv)
    if upgraded:
        # 1.49（連動 1.19a）：升级后同步 namespace 信任标签＋审计
        # （trust.label_synced）；in-memory syncer 預設，見 services/trust.py。
        trust_svc.sync_tenant_trust(
            db, tenant, actor="system", reason="phone_verified_upgrade")
    return pv