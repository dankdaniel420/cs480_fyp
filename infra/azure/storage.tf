resource "azurerm_storage_account" "this" {
  name                     = "st${var.project_name}${var.environment}"
  resource_group_name      = azurerm_resource_group.this.name
  location                 = azurerm_resource_group.this.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"

  blob_properties {
    versioning_enabled = true # needed for training-snapshots history
  }
}


# Cleaned data (replaces Azurite locally)
resource "azurerm_storage_container" "cleaned_data" {
  name                  = "data-archive"
  storage_account_id    = azurerm_storage_account.this.id
  container_access_type = "private"
}

# predictions: each batch prediction scored, for monitoring (the claim check's target).
# models: the bundles monitoring retrains, and moe/current.json, the one prediction serves.
resource "azurerm_storage_container" "model_data" {
  for_each              = toset(["predictions", "models"])
  name                  = each.key
  storage_account_id    = azurerm_storage_account.this.id
  container_access_type = "private"
}

# Azure Files stand-ins for compose's bind mounts and volumes:
# - incoming-data: incoming's DATA_DIR and the replay export
#     az storage file upload --account-name stubssentineldev --share-name incoming-data \
#       --source data/raw/telemetry.csv --path telemetry.csv
# - prediction-state: prediction's STATE_PATH, so its buffer survives a restart
resource "azurerm_storage_share" "app" {
  for_each           = toset(["incoming-data", "prediction-state"])
  name               = each.key
  storage_account_id = azurerm_storage_account.this.id
  quota              = 5
}