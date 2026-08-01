var renderFullConfigurationBase = renderFullConfiguration;
renderFullConfiguration = async function () {
  await renderFullConfigurationBase();
  const content = $('#content');
  if (!content || state.role !== 'admin' || $('#usp-template-form')) return;
  try {
    const template = await api('/api/usp/template');
    const rights = template.rights || {};
    content.insertAdjacentHTML('beforeend', `
      <div class="card config-card">
        <div class="card-head"><div><h2>USP-Standardcontroller</h2><p class="muted">Vorlage für die Einrichtung eines TR-369-Controllers auf einer FRITZ!Box</p></div>${statusBadge(template.configured ? 'Konfiguriert' : 'Nicht konfiguriert')}</div>
        <form id="usp-template-form" class="user-form">
          <div class="file-form">
            <label>Endpoint-ID<input name="endpoint" required maxlength="64" value="${esc(template.endpoint)}" placeholder="usp:organisation:controller"></label>
            <label>Host oder IP-Adresse<input name="host" required maxlength="255" value="${esc(template.host)}" placeholder="usp.example.net"></label>
            <label>Port<input name="port" type="number" min="1" max="65535" required value="${esc(template.port)}"></label>
            <label>Transport<select name="transport"><option value="mqtt" ${template.transport === 'mqtt' ? 'selected' : ''}>MQTT</option><option value="websocket" ${template.transport === 'websocket' ? 'selected' : ''}>WebSocket</option></select></label>
          </div>
          <div class="file-form">
            <label>Benutzername<input name="username" maxlength="256" value="${esc(template.username)}"></label>
            <label>Kennwort<input name="password" type="password" autocomplete="new-password" maxlength="256" placeholder="${template.passwordConfigured ? '•••••••• – leer lassen zum Beibehalten' : 'Kennwort eingeben'}"></label>
            <label>Provisioning-Code<input name="provisioningCode" maxlength="64" value="${esc(template.provisioningCode)}"></label>
            <label>Client-Zertifikat<select name="clientCertificate">${['None','DeviceCert','TR069Cert','Other'].map(value => `<option ${template.clientCertificate === value ? 'selected' : ''}>${value}</option>`).join('')}</select></label>
          </div>
          <div class="file-form">
            <label>Controller-Topic<input name="controllerTopic" maxlength="1024" value="${esc(template.controllerTopic)}"></label>
            <label>Response-Topic<input name="responseTopic" maxlength="1024" value="${esc(template.responseTopic)}" placeholder="usp/agent/[[EID]]"></label>
            <label>MQTT Client-ID-Vorlage<input name="clientIdTemplate" maxlength="1024" value="${esc(template.clientIdTemplate)}" placeholder="fritzbox-[[SERIAL]]"></label>
            <label>WebSocket-Pfad<input name="path" maxlength="1024" value="${esc(template.path)}" placeholder="/usp"></label>
          </div>
          <label class="check"><input name="enabled" type="checkbox" ${template.enabled ? 'checked' : ''}> Controller beim Einrichten aktivieren</label>
          <fieldset class="voice-assignment"><legend>Zugriffsrechte der Vorlage</legend>${USP_RIGHTS.map(right => `<label><input type="checkbox" name="right-${right}" ${rights[right] ? 'checked' : ''}><span><strong>${esc(right)}</strong><small>${right === 'System' ? 'Firmware, Neustart und Systemaktionen' : right === 'Controller' ? 'Weitere Controller verwalten' : `Zugriff auf ${right}`}</small></span></label>`).join('')}</fieldset>
          <div class="notice">Das Kennwort wird verschlüsselt serverseitig gespeichert und beim Einrichten nicht an den Browser zurückgegeben. <span class="mono">[[SERIAL]]</span> und <span class="mono">[[DEVICE_ID]]</span> können in der Client-ID-Vorlage verwendet werden.</div>
          <div class="dialog-actions"><button class="primary" type="submit">USP-Vorlage speichern</button></div>
        </form>
      </div>`);
    $('#usp-template-form').onsubmit = saveUspTemplate;
  } catch (error) {
    toast(error.message, true);
  }
};

async function saveUspTemplate(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const rights = Object.fromEntries(USP_RIGHTS.map(right => [right, form.elements[`right-${right}`].checked]));
  const payload = {
    endpoint: form.elements.endpoint.value,
    host: form.elements.host.value,
    port: Number(form.elements.port.value),
    transport: form.elements.transport.value,
    username: form.elements.username.value,
    password: form.elements.password.value,
    provisioningCode: form.elements.provisioningCode.value,
    clientCertificate: form.elements.clientCertificate.value,
    controllerTopic: form.elements.controllerTopic.value,
    responseTopic: form.elements.responseTopic.value,
    clientIdTemplate: form.elements.clientIdTemplate.value,
    path: form.elements.path.value,
    enabled: form.elements.enabled.checked,
    rights,
  };
  try {
    await api('/api/usp/template', {method: 'PUT', body: JSON.stringify(payload)});
    form.elements.password.value = '';
    toast('USP-Standardcontroller gespeichert');
    renderFullConfiguration();
  } catch (error) {
    toast(error.message, true);
  }
}

var renderUspManagementBase = renderUspManagement;
renderUspManagement = function (panel) {
  renderUspManagementBase(panel);
  if (state.role !== 'admin' || uspRegistrationPermission(state.device) !== true || $('#usp-template-apply')) return;
  const actions = panel.querySelector('.section-actions');
  if (!actions) return;
  actions.insertAdjacentHTML('afterbegin', '<button class="primary" id="usp-template-apply">Standardcontroller einrichten</button>');
  $('#usp-template-apply').onclick = applyUspTemplate;
};

async function applyUspTemplate() {
  if (!confirm('Den unter Konfiguration gespeicherten USP-Standardcontroller jetzt auf dieser FRITZ!Box einrichten?')) return;
  const button = $('#usp-template-apply');
  button.disabled = true;
  button.textContent = 'Wird eingerichtet …';
  try {
    await api('/api/device/usp/template', {method: 'POST', body: JSON.stringify({deviceId: state.device._id})});
    toast('USP-Standardcontroller wird auf der FRITZ!Box eingerichtet');
    setTimeout(refreshUspControllers, 2500);
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
    button.textContent = 'Standardcontroller einrichten';
  }
}
