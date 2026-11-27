variable "subscription_id" {
  type        = string
  description = "Azure subscription ID to deploy into"
}

variable "project_name" {
  type        = string
  default     = "ubssentinel"
  description = "Short name used as a prefix for all resources"
}

variable "environment" {
  type        = string
  default     = "dev"
  description = "dev / staging / prod"
}

variable "location" {
  type    = string
  default = "East Asia"
}

variable "db_admin_username" {
  type    = string
  default = "pgadmin"
}

variable "image_repo" {
  type        = string
  default     = "ghcr.io/takerens/ml-monorepo"
  description = "Where CI (images.yml) publishes each service as <repo>/<service>"
}

variable "image_tag" {
  type        = string
  description = "Tag for every service: pass the commit SHA (-var image_tag=<sha>). A fixed tag like latest leaves the revision unchanged, so apply won't roll out a new image"
}

variable "image_tags" {
  type        = map(string)
  default     = {}
  description = "Per-service overrides, e.g. { detection = \"<sha>\" }"
}

variable "ghcr_username" {
  type    = string
  default = "takerens"
}
variable "demo_mode" {
  type        = bool
  default     = true
  description = "Turns on the demo incident injector (SCRUM-226) in incoming and the gateway. On because this Azure deployment is the demo environment; injected data is synthetic, so set false for any real one"
}
