const MODE = 'select.wattpilot_charging_mode';
const CHARGER_ENERGY = 'number.wattpilot_next_trip_charging';
const CHARGER_TIME = 'sensor.car_next_trip_charger_time';
const READY_BY = 'input_datetime.car_next_trip_ready_by';
const ENERGY = 'input_number.car_next_trip_energy_kwh';
const MODES = ['Eco', 'Default', 'Next Trip'];
const TIME = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
const PRESETS = [5, 10, 20, 30];

function finite(value) {
  return value != null && String(value).trim() && Number.isFinite(Number(value)) ? Number(value) : null;
}

class NextTripCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
  }

  setConfig() {
    if (this.fields) return;
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;container-type:inline-size;color:var(--primary-text-color,#213631);font-family:inherit}
      *{box-sizing:border-box}
      ha-card{display:block;padding:20px;border-radius:var(--ha-card-border-radius,24px);background:var(--ha-card-background,#fff)}
      header{display:flex;align-items:center;gap:12px}
      header ha-icon{flex:none;display:grid;place-items:center;width:42px;height:42px;border-radius:14px;background:var(--secondary-background-color,#eaf0eb);color:var(--primary-text-color,#213631);--mdc-icon-size:22px}
      h2{font-size:19px;line-height:1.2;margin:0;font-weight:650}
      p{margin:0;line-height:1.45}
      .summary,.readback,.hint{font-size:13px;color:var(--secondary-text-color,#5e7368)}
      .readback{margin-top:12px}
      form{margin-top:16px}
      .fields,.actions{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px}
      label{display:grid;gap:6px;font-size:13px;font-weight:600;min-width:0}
      .day{color:var(--secondary-text-color,#5e7368);font-weight:400}
      input,button{font:inherit;min-width:0;min-height:44px;border:1px solid var(--divider-color,#dce5de);border-radius:12px;color:inherit;background:transparent}
      input{width:100%;padding:8px 10px;font-size:16px;color-scheme:light dark}
      input:focus-visible,button:focus-visible{outline:2px solid var(--primary-text-color,#213631);outline-offset:2px}
      button{font-size:13px;font-weight:650;padding:7px;cursor:pointer}
      button:disabled{opacity:.5;cursor:default}
      .presets{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin-top:8px}
      .presets button{white-space:nowrap;padding-inline:3px}
      button[aria-pressed=true]{background:var(--secondary-background-color,#eaf0eb);border-color:var(--primary-color,#21866d)}
      .actions{margin-top:14px;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr)}
      .main{background:#12634f;color:#fff;border-color:transparent}
      .message{font-size:13px;margin-top:10px;color:var(--energy-warning-color,#875400)}
      .message[data-kind=success]{color:var(--primary-text-color,#213631)}
      p:empty{display:none}
      @container(max-width:300px){ha-card{padding:16px 12px}.fields{gap:6px}}
      @container(max-width:245px){.fields,.actions{grid-template-columns:1fr}.presets{grid-template-columns:repeat(2,minmax(0,1fr))}}
    </style>
    <ha-card>
      <header>
        <ha-icon icon="mdi:car-clock" aria-hidden="true"></ha-icon>
        <div><h2>Next Trip</h2><p class="summary"></p></div>
      </header>
      <p class="readback"></p>
      <form>
        <div class="fields">
          <label><span>Ready by<span class="day"></span></span><input type="time" name="ready" required></label>
          <label>Add energy (kWh) <input type="number" name="energy" inputmode="numeric" min="1" max="100" step="1" required></label>
        </div>
        <div class="presets" role="group" aria-label="Energy presets">
          ${PRESETS.map(kWh => `<button type="button" data-kwh="${kWh}" aria-pressed="false">${kWh} kWh</button>`).join('')}
        </div>
        <div class="actions">
          <button class="main" type="submit" aria-describedby="trip-hint">Set Next Trip</button>
          <button class="eco" type="button">Use Eco</button>
        </div>
      </form>
      <p class="hint message" id="trip-hint"></p>
      <p class="message feedback" role="status" aria-live="polite" aria-atomic="true"></p>
    </ha-card>`;
    const query = selector => this.shadowRoot.querySelector(selector);
    this.fields = {
      form: query('form'), ready: query('[name=ready]'), energy: query('[name=energy]'),
      submit: query('.main'), eco: query('.eco'), summary: query('.summary'),
      readback: query('.readback'), hint: query('.hint'), feedback: query('.feedback'), day: query('.day'),
      presets: [...this.shadowRoot.querySelectorAll('[data-kwh]')],
    };
    this.fields.form.addEventListener('submit', event => {
      event.preventDefault();
      this.submitTrip(this.fields.ready.value, this.fields.energy.value);
    });
    this.fields.eco.addEventListener('click', () => this.returnToEco());
    for (const field of [this.fields.ready, this.fields.energy]) {
      field.addEventListener('input', () => this.edit(field));
    }
    for (const button of this.fields.presets) {
      button.addEventListener('click', () => {
        this.fields.energy.value = button.dataset.kwh;
        this.edit(this.fields.energy);
      });
    }
    this.update();
  }

  getCardSize() { return 4; }
  getGridOptions() { return {columns: 'full', rows: 'auto'}; }

  set hass(hass) {
    this._hass = hass;
    if (this.pending?.sent) this.checkConfirmation();
    this.update();
  }

  disconnectedCallback() {
    clearTimeout(this.confirmationTimer);
    this.pending = null;
  }

  entity(id) { return this._hass?.states[id]; }
  state(id) { return this.entity(id)?.state; }

  chargingPower() {
    const power = finite(this.state('sensor.wattpilot_charging_power'));
    return power >= 0 ? power : null;
  }

  energyUnit() { return this.entity(CHARGER_ENERGY)?.attributes?.unit_of_measurement; }

  chargerEnergy() {
    const energy = finite(this.state(CHARGER_ENERGY));
    if (energy === null) return null;
    if (this.energyUnit() === 'Wh') return energy / 1000;
    return this.energyUnit() === 'kWh' ? energy : null;
  }

  tripUnavailable() {
    if (!MODES.includes(this.state(MODE))) return 'Charger unavailable.';
    if (this.state('binary_sensor.grid_control_ready') !== 'on') return 'Next Trip is paused until grid control is ready.';
    if (!this.entity(MODE)?.attributes?.options?.includes('Next Trip') || this.chargerEnergy() === null) {
      return 'Next Trip settings are unavailable from the charger.';
    }
    return '';
  }

  confirmationTime() { return this.entity(CHARGER_TIME)?.attributes?.confirmed_at; }

  departureDay(time, now = new Date()) {
    const zone = this._hass?.config?.time_zone;
    if (!zone || !TIME.test(time)) return '';
    if (this.clockZone !== zone) {
      this.clockZone = zone;
      this.clock = new Intl.DateTimeFormat('en-GB', {timeZone: zone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
    }
    return time > this.clock.format(now) ? 'today' : 'tomorrow';
  }

  tripConfirmed(request) {
    const confirmation = Date.parse(this.confirmationTime());
    const previous = Date.parse(request.previousConfirmation);
    const energy = this.chargerEnergy();
    return Number.isFinite(confirmation) && (!Number.isFinite(previous) || confirmation > previous)
      && this.state(CHARGER_TIME) === request.time && this.state(MODE) === 'Next Trip'
      && energy !== null && Math.abs(energy - request.energy) < 0.001;
  }

  edit(field) {
    field.dataset.edited = 'true';
    this.feedback = null;
    this.update();
  }

  update() {
    const fields = this.fields;
    if (!fields || !this._hass) return;
    const text = (element, value) => {
      if (element.textContent !== value) element.textContent = value;
    };
    const mode = this.state(MODE);
    const connected = MODES.includes(mode);
    const power = this.chargingPower();
    const label = this.state('input_boolean.car_cheap_grid_active') === 'on' && mode === 'Default' ? 'Cheap-grid charging'
      : this.state('input_boolean.car_boost_active') === 'on' && mode === 'Eco' ? 'Eco with solar boost' : mode;
    text(fields.summary, connected ? `${label} · ${power === null ? 'Power unavailable' : (power / 1000).toFixed(2) + ' kW'}` : 'Charger unavailable');
    const confirmed = this.state(CHARGER_TIME)?.slice(0, 5);
    const reported = this.chargerEnergy();
    text(fields.readback, mode === 'Next Trip'
      ? `Charger setting · ${reported === null ? 'energy unavailable' : reported + ' kWh'} · ${TIME.test(confirmed) ? 'last confirmed time ' + confirmed : 'time unavailable'}`
      : '');
    text(fields.hint, this.tripUnavailable());
    const ready = this.state(READY_BY)?.slice(0, 5);
    this.syncField(fields.ready, TIME.test(ready) ? ready : '');
    const day = this.departureDay(fields.ready.value);
    text(fields.day, day ? ' · ' + day : '');
    const energy = finite(this.state(ENERGY));
    this.syncField(fields.energy, energy === null ? '' : String(energy));
    const busy = Boolean(this.pending);
    fields.ready.disabled = fields.energy.disabled = busy;
    fields.submit.disabled = busy || Boolean(this.tripUnavailable());
    fields.eco.disabled = busy || !connected || mode === 'Eco';
    for (const button of fields.presets) {
      button.disabled = busy;
      button.setAttribute('aria-pressed', String(Number(button.dataset.kwh) === Number(fields.energy.value)));
    }
    fields.feedback.dataset.kind = this.feedback?.kind || '';
    text(fields.feedback, busy ? this.pending.kind === 'eco' ? 'Waiting for Eco mode…'
      : 'Waiting for the charger to confirm…' : this.feedback?.message || '');
  }

  syncField(field, value) {
    if (field.dataset.edited || field.dataset.synced === value) return;
    field.value = value;
    field.dataset.synced = value;
  }

  async submitTrip(time, rawEnergy) {
    if (this.pending || this.tripUnavailable()) return;
    const energy = finite(rawEnergy);
    if (!TIME.test(time) || !Number.isInteger(energy) || energy < 1 || energy > 100) return;
    await this.send(
      {kind: 'trip', time: time + ':00', energy, previousConfirmation: this.confirmationTime()},
      'car_set_next_trip', {requested_time: time + ':00', requested_energy_kwh: energy},
    );
  }

  async returnToEco() {
    const mode = this.state(MODE);
    if (this.pending || !MODES.includes(mode) || mode === 'Eco') return;
    await this.send({kind: 'eco'}, 'car_return_to_eco', {});
  }

  async send(request, service, data) {
    this.pending = request;
    this.feedback = null;
    this.update();
    try {
      await this._hass.callService('script', service, data);
      if (this.pending !== request) return;
      request.sent = true;
      if (this.checkConfirmation()) return;
      this.confirmationTimer = setTimeout(() => {
        if (this.pending === request) this.finish(false);
      }, 8000);
    } catch {
      if (this.pending === request) this.finish(false);
    }
  }

  checkConfirmation() {
    const request = this.pending;
    if (!request || (request.kind === 'eco' ? this.state(MODE) !== 'Eco' : !this.tripConfirmed(request))) return false;
    this.finish(true);
    return true;
  }

  finish(success) {
    clearTimeout(this.confirmationTimer);
    const request = this.pending;
    this.pending = null;
    if (success && request.kind === 'trip' && this.fields) {
      delete this.fields.ready.dataset.edited;
      delete this.fields.energy.dataset.edited;
      delete this.fields.ready.dataset.synced;
      delete this.fields.energy.dataset.synced;
    }
    this.feedback = {kind: success ? 'success' : 'warning', message: success
      ? request.kind === 'eco' ? 'Eco mode confirmed.' : 'Next Trip confirmed by the charger.'
      : request.kind === 'eco' ? 'The charger did not confirm Eco mode. Try again.'
        : 'The charger did not confirm this trip. Check its current mode and try again.'};
    this.update();
  }
}

if (!customElements.get('next-trip-card')) {
  customElements.define('next-trip-card', NextTripCard);
  window.customCards ??= [];
  window.customCards.push({type: 'next-trip-card', name: 'Next Trip', description: 'Set a Wattpilot departure and review charger confirmation.'});
}
