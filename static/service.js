/* Read-only, support-oriented interpretation of the AVM TR-069 data model. */
(function(){
  const valueOf=node=>node&&typeof node==='object'&&'_value'in node?node._value:node;
  const leaves=(node,path='',out=[])=>{if(!node||typeof node!=='object')return out;if('_value'in node){out.push({path,value:node._value});return out}Object.entries(node).forEach(([key,value])=>{if(!key.startsWith('_'))leaves(value,path?`${path}.${key}`:key,out)});return out};
  const present=value=>value!==undefined&&value!==null&&value!==''&&value!=='—';
  const text=value=>String(value??'').replace(/[&<>'"]/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
  const bool=value=>/^(true|1|enabled|up|connected)$/i.test(String(value));
  const label=name=>name.replace(/ATUC/g,'Gegenstelle ').replace(/([a-z])([A-Z])/g,'$1 $2').replace(/^X_AVM-DE_/,'').trim();
  const fmt=value=>typeof value==='boolean'?(value?'Ja':'Nein'):Number.isFinite(Number(value))&&String(value).trim()!==''?Number(value).toLocaleString('de-DE'):String(value);
  const metric=(name,value,tone='')=>present(value)?`<div class="service-metric ${tone}"><small>${text(name)}</small><strong>${text(fmt(value))}</strong></div>`:'';
  const status=(name,value)=>{const bad=/error|failed|down|disconnected|disabled|false/i.test(String(value)),good=/up|connected|enabled|true|synchron/i.test(String(value));return metric(name,value,bad?'bad':good?'good':'')};
  const card=(title,subtitle,content)=>content?`<section class="card service-card"><div class="card-head"><div><h2>${text(title)}</h2>${subtitle?`<p class="muted">${text(subtitle)}</p>`:''}</div></div><div class="service-metrics">${content}</div></section>`:'';
  const detail=(title,subtitle,content,open=false)=>content?`<details class="card service-detail" ${open?'open':''}><summary><span><strong>${text(title)}</strong><small>${text(subtitle)}</small></span><i>Details</i></summary><div class="service-metrics">${content}</div></details>`:'';
  const findConnections=d=>{const result=[];const walk=(node,path='')=>{if(!node||typeof node!=='object')return;if(node.ConnectionStatus&&present(valueOf(node.ConnectionStatus)))result.push({path,node});Object.entries(node).forEach(([key,value])=>{if(!key.startsWith('_')&&value&&typeof value==='object')walk(value,path?`${path}.${key}`:key)})};walk(d?.InternetGatewayDevice?.WANDevice,'InternetGatewayDevice.WANDevice');return result};
  const first=(d,paths)=>{for(const path of paths){const value=path.split('.').reduce((node,key)=>node&&node[key],d);const raw=valueOf(value);if(present(raw))return raw}return null};
  const suffixValues=(d,root,pattern)=>leaves(root.split('.').reduce((node,key)=>node&&node[key],d),root).filter(item=>pattern.test(item.path));

  function wanCards(d){
    const connections=findConnections(d),items=connections.map((entry,index)=>{const n=entry.node,name=connections.length>1?`WAN ${index+1}`:'Verbindung';return status(name,valueOf(n.ConnectionStatus))+metric('Letzter Fehler',valueOf(n.LastConnectionError),/noerror|none/i.test(String(valueOf(n.LastConnectionError)))?'good':'bad')+metric('Session-Uptime',typeof uptimeClock==='function'?uptimeClock(valueOf(n.Uptime)):valueOf(n.Uptime))+metric('NAT',bool(valueOf(n.NATEnabled))?'Aktiv':'Inaktiv')+metric('IPv4',valueOf(n.ExternalIPAddress))}).join('');
    return card('WAN-Sitzung','IP-Verbindung unabhängig von der Leitungsqualität',items);
  }
  function ipv6Card(d){
    const root='InternetGatewayDevice.X_AVM-DE_IPv6.1',mode=[['DS-Lite',['DsLite.Mode','DSLite.Mode','DsLite.Enable']],['MAP',['MAP.Enable']],['6rd',['SixRD.Enable','X_AVM-DE_6rd.Enable']],['6in4',['SixInFour.Enable','X_AVM-DE_6in4.Enable']]].map(([name,paths])=>[name,first(d,paths.map(p=>`${root}.${p}`))]).filter(([,v])=>present(v));
    const content=metric('IPv6',first(d,[`${root}.Enable`]))+metric('IPv6-Uptime',first(d,[`${root}.Uptime`]))+metric('AFTR',first(d,[`${root}.DsLite.AFTR`,`${root}.DSLite.AFTR`,`${root}.AFTR`]))+mode.map(([name,v])=>metric(name,bool(v)?'Aktiv':v)).join('');
    return card('IPv6 & Erreichbarkeit','Zugangsverfahren für Fernzugriff und Portfreigaben',content);
  }
  function managementCard(d){
    const root='InternetGatewayDevice.ManagementServer',interval=first(d,[`${root}.PeriodicInformInterval`]),age=typeof informAge==='function'?informAge(d):null;
    let expectation='Nicht bestimmbar',tone='';if(Number.isFinite(age)&&interval){const ratio=age/1000/Number(interval);expectation=ratio<=2?'Im Zeitplan':ratio<=4?'Verspätet':'Überfällig';tone=ratio<=2?'good':ratio<=4?'warn':'bad'}
    const informed=first(d,['_lastInform','Events.Inform']),content=metric('Letzter Inform',informed&&typeof fmtDate==='function'?fmtDate(informed):informed)+metric('Inform-Überwachung',expectation,tone)+metric('Intervall',interval?`${interval} s`:null)+status('Connection Request',first(d,[`${root}.X_AVM-DE_ConnectionRequestEnable`]))+status('Sichere Anfrage',first(d,[`${root}.X_AVM-DE_ConnectionRequestSecurityEnable`]))+status('Serverzertifikat prüfen',first(d,[`${root}.X_AVM-DE_VerifyServer`]))+metric('Firmware-Precheck',first(d,[`${root}.X_AVM-DE_FirmwareUpdatePrecheck`]));
    return card('ACS-Kommunikation','Inform, Rückkanal und Sicherheitszustand',content);
  }
  function timeCard(d){const root='InternetGatewayDevice.Time',content=status('Zeitsynchronisation',first(d,[`${root}.Status`,`${root}.X_AVM-DE_Status`]))+metric('Zeitquelle',first(d,[`${root}.X_AVM-DE_TimeSource`,`${root}.NTPServer1`]))+metric('Lokale Gerätezeit',first(d,[`${root}.CurrentLocalTime`]))+metric('Zeitzone',first(d,[`${root}.LocalTimeZoneName`,`${root}.LocalTimeZone`]));return detail('Zeit & NTP','Relevant für Logs, Zertifikate und Telefonie',content)}
  function dslDetails(d){
    const root='InternetGatewayDevice.WANDevice.1.WANDSLInterfaceConfig',periods=[['Letzte 15 Minuten','QuarterHour'],['Aktuelle Verbindung','Showtime'],['Heute','CurrentDay']];
    return periods.map(([title,period])=>{const base=`${root}.Stats.${period}`,names=['CRCErrors','ATUCCRCErrors','FECErrors','ATUCFECErrors','HECErrors','ATUCHECErrors','ErroredSecs','ATUCErroredSecs','SeverelyErroredSecs','ATUCSeverelyErroredSecs','LinkRetrain','InitErrors','InitTimeouts','LossOfFraming'];const content=names.map(name=>{const v=first(d,[`${base}.${name}`]);const warning=present(v)&&Number(v)>0&&/CRC|Severely|Retrain|Init|Loss/.test(name);return metric(label(name),v,warning?'warn':'')}).join('');return detail(`DSL · ${title}`,'Fehler, Korrekturen und Neusynchronisationen',content,period==='QuarterHour')}).join('');
  }
  function fiberDetails(d){
    const root='InternetGatewayDevice.WANDevice.1.X_AVM-DE_Optical.Interface.1.Stats',periods=[['Letzte Stunde','Hour'],['Heute','Day'],['Diese Woche','Week'],['Gesamt','Total']];
    return periods.map(([title,period])=>{const base=`${root}.${period}`,names=['BestTrainState','MinutesShowtime','Resyncs','PacketErrorsReceived','PacketErrorsSent','PacketsReceived','PacketsSent','BytesReceived','BytesSent','MaxDownstreamRate','MaxUpstreamRate'];const content=names.map(name=>{const v=first(d,[`${base}.${name}`]);return metric(label(name),v,present(v)&&Number(v)>0&&/Resync|Error/.test(name)?'warn':'')}).join('');return detail(`Fiber · ${title}`,'Verfügbarkeit, Resyncs und Paketfehler',content,period==='Hour')}).join('');
  }
  function wifiDetails(d){
    const radios=[];const lans=d?.InternetGatewayDevice?.LANDevice||{};Object.entries(lans).forEach(([lanId,lan])=>{if(lanId.startsWith('_'))return;Object.entries(lan?.WLANConfiguration||{}).forEach(([id,wlan])=>{if(id.startsWith('_')||!wlan||typeof wlan!=='object')return;const name=valueOf(wlan.SSID)||`WLAN ${id}`,stats=wlan.Stats||{},errors=Number(valueOf(stats.ErrorsSent)||0)+Number(valueOf(stats.ErrorsReceived)||0),discards=Number(valueOf(stats.DiscardPacketsSent)||0)+Number(valueOf(stats.DiscardPacketsReceived)||0);const content=status('Aktiv',valueOf(wlan.Enable))+metric('Clients',valueOf(wlan.TotalAssociations))+metric('Fehler',errors,errors?'warn':'good')+metric('Verworfen',discards,discards?'warn':'good')+metric('Pakete gesendet',valueOf(stats.PacketsSent))+metric('Pakete empfangen',valueOf(stats.PacketsReceived))+metric('Bytes gesendet',valueOf(stats.BytesSent))+metric('Bytes empfangen',valueOf(stats.BytesReceived));if(content)radios.push(detail(`WLAN · ${name}`,'Kumulative Radiozähler seit dem letzten Neustart',content))})});return radios.join('');
  }
  function voiceDetails(d){
    const rows=suffixValues(d,'InternetGatewayDevice.Services.VoiceService',/(PacketLoss|PacketsLost|Jitter|RoundTrip|CallsDropped|CallsFailed|ServerDownTime|BufferUnder|BufferOver)/i);if(!rows.length)return'';
    const content=rows.slice(0,36).map(item=>{const name=item.path.split('.').slice(-2).join(' · ');const warning=Number(item.value)>0&&/(Lost|Dropped|Failed|Down|Under|Over)/i.test(name);return metric(label(name),item.value,warning?'warn':'')}).join('');return detail('Telefoniequalität','Paketverlust, Jitter, Laufzeit und Gesprächsfehler',content);
  }
  function firmwareDetails(d){const content=metric('FRITZ!OS',first(d,['InternetGatewayDevice.DeviceInfo.SoftwareVersion']))+status('Update verfügbar',first(d,['InternetGatewayDevice.UserInterface.UpgradeAvailable']))+metric('Auto-Update',first(d,['InternetGatewayDevice.UserInterface.X_AVM-DE_AutoUpdateMode','InternetGatewayDevice.UserInterface.AutoUpdateMode']))+metric('Wartungsfenster',first(d,['InternetGatewayDevice.UserInterface.X_AVM-DE_MaintenanceWindow']));return detail('Firmware & Wartung','Versions- und Aktualisierungszustand',content)}

  const append=(panel,html,className)=>{if(!panel||!html||panel.querySelector(`.${className}`))return;panel.insertAdjacentHTML('beforeend',`<div class="${className}">${html}</div>`)};
  const mediaDetails=d=>{const access=deviceInfo(d).access;return access==='DSL'?dslDetails(d):access.includes('Fiber')?fiberDetails(d):''};
  const mergeMobileQuality=panel=>{const cards=[...(panel?.querySelectorAll('.health-card')||[])],mobile=cards.find(card=>card.querySelector('h3')?.textContent.trim()==='Mobilfunk'),metrics=cards.find(card=>card.querySelector('h3')?.textContent.trim()==='Funkmesswerte');if(!mobile||!metrics)return;mobile.classList.add('mobile-quality-card');mobile.querySelector('h3').textContent='Mobilfunk & Funkmesswerte';mobile.querySelectorAll('dt').forEach(term=>{if(['Empfangspegel','Signalqualität'].includes(term.textContent.trim()))term.closest('.health-row')?.remove()});const target=mobile.querySelector('dl'),source=metrics.querySelector('dl');while(source?.firstChild)target.appendChild(source.firstChild);metrics.remove()};
  const layoutQualityAndWan=panel=>{const quality=panel?.querySelector('.quality-grid'),wan=panel?.querySelector('.wan-address-card');if(!quality||!wan)return;const layout=document.createElement('div');layout.className='quality-primary-grid';quality.before(layout);while(quality.firstChild)layout.appendChild(quality.firstChild);layout.appendChild(wan);quality.remove()};

  document.addEventListener('DOMContentLoaded',()=>{
    const originalPage=window.renderDevicePage,originalSection=window.renderDevicePageSection,originalWifi=window.renderWifi,originalVoice=window.renderVoice,originalNetwork=window.renderNetworkControls;
    window.renderDevicePage=async function(){await originalPage.apply(this,arguments);document.querySelector('[data-device-section="tags"]')?.remove();document.querySelector('[data-device-section="diagnostics"]')?.remove();document.querySelector('[data-device-section="events"]')?.remove();renderCompactTags()};
    window.renderWifi=function(panel){originalWifi.apply(this,arguments);append(panel,wifiDetails(state.device),'distributed-wifi-diagnostics');renderEmbeddedDiagnostics(panel,['wifi'])};
    window.renderVoice=function(panel){originalVoice.apply(this,arguments);append(panel,voiceDetails(state.device),'distributed-voice-diagnostics');renderEmbeddedDiagnostics(panel,['voice'])};
    window.renderNetworkControls=function(panel){originalNetwork.apply(this,arguments);renderEmbeddedDiagnostics(panel,['lan'])};
    window.renderDevicePageSection=function(section){
      const result=originalSection.apply(this,arguments),panel=document.querySelector('#device-page-panel'),d=state.device;
      if(section==='overview'){mergeMobileQuality(panel);renderDeviceEvents(panel,true)}
      else if(section==='quality'){mergeMobileQuality(panel);layoutQualityAndWan(panel);append(panel,`<div class="section-title service-subtitle"><div><h2>Verbindung & Stabilität</h2><p>WAN-Sitzung, IPv6-Verfahren und historische Leitungswerte</p></div></div><div class="service-summary">${wanCards(d)}${ipv6Card(d)}</div><div class="service-details">${mediaDetails(d)}</div>`,'distributed-quality-diagnostics');renderEmbeddedDiagnostics(panel,['ping','quick'])}
      else if(section==='device')append(panel,`<div class="service-details">${timeCard(d)}${firmwareDetails(d)}</div>`,'distributed-device-diagnostics');
      else if(section==='management')append(panel,managementCard(d),'distributed-management-diagnostics');
      else if(section==='tags'&&state.role==='viewer')renderTags(panel);
      return result;
    };
  });
})();
