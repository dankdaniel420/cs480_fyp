resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${var.project_name}-${var.environment}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

# azurerm can't set environmentMode, and Azure created this as Express, which
# rejects Azure Files, Key Vault secrets, jobs and internal app URLs.
# Thus we use azapi to create the environment with WorkloadProfiles mode, and then
# azurerm can manage the rest of the environment and its apps.
resource "azapi_resource" "container_app_environment" {
  type                      = "Microsoft.App/managedEnvironments@2026-07-01"
  name                      = "cae-${var.project_name}-${var.environment}"
  parent_id                 = azurerm_resource_group.this.id
  location                  = azurerm_resource_group.this.location
  schema_validation_enabled = false

  body = {
    properties = {
      environmentMode  = "WorkloadProfiles"
      workloadProfiles = [{ name = "Consumption", workloadProfileType = "Consumption" }]
      appLogsConfiguration = {
        destination = "log-analytics"
        logAnalyticsConfiguration = {
          customerId = azurerm_log_analytics_workspace.this.workspace_id
        }
      }
    }
  }

  # the workspace key stays out of plan output
  sensitive_body = {
    properties = {
      appLogsConfiguration = {
        logAnalyticsConfiguration = {
          sharedKey = azurerm_log_analytics_workspace.this.primary_shared_key
        }
      }
    }
  }
}

resource "azurerm_container_app_environment_storage" "app" {
  for_each                     = azurerm_storage_share.app
  name                         = each.key
  container_app_environment_id = azapi_resource.container_app_environment.id
  account_name                 = azurerm_storage_account.this.name
  share_name                   = each.value.name
  access_key                   = azurerm_storage_account.this.primary_access_key
  access_mode                  = "ReadWrite"
}

locals {
  # Apps in one Container Apps environment reach each other at http://<app-name>
  # once they have ingress, as compose services do by service name.
  url = { for k in ["incoming", "judge", "data", "ingestion-cleaning", "rca", "monitoring", "detection", "forecasting"] : k => "http://ca-${k}-${var.environment}" }

  # For use of service bus
  servicebus_env = {
    SERVICEBUS_TOPIC    = azurerm_servicebus_topic.anomaly_events.name
    BLOB_CONTAINER_NAME = azurerm_storage_container.cleaned_data.name
  }
  consumer_secrets = {
    SERVICEBUS_CONN_STR             = "servicebus-listen-conn-str"
    AZURE_STORAGE_CONNECTION_STRING = "storage-connection-string"
  }

  gateway_env = {
    ENV                  = "production" # turns on Secure cookies
    JUDGE_URL            = local.url.judge
    DATA_URL             = local.url.data
    RCA_URL              = local.url.rca
    MONITORING_URL       = local.url.monitoring
    INCOMING_URL         = local.url.incoming
    INGESTION_URL        = local.url["ingestion-cleaning"]
    DETECTION_URL        = local.url.detection
    FORECASTING_URL      = local.url.forecasting
    DEMO_MODE            = var.demo_mode ? "true" : "false"
    BOOTSTRAP_ADMIN_USER = "admin"
    JWT_KEY_ID           = local.jwt_key_id
    JWT_PUBLIC_KEYS      = local.jwt_public_keys
  }
  gateway_secret_env = {
    POSTGRES_DSN             = "gateway-database-url"
    JWT_PRIVATE_KEY          = "jwt-private-key"
    BOOTSTRAP_ADMIN_PASSWORD = "gateway-admin-password"
  }

  # Every entry ends up with the same keys so for_each sees one shape: the
  # optional ones (ingress, command) are filled in from service_defaults.
  # secret_env maps ENV_VAR => Key Vault secret name; mounts maps share => path.
  # The three consumers keep history in memory, so exactly one replica each.
  service_defaults = { ingress = true, command = null }
  services         = { for k, v in local.service_specs : k => merge(local.service_defaults, v) }

  service_specs = {
    incoming = {
      cpu      = 0.25
      memory   = "0.5Gi"
      min_reps = 1 # the replay cursor is in memory; scaling to 0 restarts the replay
      max_reps = 1
      external = false
      mounts   = { "incoming-data" = "/app/share" }
      env = {
        DATA_DIR         = "/app/share/pending"
        REPLAY_FILE      = "/app/share/telemetry.csv"
        REPLAY_SEED_ROWS = "2688"
        REPLAY_ROWS      = "1"
        DEMO_MODE        = var.demo_mode ? "true" : "false"
      }
      secret_env = {}
    }
    ingestion_cleaning = {
      cpu      = 0.5
      memory   = "1Gi"
      min_reps = 0 # woken by the cron job's call
      max_reps = 1
      external = false
      mounts   = {}
      env      = merge(local.servicebus_env, { INCOMING_SERVICE_URL = local.url.incoming })
      secret_env = {
        AZURE_STORAGE_CONNECTION_STRING = "storage-connection-string"
        SERVICEBUS_CONN_STR             = "servicebus-publish-conn-str"
      }
    }
    detection = {
      cpu        = 1.0
      memory     = "2Gi"
      min_reps   = 1
      max_reps   = 1
      external   = false
      mounts     = {}
      env        = merge(local.servicebus_env, { SERVICEBUS_SUBSCRIPTION = "detection", JUDGE_URL = "${local.url.judge}/submit" })
      secret_env = local.consumer_secrets
    }
    prediction = {
      cpu      = 0.5
      memory   = "1Gi"
      min_reps = 1
      max_reps = 1
      external = false
      mounts   = { "prediction-state" = "/app/state" }
      env = merge(local.servicebus_env, {
        SERVICEBUS_SUBSCRIPTION = "prediction"
        JUDGE_URL               = "${local.url.judge}/submit"
        MODEL_PATH              = "/app/models/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib" # baked in; a promoted one in models replaces it
        STATE_PATH              = "/app/state/state.json"
        PREDICTIONS_TOPIC       = azurerm_servicebus_topic.predictions.name
        PREDICTIONS_CONTAINER   = azurerm_storage_container.model_data["predictions"].name
        MODELS_CONTAINER        = azurerm_storage_container.model_data["models"].name
      })
      # It consumes anomaly-events and publishes to predictions: both keys.
      secret_env = merge(local.consumer_secrets, { SERVICEBUS_PUBLISH_CONN_STR = "servicebus-publish-conn-str" })
    }
    forecasting = {
      cpu      = 2.0
      memory   = "4Gi" # Chronos-2 on CPU
      min_reps = 1
      max_reps = 1
      external = false
      mounts   = {}
      env = merge(local.servicebus_env, {
        SERVICEBUS_SUBSCRIPTION = "forecasting"
        JUDGE_URL               = "${local.url.judge}/submit"
        JUDGE_FORECASTS_URL     = "${local.url.judge}/forecasts"
      })
      secret_env = local.consumer_secrets
    }
    judge = {
      cpu        = 0.5
      memory     = "1Gi"
      min_reps   = 1 # the consumers post to it on every batch
      max_reps   = 1
      external   = false
      mounts     = {}
      env        = { ENV = "production", JUDGE_CONFIRM_THRESHOLD = "0.8", JWT_PUBLIC_KEYS = local.jwt_public_keys }
      secret_env = { DATABASE_URL = "judge-database-url" }
    }
    data = {
      cpu      = 0.25
      memory   = "0.5Gi"
      min_reps = 0
      max_reps = 1
      external = false
      mounts   = {}
      env = {
        ENV                       = "production"
        BLOB_CONTAINER_NAME       = azurerm_storage_container.cleaned_data.name
        DATA_BLOB_REFRESH_SECONDS = "30"
      }
      secret_env = { AZURE_STORAGE_CONNECTION_STRING = "storage-connection-string" }
    }
    gateway = {
      cpu        = 0.5
      memory     = "1Gi"
      min_reps   = 0
      max_reps   = 2
      external   = true # the only public app; also serves the built frontend
      mounts     = {}
      env        = local.gateway_env
      secret_env = local.gateway_secret_env
    }
    # The gateway image again, running its notifier worker instead of the API.
    # It loads the gateway's config, so it needs the same settings.
    notifier = {
      cpu        = 0.25
      memory     = "0.5Gi"
      min_reps   = 1 # it polls the judge; no request ever wakes it from zero
      max_reps   = 1 # one cursor; a second replica would deliver everything twice
      external   = false
      ingress    = false # a worker with no port, so no front door and no default probe
      command    = ["python", "-m", "app.notifier"]
      mounts     = {}
      env        = merge(local.gateway_env, { NOTIFIER_POLL_S = "10" })
      secret_env = local.gateway_secret_env
    }
    # Stores every prediction, scores them against data-archive, and retrains the
    # MoE model in-process (minutes of CPU), so it gets prediction's size and more.
    monitoring = {
      cpu      = 1.0
      memory   = "2Gi"
      min_reps = 1 # it consumes the predictions subscription; at 0 nothing reads it
      max_reps = 1 # one retrain at a time is enforced in-process
      external = false
      mounts   = {}
      env = merge(local.servicebus_env, {
        ENV                     = "production"
        SERVICEBUS_TOPIC        = azurerm_servicebus_topic.predictions.name
        SERVICEBUS_SUBSCRIPTION = azurerm_servicebus_subscription.monitoring.name
        MODELS_CONTAINER        = azurerm_storage_container.model_data["models"].name
        JUDGE_URL               = local.url.judge # base URL, read only (GET /labels); a retrain finishes without it
        JWT_PUBLIC_KEYS         = local.jwt_public_keys
      })
      secret_env = merge(local.consumer_secrets, { DATABASE_URL = "monitoring-database-url" })
    }
    rca = {
      cpu      = 0.5
      memory   = "1Gi"
      min_reps = 1 # the judge poll loop runs in-process; scaling to 0 stops new RCAs
      max_reps = 1 # a second replica would poll and investigate the same verdicts twice
      external = false
      mounts   = {}
      env = {
        ENV              = "production"
        JUDGE_URL        = local.url.judge # base URL, as in compose (no /submit)
        DATA_URL         = local.url.data
        RCA_POLL_SECONDS = "60"
        JWT_PUBLIC_KEYS  = local.jwt_public_keys # rating writes verify the user; startup refuses production without it
      }
      secret_env = { DATABASE_URL = "rca-database-url" }
    }
  }
}

resource "azurerm_container_app" "services" {
  for_each                     = local.services
  name                         = "ca-${replace(each.key, "_", "-")}-${var.environment}"
  container_app_environment_id = azapi_resource.container_app_environment.id
  resource_group_name          = azurerm_resource_group.this.name
  revision_mode                = "Single"

  identity {
    type = "UserAssigned"
    identity_ids = [
      azurerm_user_assigned_identity.container_apps.id
    ]
  }

  # Only for private GHCR packages; public ones pull anonymously.
  registry {
    server               = "ghcr.io"
    username             = var.ghcr_username
    password_secret_name = "ghcr-token"
  }

  secret {
    name                = "ghcr-token"
    key_vault_secret_id = data.azurerm_key_vault_secret.ghcr_token.versionless_id
    identity            = azurerm_user_assigned_identity.container_apps.id
  }

  # only the vault secrets this service uses
  dynamic "secret" {
    for_each = toset(values(each.value.secret_env))
    content {
      name                = secret.value
      key_vault_secret_id = azurerm_key_vault_secret.this[secret.value].versionless_id
      identity            = azurerm_user_assigned_identity.container_apps.id
    }
  }

  dynamic "ingress" {
    for_each = each.value.ingress ? [1] : []
    content {
      external_enabled = each.value.external
      target_port      = 8000
      transport        = "auto"
      traffic_weight {
        latest_revision = true
        percentage      = 100
      }
    }
  }

  template {
    min_replicas = each.value.min_reps
    max_replicas = each.value.max_reps

    dynamic "volume" {
      for_each = each.value.mounts
      content {
        name         = volume.key
        storage_type = "AzureFile"
        storage_name = azurerm_container_app_environment_storage.app[volume.key].name
      }
    }

    container {
      name    = replace(each.key, "_", "-")
      image   = "${var.image_repo}/${each.key}:${lookup(var.image_tags, each.key, var.image_tag)}"
      cpu     = each.value.cpu
      memory  = each.value.memory
      command = each.value.command # null keeps the image's own entrypoint

      dynamic "env" {
        for_each = each.value.env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = each.value.secret_env
        content {
          name        = env.key
          secret_name = env.value
        }
      }

      dynamic "volume_mounts" {
        for_each = each.value.mounts
        content {
          name = volume_mounts.key
          path = volume_mounts.value
        }
      }
    }
  }

  # the app's identity needs Get access before the first revision starts
  depends_on = [
    azurerm_key_vault_access_policy.container_apps,
    azurerm_key_vault_access_policy.container_apps_shared,
  ]
}

# Replaces the crond container: Azure starts this every hour, like the local
# crontab, and nothing runs in between.
resource "azurerm_container_app_job" "ingest_cron" {
  name                         = "caj-ingest-cron-${var.environment}"
  location                     = azurerm_resource_group.this.location
  resource_group_name          = azurerm_resource_group.this.name
  container_app_environment_id = azapi_resource.container_app_environment.id
  replica_timeout_in_seconds   = 300
  replica_retry_limit          = 0

  schedule_trigger_config {
    cron_expression = "*/5 * * * *"
  }

  template {
    container {
      name    = "trigger"
      image   = "docker.io/curlimages/curl:8.10.1"
      cpu     = 0.25
      memory  = "0.5Gi"
      command = ["curl", "-fsS", "-X", "POST", "--max-time", "280", "${local.url["ingestion-cleaning"]}/ingest"]
    }
  }

  depends_on = [
    azurerm_container_app.services
  ]
}