#!/usr/bin/env bash
# Cooling and sensors of the Proxmox host (MSI MEG Z690 UNIFY, i7-12700K, NZXT
# Kraken X53). OpenTofu manages the VMs, not the host itself, so this script
# holds these settings. Safe to run again, for example after a reinstall:
#
#   ssh root@10.42.15.11 'bash -s' < proxmox/cooling.sh
#
# Not in here, because it is in the hardware:
# - The radiator fans are on CPU_FAN1, so the mainboard follows the CPU
#   temperature. The Kraken's speed wire is on PUMP_FAN1. The other way round,
#   the fans always run at 100%.
# - The BIOS fan settings are the defaults (BIOS 1.E0).
set -euo pipefail

# Pump at 70%. By default it runs at 25%, and the CPU reached 92 C within 10
# seconds of full load. At 70% it stays at 65 C (measured 2026-12-27)
cat > /etc/systemd/system/kraken-pump.service <<'EOF'
[Unit]
Description=Set the NZXT Kraken pump to 70%
# At the default 25% the CPU reached 92 C under full load, at 70% 63 C
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=/usr/bin/liquidctl --match kraken set pump speed 70
RemainAfterExit=yes
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Fan speeds of the mainboard. The driver can only read them on this board
cat > /etc/modules-load.d/nct6683.conf <<'EOF'
# Fan speeds of the MSI mainboard, read only (for node exporter)
nct6683
EOF
modprobe nct6683

# Metrics for Prometheus (o11y/kube-prometheus-stack/app/proxmox.yaml)
DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
  liquidctl prometheus-node-exporter
sed -i 's|^ARGS=.*|ARGS="--web.listen-address=10.42.15.11:9100"|' \
  /etc/default/prometheus-node-exporter

systemctl daemon-reload
systemctl enable kraken-pump.service prometheus-node-exporter.service
systemctl restart kraken-pump.service prometheus-node-exporter.service
sleep 5
liquidctl --match kraken status
