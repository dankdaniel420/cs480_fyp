# Understanding the Azure infrastructure

Notes on the parts of `infra/azure/` that are easiest to misread. Each section
names the file and lines it explains, so you can read them side by side.

---

## 1. Ingress: how an app gets an address

File: `infra/azure/services.tf`, the `ingress { }` block inside
`azurerm_container_app.services`.

```hcl
ingress {
  external_enabled = each.value.external
  target_port      = 8000
  transport        = "auto"
  traffic_weight {
    latest_revision = true
    percentage      = 100
  }
}
```

The `ingress` block turns on Azure's built-in HTTP front door for the app.
Azure gives the app an address and forwards requests to your container.
**Without it, the container still runs but nothing can call it over HTTP.**

### The fields

| field | what it does |
|---|---|
| `external_enabled` | `true`: a public HTTPS address on the internet. `false`: reachable only from other apps in the same Container Apps environment. |
| `target_port = 8000` | The port your container listens on. Every service runs `uvicorn ... --port 8000`. |
| `transport = "auto"` | Azure detects HTTP/1.1 or HTTP/2. Other values exist for gRPC or raw TCP; we don't need them. |
| `traffic_weight` | Which revision (version) of the app gets requests. `latest_revision = true` at `100` percent means each deploy takes over completely. With `revision_mode = "Single"` this is the only sensible setting. |

### Who is external?

Only the **gateway** (`external = true` in `local.services`). It's where people
log in, and it serves the frontend. Everything else is internal. This matches the
architecture: the browser only talks to the gateway, and the gateway, after
checking auth, calls the judge and data services. Nobody on the internet can
call the judge's `/submit` or download files from incoming directly.

Locally, docker-compose publishes every port on `localhost` for convenience;
in Azure only the gateway is exposed.

### Addresses and ports

| | address | port you call |
|---|---|---|
| internal app | `http://ca-<service>-<env>`, e.g. `http://ca-judge-dev` | 80, the default for `http://` |
| external app | `https://ca-gateway-dev.<random>.eastasia.azurecontainerapps.io` | 443, the default for `https://` |

Azure forwards both to `target_port` 8000 inside the container. That's why, in
Azure, `JUDGE_URL` is `http://ca-judge-dev/submit` with **no port**, whereas
locally compose needs `http://judge:8000/submit`. For the external app, Azure
handles the HTTPS certificate, and your container still receives plain HTTP.

The internal names are built once in `local.url` (`services.tf`), so
`local.url.judge` is `http://ca-judge-dev`.

### A request, step by step: detection sends a flag to the judge

```
detection:  POST http://ca-judge-dev/submit
   │  the environment's internal DNS resolves "ca-judge-dev"
   ▼
the judge app's front door (port 80)
   │  picks a running replica of the latest revision
   │  (if min_reps = 0 and none is running, starts one first: a "cold start")
   ▼
judge container, port 8000  →  FastAPI's /submit route
```

### Why services nobody visits in a browser still need it

1. **Services call each other over HTTP:**
   - ingestion → incoming
   - the cron job → ingestion
   - detection, prediction and forecasting → the judge
   - the gateway → the judge and data
2. **Scaling from zero goes through ingress.** Azure's HTTP scaling watches
   requests arriving at the front door. A `min_reps = 0` app like ingestion
   wakes up because the cron job's request arrives there. With no ingress,
   nothing would ever wake it.

Detection, prediction and forecasting receive their work from Service Bus, not
HTTP, so they don't strictly need ingress. It's harmless and lets their `/health`
endpoints be reached from inside the environment.

---

## 2. Secrets vs env: how a Key Vault value reaches your Python code

File: `infra/azure/services.tf`, the second `dynamic "secret"` block and the
second `dynamic "env"` block.

### The short version

- **`secret`** puts a value on the **app** in a private slot. Your code can't see it.
- **`env`** creates the environment variable **inside the container**, which your
  code reads with `os.environ[...]`.
- An `env` block can take its value **from a secret slot**, by naming it.

```
Key Vault ──(secret block: Azure fetches it)──▶ app's secret slot
          ──(env block: copy into container)──▶ env var ──▶ os.environ in Python
```

Nothing reaches your code until an `env` block uses the secret.

### Where both come from: one map per service

Each service in `local.services` has a `secret_env` map:
**environment variable name → Key Vault secret name**. Detection's is:

```hcl
secret_env = {
  SERVICEBUS_CONN_STR             = "servicebus-listen-conn-str"
  AZURE_STORAGE_CONNECTION_STRING = "storage-connection-string"
}
```

### Step 1: `secret` pulls in only this service's secrets

```hcl
dynamic "secret" {
  for_each = toset(values(each.value.secret_env))
  content {
    name                = secret.value
    key_vault_secret_id = azurerm_key_vault_secret.this[secret.value].versionless_id
    identity            = azurerm_user_assigned_identity.container_apps.id
  }
}
```

Read `toset(values(each.value.secret_env))` from the inside out:

| step | result for detection |
|---|---|
| `each.value.secret_env` | the map above |
| `values(...)`: keep the right-hand side | `["servicebus-listen-conn-str", "storage-connection-string"]` |
| `toset(...)`: turn the list into a set | the same two names, as a set |

Why `toset`:
- **`for_each` needs a set or a map.** A plain list isn't accepted.
- **A set removes duplicates.** If two env vars in one service pointed at the
  same secret, the list would contain that name twice. The app would then get
  two secret slots with the same name, and Azure rejects that.

The result is one secret slot per vault secret the service uses. Each slot:
- **`name`:** what the slot is called on the app. We use the vault secret's name.
- **`key_vault_secret_id`:** where Azure fetches the value from.
  `versionless_id` means "always the latest version", so a rotated secret is
  picked up on the next container start.
- **`identity`:** who Azure fetches it as. This is the app's managed identity,
  which has `Get` permission on the vault through
  `azurerm_key_vault_access_policy.container_apps` in `key_vault.tf`.

**Why not loop over all secrets?** Every app would get all 9, including the
gateway's admin password and both database URLs, even in incoming, which talks
to no database. Pulling only what each service uses means a bug or leak in one
service can't expose another's credentials.

| service | secrets it pulls |
|---|---|
| incoming | none (its `secret_env` is `{}`) |
| data | `storage-connection-string` |
| detection / prediction / forecasting | `servicebus-listen-conn-str`, `storage-connection-string` |
| ingestion_cleaning | `servicebus-publish-conn-str`, `storage-connection-string` |
| judge | `judge-database-url` |
| gateway, notifier | `gateway-database-url`, `jwt-private-key`, `gateway-admin-password` |

### Step 2: `env` puts each one into the container, under the name the code expects

```hcl
dynamic "env" {
  for_each = each.value.secret_env
  content {
    name        = env.key      # SERVICEBUS_CONN_STR
    secret_name = env.value    # servicebus-listen-conn-str
  }
}
```

`secret_name` means "take the value of the secret slot with this name on this
app". The link is **only the name**: Azure matches the string in `secret_name`
against the `name` of a secret slot. Both sides come from the same map entry,
so they always match:

```
secret_env = { SERVICEBUS_CONN_STR = "servicebus-listen-conn-str" }
                   │                      │
                   │                      ├──▶ secret { name        = ... }   (via values())
                   │                      └──▶ env    { secret_name = ... }
                   └─────────────────────────▶ env    { name        = ... }
```

If an `env` ever named a secret the app doesn't have, `terraform apply` would
fail with an error that the secret reference doesn't exist.

(The other `dynamic "env"` block, over `each.value.env`, is for plain values
like `JUDGE_URL`. Those use `value = ...` instead of `secret_name`, because
they aren't secret. Both blocks' env vars end up in the same container.)

### What happens when a container starts

1. Azure reads the app's secret slots. For each Key Vault one, it signs in as
   the managed identity and fetches the current value.
2. For each env var with a `secret_name`, it copies that slot's value in.
3. It starts your container. `os.environ["SERVICEBUS_CONN_STR"]` already holds
   the connection string.

### Why two steps instead of putting secrets straight into env?

- **Visibility:** plain `env` values are shown in the Azure Portal and by
  `az containerapp show` to anyone who can view the app. Secret slot values are
  hidden.
- **Key Vault:** only a `secret` can point at Key Vault. `env` can't reference
  the vault directly.
- **Renaming:** the vault name (`servicebus-listen-conn-str`) and the name your
  code reads (`SERVICEBUS_CONN_STR`) can differ. That's how ingestion and the
  consumers all read `SERVICEBUS_CONN_STR` in the same shared code while
  getting different credentials: ingestion's points at
  `servicebus-publish-conn-str` (send only), the consumers' at
  `servicebus-listen-conn-str` (receive only).

Compose has no such split: you write secrets straight into `environment:`. That's
fine on your laptop, but in the cloud people and tools can see the app config.

---

## 3. Why the topic is called `anomaly_events`

File: `infra/azure/mq.tf`.

```hcl
resource "azurerm_servicebus_topic" "anomaly_events" {
  name         = "anomaly-events"
  namespace_id = azurerm_servicebus_namespace.this.id
}
```

### Two different names

| | where it's used | spelled |
|---|---|---|
| **Terraform label** `anomaly_events` | only inside Terraform, to refer to the resource: `azurerm_servicebus_topic.anomaly_events.name` | underscores, because Terraform labels are conventionally snake_case |
| **Azure name** `"anomaly-events"` | the real topic in Azure; the code connects to it via `SERVICEBUS_TOPIC`, and the emulator's `config.json` uses the same name | hyphens, like every other Azure name in this project (`rg-...`, `kv-...`, `ca-...`) |

Changing the label only affects Terraform, which would see it as a different
resource and recreate it. Changing the Azure name changes what the services
connect to, so `SERVICEBUS_TOPIC` and the emulator's config would have to change
with it.

### Why "anomaly events"

It keeps the name of the RabbitMQ exchange it replaces:
`EXCHANGE_NAME = "anomaly.events"` in `infra/local/rabbitmq/setup.py`. Keeping
it means anyone who knows the RabbitMQ setup recognises it.

What travels on it is one event per cleaned batch: "a new batch is archived at
`data-archive/<blob_name>`". It's the event stream of the anomaly-detection
pipeline. A name like `cleaned-batches` would describe the content more
literally. If you rename it, change the Azure name in `mq.tf`, the topic in the
emulator's `config.json`, and the `SERVICEBUS_TOPIC` default in the messaging
package together.

---

## 4. What the subscriptions are for

File: `infra/azure/mq.tf`.

```hcl
resource "azurerm_servicebus_subscription" "task" {
  for_each = toset(["prediction", "detection", "forecasting"])
  name     = each.key
  topic_id = azurerm_servicebus_topic.anomaly_events.id

  max_delivery_count                   = 5
  dead_lettering_on_message_expiration = true
  default_message_ttl                  = "P1D"
  lock_duration                        = "PT1M"
}
```

### Topic vs queue: why a topic

- **A queue delivers each message to one receiver.** If detection, prediction and
  forecasting all read one queue, they would compete: each batch would go to
  only one of them.
- **A topic keeps a copy of each message for each subscription.** Ingestion
  publishes a batch **once**, and every subscription gets its own copy.

That's the fan-out the pipeline needs. All three models must see every batch.

```
                            ┌──▶ subscription "detection"   ──▶ detection service
ingestion ──▶ topic ────────┼──▶ subscription "prediction"  ──▶ prediction service
         (publish once)     └──▶ subscription "forecasting" ──▶ forecasting service
```

### A subscription is each service's private queue on the topic

Each subscription tracks its own progress independently:
- **Its own backlog:** if forecasting is slow or down, its batches wait in its
  subscription while detection keeps up with its own.
- **Its own retries:** a batch detection fails on is retried for detection only.
- **Its own dead-letter queue:** built in, one per subscription, so a bad batch
  for one model is parked there without affecting the others.

Each service reads only its own, set by `SERVICEBUS_SUBSCRIPTION` in
`local.services` (`"detection"`, …).

### Mapping from the RabbitMQ setup

| RabbitMQ (`infra/local/rabbitmq/setup.py`) | Service Bus |
|---|---|
| fanout exchange `anomaly.events` | topic `anomaly-events` |
| queue `detection.q` bound to the exchange | subscription `detection` on the topic |
| dead-letter exchange `anomaly.dlx` + queue `detection.dlq` | the subscription's built-in dead-letter queue |
| `setup_topology()` declares it all at startup | `mq.tf` declares it; the local emulator reads the same layout from its `config.json` |

### The settings

| setting | meaning |
|---|---|
| `lock_duration = "PT1M"` | While a service works on a message, Service Bus hides it from the subscription for 1 minute (ISO-8601 duration). If the service doesn't finish or renew the lock in time, the message is delivered again. The consumers renew the lock while they work, because forecasting a big batch can take longer than a minute. |
| `max_delivery_count = 5` | After 5 failed delivery attempts (crashes, expired locks, abandons), the message goes to the dead-letter queue instead of being retried forever. |
| `default_message_ttl = "P1D"` | A message not processed within 1 day expires. |
| `dead_lettering_on_message_expiration = true` | An expired message goes to the dead-letter queue instead of disappearing, so you can see what was missed. |

The dead-letter queue can be inspected in the Azure Portal: Service Bus
namespace → Topics → `anomaly-events` → Subscriptions → e.g. `detection` →
Service Bus Explorer → Dead-letter.

### Who may do what

Two access rules on the namespace, also in `mq.tf`, produce the two connection
strings stored in Key Vault:
- **`publisher`** (send only) becomes `servicebus-publish-conn-str`, used only by ingestion.
- **`listener`** (receive only) becomes `servicebus-listen-conn-str`, used by the three models.

So a model service can't publish fake batches, and ingestion can't read them.
