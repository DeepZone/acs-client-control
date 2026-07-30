function wifiClientRows(w,online){
  const root=w.value?.AssociatedDevice||{},known=lanHosts(state.device),normalize=value=>String(value||'').trim().toLowerCase().replace(/[^0-9a-f]/g,'');
  return Object.entries(root).filter(([id,item])=>!id.startsWith('_')&&item&&typeof item==='object'&&(get(item,'AssociatedDeviceAuthenticationState',false)===true)===online).map(([id,item])=>{
    const ip=get(item,'AssociatedDeviceIPAddress','—'),mac=get(item,'AssociatedDeviceMacAddress','—'),canonical=normalize(mac),host=known.find(entry=>(canonical&&normalize(entry.mac)===canonical)||(ip!=='—'&&entry.ip===ip));
    return{id,ip,mac,name:host?.name&&host.name!=='Unbekannt'?host.name:'Name nicht über TR-069 verfügbar'};
  });
}
function wifiClientTable(rows,online){return rows.length?`<table><thead><tr><th>Gerätename</th><th>IP-Adresse</th><th>MAC-Adresse</th><th>Status</th></tr></thead><tbody>${rows.map(client=>`<tr><td><strong>${esc(client.name)}</strong></td><td class="mono">${esc(client.ip)}</td><td class="mono">${esc(client.mac)}</td><td>${statusBadge(online?'Online':'Offline')}</td></tr>`).join('')}</tbody></table>`:`<div class="empty">Keine ${online?'aktuell verbundenen':'offline gespeicherten'} Geräte in dieser WLAN-Instanz.</div>`}
function enhanceWifiClientLists(instances){
  for(const w of instances){const section=$(`.wifi-card[data-wifi-card="${CSS.escape(String(w.id))}"] .wifi-clients`);if(!section)continue;const online=wifiClientRows(w,true),offline=wifiClientRows(w,false);section.innerHTML=`<div class="card-head"><h3>WLAN-Clients</h3><div class="wifi-client-tabs"><button class="active" data-client-state="online">Online <span>${online.length}</span></button><button data-client-state="offline">Offline <span>${offline.length}</span></button></div></div><div class="wifi-client-table">${wifiClientTable(online,true)}</div>`;section.querySelectorAll('[data-client-state]').forEach(button=>button.onclick=()=>{const showOnline=button.dataset.clientState==='online';section.querySelectorAll('[data-client-state]').forEach(item=>item.classList.toggle('active',item===button));section.querySelector('.wifi-client-table').innerHTML=wifiClientTable(showOnline?online:offline,showOnline)})}
}

const renderWifiWithoutClientStates=renderWifi;
renderWifi=function(panel){renderWifiWithoutClientStates(panel);enhanceWifiClientLists(wifiInstances(state.device))};
