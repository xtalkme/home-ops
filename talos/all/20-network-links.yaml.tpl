---
apiVersion: v1alpha1
kind: LinkAliasConfig
name: ethSel0
selector:
  match: 'mac(link.permanent_addr) == "{{ .Node.Data.macAddr }}" || (mac(link.hardware_addr) == "{{ .Node.Data.macAddr }}" && (link.slave_kind != "bond" || link.alias == "ethSel0"))'
---
apiVersion: v1alpha1
kind: BondConfig
name: bond0
links:
  - ethSel0
bondMode: active-backup
mtu: {{ .Node.Data.mtu }}
addresses:
  - address: "{{ .Node.IP }}/24"
routes:
  - gateway: "10.42.15.1"
{{- if eq .Node.Role "control-plane" }}
---
apiVersion: v1alpha1
kind: Layer2VIPConfig
link: bond0
name: "10.42.15.200"
{{- end }}
---
# IoT VLAN, tagged on bond0. No host address: the node does not join VLAN 20;
# Multus attaches pods (Home Assistant) to it with macvlan.
apiVersion: v1alpha1
kind: VLANConfig
name: bond0.20
vlanID: 20
parent: bond0
