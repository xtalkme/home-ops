# Talos worker with the RTX 3080 Ti, for vLLM. The Home Assistant OS VM on this
# host is not managed here.
locals {
  node = "pve"
}

resource "proxmox_hardware_mapping_pci" "rtx_3080_ti" {
  name    = "rtx-3080-ti"
  comment = "k8s-gpu-0"
  map = [{
    node         = local.node
    path         = "0000:01:00"
    id           = "10de:2208"
    subsystem_id = "1462:389b"
    # Can change with the hardware or BIOS. Look it up on Proxmox:
    # readlink /sys/bus/pci/devices/0000:01:00.0/iommu_group
    iommu_group = 14
  }]
}

resource "proxmox_download_file" "talos" {
  node_name    = local.node
  datastore_id = "local"
  content_type = "iso"
  file_name    = "talos-${var.talos_version}-nvidia.iso"
  url          = "https://factory.talos.dev/image/${var.talos_schematic}/${var.talos_version}/metal-amd64.iso"
}

resource "proxmox_virtual_environment_vm" "k8s_gpu_0" {
  node_name   = local.node
  vm_id       = 101
  name        = "k8s-gpu-0"
  description = "Talos worker with the RTX 3080 Ti. Managed by OpenTofu (home-ops/terraform)."
  tags        = ["talos", "terraform"]

  bios    = "ovmf"
  machine = "q35"
  on_boot = true

  # The disk is empty on the first boot, so it falls through to the ISO
  boot_order = ["scsi0", "ide2"]

  agent {
    enabled = true
    timeout = "1m"
  }

  cpu {
    type  = "host"
    cores = 6
  }

  # Pinned in full by the GPU passthrough, so no ballooning. With Home Assistant OS
  # (8) this fills the 32 GiB host, so the desktop (8) must stay off
  memory {
    dedicated = 20480
    floating  = 0
  }

  operating_system {
    type = "l26"
  }

  # Secure Boot off: the ISO is not signed with the pre-enrolled keys
  efi_disk {
    datastore_id      = "local-lvm"
    type              = "4m"
    pre_enrolled_keys = false
  }

  scsi_hardware = "virtio-scsi-single"

  disk {
    interface    = "scsi0"
    datastore_id = "local-lvm"
    size         = 250
    discard      = "on"
    iothread     = true
    ssd          = true
  }

  cdrom {
    interface = "ide2"
    file_id   = proxmox_download_file.talos.id
  }

  # Untagged, and a trunk for the IoT VLAN. talos/topf.yaml selects this MAC
  network_device {
    bridge      = "vmbr0"
    mac_address = "BC:24:11:15:00:76"
  }

  hostpci {
    device  = "hostpci0"
    mapping = proxmox_hardware_mapping_pci.rtx_3080_ti.name
    pcie    = true
  }
}
