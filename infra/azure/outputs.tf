output "gateway_url" {
  value = "https://${azurerm_container_app.services["gateway"].ingress[0].fqdn}"
}

output "key_vault_name" {
  value = azurerm_key_vault.this.name
}

output "storage_account_name" {
  value = azurerm_storage_account.this.name
}