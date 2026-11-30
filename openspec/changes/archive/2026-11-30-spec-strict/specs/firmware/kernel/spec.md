# Spec Delta

## MODIFIED Requirements

### Requirement: Drivers for the board's ports
The kernel SHALL register the drivers of all of the board's network ports at boot, with no manual step:
- on the NanoPi R4S: the Rockchip GMAC driver (dwmac-rk) for its 1 GbE WAN port, and the RTL8111 driver (r8169) for its LAN port behind the RK3399 PCIe host controller (pcie-rockchip-host);
- on the NanoPi R6S: the Rockchip GMAC driver for its 1 GbE port, and the RTL8125 driver (r8169) for its two 2.5 GbE ports behind the RK3588 DesignWare PCIe host controllers (pcie-dw-rockchip).

#### Scenario: Port drivers registered
- **WHEN** the drivers registered with the kernel are listed after boot in the emulator, which has none of these devices, so that the drivers wait for theirs
- **THEN** the platform bus lists the Rockchip GMAC driver and the board's PCIe host controller driver, and the PCI bus lists the r8169 driver
