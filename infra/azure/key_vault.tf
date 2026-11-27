data "azurerm_client_config" "current" {}

# Permanent vault, created once by hand outside Terraform (rg-ubssentinel-shared);
# holds only the GHCR token, which Terraform can't regenerate.
data "azurerm_key_vault" "shared" {
  name                = "kv-ubssentinel-shared"
  resource_group_name = "rg-ubssentinel-shared"
}

data "azurerm_key_vault_secret" "ghcr_token" {
  name         = "ghcr-token"
  key_vault_id = data.azurerm_key_vault.shared.id
}

resource "azurerm_key_vault" "this" {
  name                = "kv-${var.project_name}-${var.environment}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"

  rbac_authorization_enabled = false

  purge_protection_enabled   = false # lets us purge on teardown instead of waiting out retention
  soft_delete_retention_days = 7
}

resource "azurerm_user_assigned_identity" "container_apps" {
  name                = "id-${var.project_name}-${var.environment}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
}

resource "azurerm_key_vault_access_policy" "container_apps" {
  key_vault_id = azurerm_key_vault.this.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_user_assigned_identity.container_apps.principal_id

  secret_permissions = ["Get", "List"]
}

resource "azurerm_key_vault_access_policy" "operator" {
  key_vault_id = azurerm_key_vault.this.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = data.azurerm_client_config.current.object_id

  secret_permissions = ["Get", "List", "Set", "Delete", "Purge", "Recover"]
}

resource "azurerm_key_vault_access_policy" "container_apps_shared" {
  key_vault_id       = data.azurerm_key_vault.shared.id
  tenant_id          = data.azurerm_client_config.current.tenant_id
  object_id          = azurerm_user_assigned_identity.container_apps.principal_id
  secret_permissions = ["Get"]
}

locals {
  pg_base = "postgresql+psycopg://${var.db_admin_username}:${random_password.postgres.result}@${azurerm_postgresql_flexible_server.this.fqdn}:5432"

  kv_secrets = {
    postgres-password           = random_password.postgres.result
    storage-connection-string   = azurerm_storage_account.this.primary_connection_string
    servicebus-publish-conn-str = azurerm_servicebus_namespace_authorization_rule.publisher.primary_connection_string
    servicebus-listen-conn-str  = azurerm_servicebus_namespace_authorization_rule.listener.primary_connection_string
    judge-database-url          = "${local.pg_base}/${azurerm_postgresql_flexible_server_database.judged_results.name}?sslmode=require"
    gateway-database-url        = "${local.pg_base}/${azurerm_postgresql_flexible_server_database.gateway.name}?sslmode=require"
    jwt-private-key             = tls_private_key.jwt.private_key_pem_pkcs8
    gateway-admin-password      = random_password.gateway_admin.result
    rca-database-url            = "${local.pg_base}/${azurerm_postgresql_flexible_server_database.rca.name}?sslmode=require"
    monitoring-database-url     = "${local.pg_base}/${azurerm_postgresql_flexible_server_database.monitoring.name}?sslmode=require"
  }

  # plain list of names: for_each can't iterate over a map that contains sensitive values
  kv_secret_names = toset([
    "postgres-password",
    "storage-connection-string",
    "servicebus-publish-conn-str",
    "servicebus-listen-conn-str",
    "judge-database-url",
    "gateway-database-url",
    "jwt-private-key",
    "gateway-admin-password",
    "rca-database-url",
    "monitoring-database-url",
  ])
}

resource "azurerm_key_vault_secret" "this" {
  for_each     = local.kv_secret_names
  name         = each.key
  value        = local.kv_secrets[each.key]
  key_vault_id = azurerm_key_vault.this.id

  # create: the operator needs Set before writing secrets
  # destroy: keeps the policy until the secrets are deleted
  depends_on = [azurerm_key_vault_access_policy.operator]
}

# ES256 signing key for access tokens. Only the gateway gets the private half
# (from the vault); the public half is not secret and goes out as plain env.
resource "tls_private_key" "jwt" {
  algorithm   = "ECDSA"
  ecdsa_curve = "P256"
}

locals {
  # Derived from the key, so replacing the key also changes the kid.
  jwt_key_id      = substr(sha256(tls_private_key.jwt.public_key_pem), 0, 12)
  jwt_public_keys = jsonencode({ (local.jwt_key_id) = tls_private_key.jwt.public_key_pem })
}

resource "random_password" "gateway_admin" {
  length  = 24
  special = false
}