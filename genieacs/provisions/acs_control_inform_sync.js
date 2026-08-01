// Refresh the operational values used by ACS Client Control whenever an AVM
// device opens a CWMP session. Freshness windows keep the Inform lightweight:
// missing paths are discovered, while known values are only read when stale.
const now = Date.now();
const fiveMinutes = now - 5 * 60 * 1000;
const fifteenMinutes = now - 15 * 60 * 1000;
const hourly = now - 60 * 60 * 1000;
const daily = now - 24 * 60 * 60 * 1000;

function refresh(path, valueFreshness, pathFreshness = daily) {
  declare(path, {path: pathFreshness, value: valueFreshness});
}

// Device and CWMP state
refresh("InternetGatewayDevice.DeviceInfo.UpTime", fiveMinutes, daily);
refresh("InternetGatewayDevice.DeviceInfo.SoftwareVersion", hourly, daily);
refresh("InternetGatewayDevice.DeviceInfo.HardwareVersion", daily, daily);
refresh("InternetGatewayDevice.DeviceInfo.ModelName", daily, daily);
refresh("InternetGatewayDevice.ManagementServer.PeriodicInformEnable", hourly, daily);
refresh("InternetGatewayDevice.ManagementServer.PeriodicInformInterval", hourly, daily);
refresh("InternetGatewayDevice.ManagementServer.ConnectionRequestURL", hourly, daily);
refresh("InternetGatewayDevice.ManagementServer.X_AVM-DE_ConnectionRequestEnable", hourly, daily);
refresh("InternetGatewayDevice.ManagementServer.X_AVM-DE_USPControllerAddAllowed", hourly, daily);
refresh("InternetGatewayDevice.ManagementServer.X_AVM-DE_USPControllerNumberOfEntries", hourly, daily);
for (const parameter of ["Enable", "UseTLS", "EndpointID", "Host", "Username", "Path", "Port", "MTP", "ProvisioningCode", "UseTR069ClientCert", "ClientCertificate", "MQTTControllerTopic", "MQTTResponseTopic", "MQTTClientID"]) {
  refresh("InternetGatewayDevice.ManagementServer.X_AVM-DE_USPController.*." + parameter, hourly, daily);
}
for (const right of ["WiFi", "Controller", "Mesh", "Internet", "System", "VoIP"]) {
  refresh("InternetGatewayDevice.ManagementServer.X_AVM-DE_USPController.*.AccessRights." + right, hourly, daily);
}

// WAN state, addressing, DNS and traffic counters
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.WANAccessType", daily, daily);
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.PhysicalLinkStatus", fiveMinutes, daily);
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.Layer1DownstreamMaxBitRate", fifteenMinutes, daily);
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.Layer1UpstreamMaxBitRate", fifteenMinutes, daily);
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.TotalBytesReceived", fiveMinutes, daily);
refresh("InternetGatewayDevice.WANDevice.*.WANCommonInterfaceConfig.TotalBytesSent", fiveMinutes, daily);

for (const connection of ["WANIPConnection", "WANPPPConnection"]) {
  const root = `InternetGatewayDevice.WANDevice.*.WANConnectionDevice.*.${connection}.*`;
  refresh(root + ".ConnectionStatus", fiveMinutes, daily);
  refresh(root + ".LastConnectionError", fiveMinutes, daily);
  refresh(root + ".ExternalIPAddress", fiveMinutes, daily);
  refresh(root + ".Uptime", fiveMinutes, daily);
  refresh(root + ".DNSServers", fifteenMinutes, daily);
  refresh(root + ".AddressingType", hourly, daily);
  refresh(root + ".NATEnabled", hourly, daily);
}

// Active home-network clients and their names
const host = "InternetGatewayDevice.LANDevice.*.Hosts.Host.*";
refresh(host + ".Active", fifteenMinutes, hourly);
refresh(host + ".HostName", fifteenMinutes, hourly);
refresh(host + ".IPAddress", fifteenMinutes, hourly);
refresh(host + ".MACAddress", fifteenMinutes, hourly);
refresh(host + ".InterfaceType", fifteenMinutes, hourly);
refresh(host + ".AddressSource", hourly, hourly);
refresh(host + ".LeaseTimeRemaining", fifteenMinutes, hourly);

// WLAN instances and associated stations. Password fields are deliberately
// excluded because CPEs generally return them empty for security reasons.
const wlan = "InternetGatewayDevice.LANDevice.*.WLANConfiguration.*";
refresh(wlan + ".Enable", fifteenMinutes, hourly);
refresh(wlan + ".Status", fifteenMinutes, hourly);
refresh(wlan + ".SSID", hourly, hourly);
refresh(wlan + ".Channel", fifteenMinutes, hourly);
refresh(wlan + ".AutoChannelEnable", hourly, hourly);
refresh(wlan + ".TotalAssociations", fifteenMinutes, hourly);
refresh(wlan + ".AssociatedDevice.*.AssociatedDeviceMacAddress", fifteenMinutes, hourly);
refresh(wlan + ".AssociatedDevice.*.AssociatedDeviceIPAddress", fifteenMinutes, hourly);
refresh(wlan + ".AssociatedDevice.*.AssociatedDeviceAuthenticationState", fifteenMinutes, hourly);

// Native mobile telephony (separate from SIP VoiceService). Password fields
// are intentionally not read because FRITZ!OS returns them empty.
const mobile = "InternetGatewayDevice.WANDevice.*.X_ARCOR_NET_LTEModem";
for (const parameter of ["EnableVoIPPDN", "VoiceAPNName", "PPPUsernameVoIP", "NetworkStatus", "Provider", "CurrentAccessTechnology"]) {
  refresh(mobile + "." + parameter, fifteenMinutes, daily);
}
const mobileConnection = "InternetGatewayDevice.WANDevice.*.WANConnectionDevice.*";
for (const parameter of ["EnableVoIPPDN", "APN_VoIP", "PPPUsernameVoIP", "NetworkStatus", "Provider", "CurrentAccessTechnology"]) {
  refresh(mobileConnection + ".X_AVM-DE_WANLTELinkConfig." + parameter, fifteenMinutes, daily);
}
for (const parameter of ["MobileTelephonyMSN", "MobileTelephonyDisplayname"]) {
  refresh(mobileConnection + ".X_AVM-DE_WANUMTSLinkConfig." + parameter, hourly, daily);
}
for (const parameter of ["SIMStatus", "MSISDN"]) {
  refresh(mobileConnection + ".X_T-ONLINE-DE_LTE.SIMCard." + parameter, hourly, daily);
}

// Re-evaluate derived values after their source parameters were refreshed.
declare("VirtualParameters.CustomerNumber", {value: hourly});
for (const parameter of [
  "CableLockStatus",
  "CableSignalStatus",
  "CableUpstreamStatus",
  "DslCapacityStatus",
  "DslLinkStatus",
  "DslSignalStatus",
  "DslStabilityStatus",
  "FiberLinkStatus",
  "FiberRxStatus",
  "FiberStabilityStatus",
  "FiberTxStatus",
  "MobileLinkStatus",
  "MobileRsrpStatus",
  "MobileRsrqStatus",
]) {
  declare("VirtualParameters." + parameter, {value: fifteenMinutes});
}
