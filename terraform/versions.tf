terraform {
  required_version = ">= 1.13.0"

  required_providers {
    proxmox = {
      source  = "bpg/proxmox"
      version = "0.127.0"
    }
  }

  # The state holds secrets, so it must never be written unencrypted
  encryption {
    key_provider "pbkdf2" "passphrase" {
      passphrase = var.state_passphrase
    }
    method "aes_gcm" "default" {
      keys = key_provider.pbkdf2.passphrase
    }
    state {
      method   = method.aes_gcm.default
      enforced = true
    }
    plan {
      method   = method.aes_gcm.default
      enforced = true
    }
  }
}

# The API token comes from PROXMOX_VE_API_TOKEN (secrets.sops.yaml)
provider "proxmox" {
  endpoint = "https://10.42.15.11:8006/"
  # Proxmox has a self-signed certificate
  insecure = true
}
