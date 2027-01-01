# The desktop VM that home-ops is managed from, so OpenTofu must never restart or
# delete it: prevent_destroy, no reboot after updates, and an API token that can
# only read this VM. OpenTofu records the settings and reports drift. To change
# one, run qm set as root on Proxmox and update this file. A new memory size
# applies after a full shutdown and start.
import {
  to = proxmox_virtual_environment_vm.linux_desktop
  id = "pve/301"
}

resource "proxmox_virtual_environment_vm" "linux_desktop" {
  node_name = local.node
  vm_id     = 301
  name      = "linux-desktop"

  bios                = "ovmf"
  machine             = "q35"
  on_boot             = false # Off: k8s-gpu-0 uses its memory
  started             = false
  boot_order          = ["scsi0"]
  scsi_hardware       = "virtio-scsi-single"
  reboot_after_update = false

  agent {
    enabled = true
  }

  cpu {
    type    = "host"
    cores   = 4
    sockets = 2
  }

  memory {
    dedicated = 8192
    floating  = 0
  }

  operating_system {
    type = "l26"
  }

  startup {
    order    = 2
    up_delay = 30
  }

  efi_disk {
    datastore_id      = "local-lvm"
    type              = "4m"
    pre_enrolled_keys = false
  }

  disk {
    interface    = "scsi0"
    datastore_id = "local-lvm"
    size         = 64
    discard      = "on"
    iothread     = true
    ssd          = true
  }

  network_device {
    bridge      = "vmbr0"
    mac_address = "BC:24:11:1B:A6:40"
    vlan_id     = 10
  }

  vga {
    type = "virtio"
  }

  usb {
    host = "046d:c08d"
  }
  usb {
    host = "0951:1643"
  }

  lifecycle {
    prevent_destroy = true
  }
}
