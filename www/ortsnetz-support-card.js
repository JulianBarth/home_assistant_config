/* Local-only dashboard: no external assets, tracking, location or credentials. */
const euro = value => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR',maximumFractionDigits:2}).format(Number(value)) : 'nicht verfügbar';
const num = (value, digits=1) => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? Number(value).toLocaleString('de-DE',{maximumFractionDigits:digits}) : '–';
const esc = value => String(value??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
class OrtsnetzSupportCard extends HTMLElement {
  constructor(){super();this.attachShadow({mode:'open'});this._busy=false;}
  setConfig(config){this.config=config;}
  getCardSize(){return 6;}
  set hass(hass){this._hass=hass;this.render();}
  get view(){return this._hass?.states[this.config?.entity||'sensor.ortsnetz_support_session'];}
  async service(service,data={},response=false){
    if(response){const result=await this._hass.callWS({type:'call_service',domain:'ortsnetz_support',service,service_data:data,return_response:true});return result.response;}
    return this._hass.callService('ortsnetz_support',service,data);
  }
  render(){
    if(!this._hass)return;
    if(this.shadowRoot.querySelector('dialog[open]'))return; // Do not erase an open decision while telemetry updates.
    const a=this.view?.attributes||{}, active=this.view?.state==='active', stopping=this.view?.state==='stopping';
    const rec=a.recommendation||'unavailable', label={charge:'Laden empfohlen',discharge:'Entladen empfohlen',none:'Netzspannung unauffällig',unavailable:'Warte auf Messdaten'}[rec]||'Warte auf Messdaten';
    const tone=rec==='none'?'calm':rec==='unavailable'?'muted':'amber';
    const meter=i=>this._hass.states['sensor.ortsnetz_meter_'+i]?.state;
    const totals=a.totals||{}, offer=a.offer, shadow=a.shadow||{};
    const covered=Number(totals.covered_seconds)||0, gaps=Number(totals.gap_seconds)||0;
    const ratio=covered+gaps>0?covered/(covered+gaps)*100:null;
    const ready=!!offer&&!active&&!stopping;
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;color:var(--primary-text-color,#143b35);font-family:var(--paper-font-body1_-_font-family,system-ui,sans-serif)}
      *{box-sizing:border-box} ha-card{display:block;overflow:hidden;border-radius:24px;background:var(--ha-card-background,#fff);border:1px solid var(--divider-color,#dce6e2);box-shadow:none}
      .top{padding:26px 26px 22px;background:linear-gradient(120deg,rgba(34,119,103,.13),rgba(196,221,202,.15))}.eyebrow{font-size:11px;font-weight:750;letter-spacing:1.8px;text-transform:uppercase;opacity:.65}
      h2{font-size:26px;font-weight:650;letter-spacing:-.6px;margin:9px 0 13px}.status{display:inline-flex;gap:8px;align-items:center;border-radius:30px;padding:7px 11px;font-size:12px;background:rgba(24,110,84,.1)}
      .status::before{content:'';width:7px;height:7px;background:#287c61;border-radius:50%}.amber{background:rgba(217,158,43,.16)}.amber::before{background:#bf7b14}.muted{background:rgba(126,140,139,.14)}.muted::before{background:#8b9995}
      .body{padding:24px 26px}.phases{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:22px}.phase{padding:13px 12px;border:1px solid var(--divider-color,#e2e9e5);border-radius:14px}.phase small,.metric small{display:block;opacity:.65;font-size:11px;margin-bottom:5px}.phase b{font-size:19px;font-weight:600}.phase span{font-size:11px;font-weight:400}
      .lead{font-size:17px;font-weight:600;margin:0 0 8px}.sub{font-size:13px;line-height:1.65;opacity:.75;margin:0 0 15px}.quote{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:17px;background:var(--secondary-background-color,#f3f6f2);border-radius:16px;margin:18px 0}.quote strong{font-size:25px;letter-spacing:-.6px}.quote small{display:block;font-size:11px;opacity:.65;margin-top:4px}
      button{font:inherit;cursor:pointer;border:0;border-radius:12px;padding:13px 18px;background:#216854;color:#fff;font-weight:600;min-height:46px}.wide{width:100%}.secondary{background:transparent;color:inherit;border:1px solid var(--divider-color,#d1ddd5)}button:disabled{opacity:.45;cursor:default}.row{display:flex;gap:10px;margin-top:15px}.row>*{flex:1}.line{border-top:1px solid var(--divider-color,#e0e8e2);margin:24px 0 20px}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:18px}.metric b{font-size:19px;font-weight:600}.foot{font-size:11px;opacity:.6;line-height:1.65;margin-top:17px}.error{color:#a2382c;white-space:pre-wrap;font-size:13px}
      dialog{color:inherit;background:var(--ha-card-background,#fff);border:1px solid #d3e2d9;border-radius:24px;padding:27px;width:min(460px,calc(100vw - 30px));max-height:90vh;overflow:auto;box-shadow:0 20px 90px #0005}dialog::backdrop{background:#122c2b66;backdrop-filter:blur(5px)}dialog h3{font-size:24px;margin:8px 0 20px;letter-spacing:-.5px}.item{display:flex;justify-content:space-between;gap:20px;padding:10px 0;border-bottom:1px solid var(--divider-color,#e3e9e4);font-size:13px}.item b{text-align:right}label{display:block;font-size:12px;margin:16px 0 6px}input,select{width:100%;font:inherit;padding:11px;border:1px solid var(--divider-color,#cddad1);border-radius:10px;color:inherit;background:var(--ha-card-background,#fff)}.warning{font-size:12px;line-height:1.6;padding:13px;background:rgba(215,162,68,.12);border-radius:12px;margin-top:16px}.history{font-size:12px;line-height:1.7}.history div{padding:9px 0;border-bottom:1px solid var(--divider-color,#e3e9e4)}
      @media(max-width:400px){.top,.body{padding:20px}.phase{padding:11px 8px}.phase b{font-size:17px}h2{font-size:23px}.quote strong{font-size:22px}}
    </style><ha-card><div class="top"><div class="eyebrow">Gemeinsam · Ortsnetz</div><h2>Dein Speicher. Dein Beitrag.</h2><span class="status ${tone}">${esc(active?'Netzstützung läuft':stopping?'Wird sicher beendet':label)}</span></div>
    <div class="body"><div class="phases">${[1,2,3].map(i=>`<div class="phase"><small>Phase L${i}</small><b>${num(meter('voltage_l'+i))} <span>V</span></b></div>`).join('')}</div>
    <p class="lead">${active?'Danke für deinen Beitrag.':rec==='none'?'Heute zählt auch Beobachten.':'Du entscheidest, ob du unterstützt.'}</p>
    <p class="sub">${active?'Zeitlich begrenzt, mit Reserve und automatischem Abbruch bei fehlenden Messdaten.':rec==='none'?'Deine Messungen helfen, die Netzspannung sichtbar zu machen. Zurzeit liegt keine Lade- oder Entladeempfehlung vor.':'Eine Empfehlung ist noch keine Freigabe. Prüfe zuerst Dauer, Leistung und geschätzte Kosten.'}</p>
    ${offer?`<div class="quote"><div><small>Geschätzte Mehrkosten · ${num(offer.minutes,0)} min</small><strong>${euro(offer.estimated_extra_eur)}</strong><small>Modellrechnung inklusive Speicherwert</small></div><div><b>${num(offer.power_w/1000,2)} kW</b><small>Budgetansatz ${euro(offer.budget_eur)}</small></div></div>`:''}
    ${active||stopping?`<button class="wide" id="stop" ${stopping?'disabled':''}>${stopping?'Wird beendet …':'Netzstützung jetzt beenden'}</button>`:`<button class="wide" id="review" ${ready?'':'disabled'}>Beitrag & Kosten prüfen</button>`}
    ${a.offer_reason?`<p class="foot">Aktuell kein Beitrag: ${esc(a.offer_reason)}</p>`:''}
    ${!a.control_enabled?'<p class="foot">Beobachtungsmodus · Steuerung erst nach gesonderter Freischaltung.</p>':''}
    <p id="error" class="error"></p><div class="line"></div><div class="metrics"><div class="metric"><small>Netzkosten am Hausanschluss¹</small><b>${euro(totals.grid_bill_eur)}</b></div><div class="metric"><small>Messabdeckung</small><b>${num(ratio,1)} %</b></div><div class="metric"><small>Bezug · gemessen</small><b>${num(totals.import_kwh,2)} kWh</b></div><div class="metric"><small>Einspeisung · gemessen</small><b>${num(totals.export_kwh,2)} kWh</b></div></div>
    <p class="foot">¹ Aus Leistung und Tarif integriert; gesamte Stromrechnung des Hauses im erfassten Zeitraum, keine gemessenen Mehrkosten der Netzstützung. Fehlende Messintervalle bleiben Lücken.</p>
    <details><summary class="sub">Modellbeobachtung & letzte Beiträge</summary><p class="foot">Hochgerechnete Momentaufnahmen: Laden ${euro(shadow.charge?.estimated_extra_eur)}, Entladen ${euro(shadow.discharge?.estimated_extra_eur)}. Einzelne Möglichkeiten, kein fortlaufender alternativer Speicherverlauf und keine garantierte Ersparnis.</p><div class="history">${(a.history||[]).slice(-5).reverse().map(h=>`<div>${esc(h.reason)}<br>Geschätzte Mehrkosten: ${euro(h.accounted_estimated_extra_eur)}<br>Netzsaldo im Zeitraum: ${euro(h.totals?.grid_bill_eur)} · ${num(h.totals?.covered_seconds/60,1)} min erfasst</div>`).join('')||'Noch keine freigegebenen Beiträge.'}</div></details>
    </div></ha-card>`;
    this.shadowRoot.querySelector('#review')?.addEventListener('click',()=>this.openDialog());
    this.shadowRoot.querySelector('#stop')?.addEventListener('click',async()=>{try{await this.service('stop');}catch(e){this.error(e);}});
  }
  error(e){const node=this.shadowRoot.querySelector('#error');if(node)node.textContent=e.message||String(e);}
  async openDialog(){
    if(this._busy)return;
    this._busy=true;
    try{
      const q=await this.service('quote',{power_w:1000,minutes:15},true);
      const d=document.createElement('dialog');
      const enabled=this.view?.attributes.control_enabled;
      d.innerHTML=`<div class="eyebrow">Eine bewusste Entscheidung</div><h3>${q.direction==='charge'?'Energie aufnehmen':'Netzbezug verringern'}</h3>
        <p class="sub">${q.direction==='charge'?'Dein Speicher nimmt zusätzliche Energie auf.':'Dein Speicher darf den Eigenverbrauch versorgen. Eine erzwungene Einspeisung ist nicht vorgesehen.'}</p>
        ${[['Dauer',num(q.minutes,0)+' Minuten'],['Batterieleistung bis',num(q.power_w/1000,2)+' kW'],['Energie bis',num(q.energy_kwh,3)+' kWh'],['Stromrechnungs-Differenz im Zeitraum',euro(q.grid_bill_delta_eur)],['Modell-Mehrkosten inkl. Speicherwert',euro(q.estimated_extra_eur)],['Konservativer Budgetansatz',euro(q.budget_eur)],['Vergleichspreis späterer Energie',num(q.reference_eur_kwh*100,2)+' ct/kWh']].map(([k,v])=>`<div class="item"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}
        <p class="foot">Annahmen: Laden ${num(q.eta_charge*100,0)} %, Entladen ${num(q.eta_discharge*100,0)} % Wirkungsgrad · Einspeisung ${num(q.export_eur_kwh*100,2)} ct/kWh · Verschleiß ${num(q.wear_eur_kwh*100,2)} ct/kWh.</p>
        <label for="budget">Mein geschätztes Kostenbudget in Euro</label><input id="budget" type="number" min="0" max="20" step="0.01" value="${Math.max(.01,Math.ceil(q.budget_eur*100-1e-9)/100).toFixed(2)}">
        <div class="warning">Schätzung gegenüber unveränderter momentaner Batterieleistung. Spätere Preise und der normale Reglerverlauf können abweichen. Das Budget ist eine Abbruchschwelle im Modell, keine garantierte Kostenobergrenze. Angebot gilt 60 Sekunden.</div>
        ${!enabled?'<p class="sub">Steuerung noch gesperrt. Dieses Angebot lässt sich prüfen; der Start bleibt bis zur Freischaltung deaktiviert.</p>':''}
        <p id="dialog-error" class="error" role="alert"></p><div class="row"><button class="secondary" id="cancel">Jetzt nicht</button><button id="confirm" ${enabled?'':'disabled'}>Einmalig freigeben</button></div>`;
      this.shadowRoot.append(d);d.showModal();
      d.querySelector('#cancel').addEventListener('click',()=>d.close());
      d.addEventListener('close',()=>{d.remove();this.render();});
      d.querySelector('#confirm').addEventListener('click',async()=>{
        const button=d.querySelector('#confirm');button.disabled=true;
        try{await this.service('confirm',{token:q.token,budget_eur:Number(d.querySelector('#budget').value)});d.close();}
        catch(e){d.querySelector('#dialog-error').textContent=e.message||String(e);button.disabled=false;}
      });
    }catch(e){this.error(e);}finally{this._busy=false;}
  }
}
customElements.define('ortsnetz-support-card',OrtsnetzSupportCard);
window.customCards=window.customCards||[];
window.customCards.push({type:'ortsnetz-support-card',name:'Ortsnetz · Beitrag & Kosten',description:'Messungen, Netzstützungsdialog und private Kostenauswertung.'});
