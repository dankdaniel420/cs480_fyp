resource "azurerm_servicebus_namespace" "this" {
  name                = "sb-${var.project_name}-${var.environment}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  sku                 = "Standard" # Basic has no topics
}

# Fan-out: ingestion publishes each batch once, every model service gets its
# own copy and its own dead-letter queue. Mirrors
# infra/local/servicebus-emulator/config.json, except the TTL: the emulator
# caps it at 1 hour, so it uses PT1H.
resource "azurerm_servicebus_topic" "anomaly_events" {
  name         = "anomaly-events"
  namespace_id = azurerm_servicebus_namespace.this.id
}

resource "azurerm_servicebus_subscription" "task" {
  for_each = toset(["prediction", "detection", "forecasting"])
  name     = each.key
  topic_id = azurerm_servicebus_topic.anomaly_events.id

  max_delivery_count                   = 5
  dead_lettering_on_message_expiration = true
  default_message_ttl                  = "P1D"
  lock_duration                        = "PT1M" # consumers renew it while they work
}

# prediction publishes every scored bucket here; monitoring stores and scores them.
# Claim checks like anomaly-events: the CSV is in the predictions container.
resource "azurerm_servicebus_topic" "predictions" {
  name         = "predictions"
  namespace_id = azurerm_servicebus_namespace.this.id
}

resource "azurerm_servicebus_subscription" "monitoring" {
  name     = "monitoring"
  topic_id = azurerm_servicebus_topic.predictions.id

  max_delivery_count                   = 5
  dead_lettering_on_message_expiration = true
  default_message_ttl                  = "P1D"
  lock_duration                        = "PT1M"
}

# ingestion_cleaning publishes to anomaly-events, prediction to predictions
resource "azurerm_servicebus_namespace_authorization_rule" "publisher" {
  name         = "publisher"
  namespace_id = azurerm_servicebus_namespace.this.id
  listen       = false
  send         = true
  manage       = false
}

# detection, prediction, forecasting and monitoring each read their own subscription
resource "azurerm_servicebus_namespace_authorization_rule" "listener" {
  name         = "listener"
  namespace_id = azurerm_servicebus_namespace.this.id
  listen       = true
  send         = false
  manage       = false
}