output "guardduty_detector_id" {
  description = "GuardDuty detector ID（enable_guardduty=false 時為空清單）"
  value       = try(module.guardduty[0].detector_id, null)
}