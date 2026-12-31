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

  # Pinned in full by the GPU passthrough
  memory {
    dedicated = 6144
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
  }

  # RTX 2060
  hostpci {
    device = "hostpci0"
    id     = "0000:02:00"
    pcie   = true
    rombar = true
    xvga   = true
  }

  vga {
    type = "none"
  }

  usb {
    host = "1-10.2"
  }
  usb {
    host = "1-10.4"
  }
  usb {
    host = "046d:c541"
  }
  usb {
    host = "1038:22a1"
    usb3 = true
  }
  usb {
    host = "046d:c08d"
  }

  lifecycle {
    prevent_destroy = true
  }
}
