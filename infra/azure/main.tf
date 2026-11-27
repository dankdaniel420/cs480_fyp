terraform {
  required_version = "~> 1.16.0"

  # State lives in the shared RG (created by hand, see docs) so every operator
  # sees the same resources; the blob lease locks it during apply.
  backend "azurerm" {
    resource_group_name  = "rg-ubssentinel-shared"
    storage_account_name = "stubssentineltfstate"
    container_name       = "tfstate"
    key                  = "dev.terraform.tfstate"
    use_azuread_auth     = true # Entra ID RBAC instead of account keys
  }

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9.1"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.4.1"
    }
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.13.0"
    }
  }
}

provider "azurerm" {
  features {
    key_vault {
      # destroy fully deletes the vault instead of soft-deleting it,
      # so the name kv-ubssentinel-dev is free for the next apply
      purge_soft_delete_on_destroy          = true
      purge_soft_deleted_secrets_on_destroy = true
      # if a soft-deleted vault with this name exists anyway, reuse it instead of failing
      recover_soft_deleted_key_vaults = true
    }
  }
  subscription_id = var.subscription_id
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${var.project_name}-${var.environment}"
  location = var.location
}