variable "district_name" {
  description = "Human-readable district name"
  type        = string
}

variable "project_id" {
  description = "GCP project id for this district"
  type        = string
}

variable "create_project" {
  description = "Create the project (new districts) or adopt an existing one"
  type        = bool
  default     = false
}

variable "billing_account" {
  description = "Billing account id; required when create_project is true"
  type        = string
  default     = ""
}

variable "region" {
  description = "Region for district resources"
  type        = string
  default     = "us-central1"
}

variable "image" {
  description = "Pipeline job container image (Artifact Registry URL)"
  type        = string
}

variable "google_drive_folder_id" {
  description = "Drive folder receiving delivered files"
  type        = string
  default     = ""
}

variable "schools" {
  description = "AISR school id -> IC calendar code without its school year (\"\" when rosters are uploaded by hand). A wrong code sends a school's students to another school's nurse"
  type        = map(string)
}

variable "infinite_campus" {
  description = "The district's Infinite Campus; empty base_url: rosters are uploaded by hand"
  type = object({
    base_url      = string
    app_name      = string
    roster_filter = string
  })
  default = { base_url = "", app_name = "", roster_filter = "" }
}

variable "aisr" {
  description = "MDH's AISR, the same for every district"
  type = object({
    auth_url    = string
    api_url     = string
    upload_host = string
  })
  default = {
    auth_url    = "https://authenticator4.web.health.state.mn.us"
    api_url     = "https://aisr-api.web.health.state.mn.us"
    upload_host = "mdh-aisr-immunization-ingest-us-east-2-100582527228.s3.us-east-2.amazonaws.com"
  }
}

variable "schedule" {
  description = "Cron for run: opens a period (rosters go to MIIC, nurses are emailed)"
  type        = string
  default     = "9 2 28 * *"
}

variable "period_format" {
  description = "Roster period key (QUERY_PERIOD_FORMAT): one submission per school per period. \"%Y-%m\" monthly; \"%Y-%m-{half}\" twice a month (1st-15th, 16th-end)"
  type        = string
  default     = "%Y-%m"
}

variable "tick_schedule" {
  description = "Cron for tick: advances the open period (staging, diff, delivery)"
  type        = string
  default     = "17 */3 * * *"
}

variable "canary_schedule" {
  description = "Cron for the read-only canary: the day before the run, and every Monday (day-of-month OR day-of-week)"
  type        = string
  default     = "9 2 27 * 1"
}

variable "time_zone" {
  description = "District time zone: schedulers, roster periods, delivery dates"
  type        = string
  default     = "America/Chicago"
}

variable "alert_email" {
  description = "Email for failure alerts; empty disables the channel"
  type        = string
  default     = ""
}

variable "deployer_service_account" {
  description = "CI deployer allowed to act as the job SA; empty disables"
  type        = string
  default     = ""
}
