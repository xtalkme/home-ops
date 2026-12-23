# TF_VAR_state_passphrase in secrets.sops.yaml
variable "state_passphrase" {
  description = "Passphrase that encrypts the state and plan files"
  type        = string
  sensitive   = true
}

# Only for the installation ISO: talos/topf.yaml decides what is installed
variable "talos_version" {
  description = "Talos version of the ISO"
  type        = string
  default     = "v1.14.8"
}

variable "talos_schematic" {
  description = "Image Factory schematic with nvidia-open-gpu-kernel-modules-production, nvidia-container-toolkit-production and qemu-guest-agent"
  type        = string
  default     = "a31d81eceab05afdc2c59b0002701173e117a5fb81bdc1f64062d27655145848"
}
