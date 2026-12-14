variable "PUSH_BASE" {
  default = "false"
}

variable "PUSH_MINECRAFT" {
  default = "false"
}

variable "PUSH_FOUNDRY" {
  default = "false"
}

variable "PUSH_BACKUP" {
  default = "false"
}

variable "PUSH_AMBIENT_WEATHER" {
  default = "false"
}

variable "PUSH_SPEEDTEST" {
  default = "false"
}

variable "PUSH_HOST_STATUS" {
  default = "false"
}

variable "PUSH_HERMES" {
  default = "false"
}

variable "PUSH_ETSY" {
  default = "false"
}

variable "PUSH_MODELING_WORKBENCH" {
  default = "false"
}

group "default" {
  targets = ["base", "minecraft", "foundry", "backup", "ambient-weather-mqtt", "speedtest-mqtt", "host-status", "hermes", "etsy-oauth-broker", "modeling-workbench"]
}

target "base-meta" {}

target "minecraft-meta" {}

target "foundry-meta" {}

target "backup-meta" {}

target "ambient-weather-mqtt-meta" {}

target "speedtest-mqtt-meta" {}

target "host-status-meta" {}

target "hermes-meta" {}

target "etsy-oauth-broker-meta" {}

target "modeling-workbench-meta" {}

target "base" {
  inherits = ["base-meta"]
  context = "base"
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_BASE == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "minecraft" {
  inherits = ["minecraft-meta"]
  context = "minecraft"
  contexts = {
    baseimage = "target:base"
  }
  args = {
    BASE_IMAGE = "baseimage"
  }
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_MINECRAFT == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "foundry" {
  inherits = ["foundry-meta"]
  context = "foundry"
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_FOUNDRY == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "backup" {
  inherits = ["backup-meta"]
  context = "backup"
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_BACKUP == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "ambient-weather-mqtt" {
  inherits = ["ambient-weather-mqtt-meta"]
  context = "ambient-weather-mqtt"
  contexts = {
    baseimage = "target:base"
  }
  args = {
    BASE_IMAGE = "baseimage"
  }
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_AMBIENT_WEATHER == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "speedtest-mqtt" {
  inherits = ["speedtest-mqtt-meta"]
  context = "speedtest-mqtt"
  contexts = {
    baseimage = "target:base"
  }
  args = {
    BASE_IMAGE = "baseimage"
  }
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_SPEEDTEST == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "host-status" {
  inherits = ["host-status-meta"]
  context = "host-status"
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_HOST_STATUS == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "hermes" {
  inherits = ["hermes-meta"]
  context = "hermes"
  platforms = ["linux/amd64"]
  output = PUSH_HERMES == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "etsy-oauth-broker" {
  inherits = ["etsy-oauth-broker-meta"]
  context = "etsy-oauth-broker"
  platforms = ["linux/amd64", "linux/arm64"]
  output = PUSH_ETSY == "true" ? ["type=registry"] : ["type=cacheonly"]
}

target "modeling-workbench" {
  inherits = ["modeling-workbench-meta"]
  context = "modeling-workbench"
  platforms = ["linux/amd64"]
  output = PUSH_MODELING_WORKBENCH == "true" ? ["type=registry"] : ["type=cacheonly"]
}
