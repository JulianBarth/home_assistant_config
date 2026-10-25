const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const registry={};
class Element {
  constructor(){this.listeners={};this.value='.10';this.disabled=false;}
  addEventListener(k,fn){this.listeners[k]=fn;}
}
class Dialog extends Element {
  constructor(){super();this.elements={};}
  querySelector(id){return this.elements[id]??=(new Element());}
  showModal(){this.open=true;}
  close(){this.open=false;this.listeners.close?.();}
  remove(){}
}
class Host {
  attachShadow(){return this.shadowRoot={html:'',dialog:null,
    set innerHTML(v){this.html=v;},get innerHTML(){return this.html;},
    querySelector(id){return id==='dialog[open]'?this.dialog?.open?this.dialog:null:null;},
    append(d){this.dialog=d;}};}
}
const context={HTMLElement:Host,Intl,console,window:{},customElements:{define:(k,v)=>registry[k]=v},document:{createElement:()=>new Dialog()}};
vm.runInNewContext(fs.readFileSync('www/ortsnetz-support-card.js','utf8'),context);
function rig(enabled=true){
  const calls=[];const card=new registry['ortsnetz-support-card']();card.setConfig({});
  const state={state:'idle',attributes:{recommendation:'charge',control_enabled:enabled,offer:{minutes:15,power_w:1000,estimated_extra_eur:.02,budget_eur:.07},totals:{}}};
  const q={...state.attributes.offer,direction:'charge',energy_kwh:.25,grid_bill_delta_eur:.07,reference_eur_kwh:.2,token:'one-use-token'};
  card.hass={states:{'sensor.ortsnetz_support_session':state},callWS:async m=>{calls.push(m);return {response:q};},callService:async(...a)=>calls.push(a)};
  return {card,calls,q,state};
}
test('opening the dialog requests only a quote; no consent or hardware action',async()=>{
  const {card,calls}=rig();await card.openDialog();assert.equal(calls.length,1);assert.equal(calls[0].service,'quote');assert.ok(card.shadowRoot.dialog.open);
});
test('only explicit click submits the server token and chosen budget',async()=>{
  const {card,calls}=rig();await card.openDialog();await card.shadowRoot.dialog.querySelector('#confirm').listeners.click();
  assert.equal(calls.length,2);assert.equal(calls[1][1],'confirm');assert.equal(calls[1][2].token,'one-use-token');assert.equal(calls[1][2].budget_eur,.1);
});
test('closing the dialog never authorizes support',async()=>{
  const {card,calls}=rig();await card.openDialog();card.shadowRoot.dialog.querySelector('#cancel').listeners.click();assert.equal(calls.length,1);
});
test('control remains disabled in the observation dialog',async()=>{
  const {card}=rig(false);await card.openDialog();assert.match(card.shadowRoot.dialog.innerHTML,/id="confirm" disabled/);
});
test('missing telemetry renders unknown and never fabricates zero volts',()=>{
  const {card}=rig();assert.ok(card.shadowRoot.html.includes('–'));assert.ok(!card.shadowRoot.html.includes('0 <span>V</span>'));
});
test('an incoming update does not replace an open decision',async()=>{
  const {card}=rig();await card.openDialog();const dialog=card.shadowRoot.dialog;card.hass=card._hass;assert.equal(card.shadowRoot.dialog,dialog);assert.equal(dialog.open,true);
});
test('untrusted reason text is escaped before rendering',()=>{
  const {card,state}=rig();state.attributes.offer_reason='<img src=x onerror=alert(1)>';
  card.hass=card._hass;assert.ok(!card.shadowRoot.html.includes('<img src=x'));
  assert.ok(card.shadowRoot.html.includes('&lt;img'));
});
test('a rejected quote releases the request lock and can be retried',async()=>{
  const {card,calls}=rig();const good=card._hass.callWS;card._hass.callWS=async()=>{throw Error('offline');};
  await card.openDialog();assert.equal(card._busy,false);assert.equal(calls.length,0);
  card._hass.callWS=good;await card.openDialog();assert.equal(calls.length,1);
});
test('a server-rejected confirmation remains open and re-enables review',async()=>{
  const {card}=rig();await card.openDialog();const d=card.shadowRoot.dialog;
  card._hass.callService=async()=>{throw Error('Freigabe abgelaufen');};
  await d.querySelector('#confirm').listeners.click();
  assert.equal(d.open,true);assert.equal(d.querySelector('#confirm').disabled,false);
  assert.equal(d.querySelector('#dialog-error').textContent,'Freigabe abgelaufen');
});
