# ---------- 2.12 環境變數化：env 命名前綴 locals 層（WORKPKG-MI） ----------
#
# 設計依據：docs/evaluations/staging-env.md §2–§4（同一份 Terraform 以 env 變數
# 切換環境，不 fork codebase；staging 命名加前綴避免與 lab/prod 資源混淆）。
# 2.12 DoD「同一套 Terraform 以變數產生 staging」的程式碼層落地。
#
# 規則：
# - env="lab"（預設）：effective prefix＝var.name_prefix，與 Lab 現況
#   （CLI 建立的 hwyuan-* 資源）完全一致，向後相容、零漂移。
# - env="staging"/"prod"：effective prefix＝"${var.name_prefix}-${var.env}"
#   （例：hwyuan-staging）。
# - 切環境只改 var.env（例：terraform plan -var-file=envs/staging.tfvars）；
#   不要同時改 var.name_prefix，避免疊出雙環境後綴。
# - 本層只影響「命名」；state 隔離（S3 backend key 按環境區分）見 TFSTATE.md，
#   apply 級動作待正式帳號（WORKPKG-IG §六 IG-3）。

locals {
  effective_name_prefix = var.env == "lab" ? var.name_prefix : "${var.name_prefix}-${var.env}"
}