resource "google_cloud_run_v2_job" "pipeline" {
  project  = local.project_id
  location = var.region
  name     = "pipeline-job"

  template {
    template {
      service_account = google_service_account.job.email
      timeout         = "3600s" # an execution never waits; ticks span the wait
      max_retries     = 0       # reruns are a human decision; the ledger records them

      containers {
        image = var.image

        env {
          name  = "DATA_BUCKET"
          value = google_storage_bucket.data.name
        }
        env {
          name  = "GCP_PROJECT"
          value = local.project_id
        }
        env {
          name  = "GOOGLE_DRIVE_FOLDER_ID"
          value = var.google_drive_folder_id
        }
        # Roster periods and delivery dates are district-local, the same
        # zone the schedulers run in.
        env {
          name  = "DISTRICT_TIME_ZONE"
          value = var.time_zone
        }
        # One roster per school per period; must match the run schedule
        # (twice a month: "%Y-%m-{half}" with runs on the 13th and 28th).
        env {
          name  = "QUERY_PERIOD_FORMAT"
          value = var.period_format
        }
        env {
          name  = "SCHOOLS"
          value = join(",", [for id, calendar in var.schools : calendar == "" ? id : "${id}=${calendar}"])
        }
        env {
          name  = "AISR_AUTH_URL"
          value = var.aisr.auth_url
        }
        env {
          name  = "AISR_API_URL"
          value = var.aisr.api_url
        }
        env {
          name  = "AISR_UPLOAD_HOST"
          value = var.aisr.upload_host
        }
        env {
          name  = "IC_BASE_URL"
          value = var.infinite_campus.base_url
        }
        env {
          name  = "IC_APP_NAME"
          value = var.infinite_campus.app_name
        }
        env {
          name  = "IC_ROSTER_FILTER"
          value = var.infinite_campus.roster_filter
        }

        resources {
          limits = {
            memory = "512Mi"
            cpu    = "1"
          }
        }
      }
    }
  }

  lifecycle {
    # CI updates the image tag on deploy (and gcloud stamps its client
    # metadata while doing so); Terraform must not fight either.
    ignore_changes = [
      template[0].template[0].containers[0].image,
      client,
      client_version,
    ]
  }

  depends_on = [google_project_service.apis]
}
