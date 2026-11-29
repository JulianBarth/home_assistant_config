const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');

let NextTripCard;
let expire;
const context = {
  HTMLElement: class { attachShadow() { this.shadowRoot = {}; } },
  customElements: {get: () => undefined, define: (_, card) => { NextTripCard = card; }},
  window: {},
  setTimeout: callback => { expire = callback; },
  clearTimeout: () => { expire = undefined; },
};
vm.runInNewContext(readFileSync('www/next-trip-card.js', 'utf8'), context);

function fixture(changes = {}) {
  const states = {};
  const set = (id, state, attributes = {}) => {
    states[id] = {state: String(state), attributes};
  };
  set('binary_sensor.grid_control_ready', 'on');
  set('select.wattpilot_charging_mode', 'Eco', {options: ['Eco', 'Default', 'Next Trip']});
  set('number.wattpilot_next_trip_charging', '20000', {unit_of_measurement: 'Wh'});
  set('sensor.wattpilot_charging_power', '0');
  set('sensor.car_next_trip_charger_time', '07:30:00', {confirmed_at: '2026-11-17T08:00:00+01:00'});
  set('input_datetime.car_next_trip_ready_by', '07:30:00');
  set('input_number.car_next_trip_energy_kwh', '20');
  for (const [id, value] of Object.entries(changes)) states[id].state = value;
  const calls = [];
  const card = new NextTripCard();
  card.update = () => {};
  card.hass = {states, config: {time_zone: 'Europe/Berlin'},
    callService: async (...args) => { calls.push(args); }};
  return {card, set, calls};
}

test('blocks setting a trip when grid control or the charger is unavailable', async () => {
  for (const changes of [
    {'binary_sensor.grid_control_ready': 'off'},
    {'select.wattpilot_charging_mode': 'unavailable'},
    {'number.wattpilot_next_trip_charging': 'unavailable'},
  ]) {
    const {card, calls} = fixture(changes);
    assert.ok(card.tripUnavailable());
    await card.submitTrip('07:30', '20');
    assert.equal(calls.length, 0);
  }
});

test('sends one validated request with both values and prevents duplicate submissions', async () => {
  const {card, calls} = fixture();
  await card.submitTrip('07:30', '5.5');
  await card.submitTrip('25:30', '20');
  assert.equal(calls.length, 0);
  const request = card.submitTrip('06:15', '30');
  await card.submitTrip('12:00', '10');
  await request;
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], 'script');
  assert.equal(calls[0][1], 'car_set_next_trip');
  assert.equal(calls[0][2].requested_time, '06:15:00');
  assert.equal(calls[0][2].requested_energy_kwh, 30);
});

test('requires a fresh deadline confirmation plus matching amount and actual Next Trip mode', () => {
  const {card, set} = fixture();
  const request = {time: '07:30:00', energy: 20, previousConfirmation: card.confirmationTime()};
  assert.equal(card.tripConfirmed(request), false);
  set('select.wattpilot_charging_mode', 'Next Trip');
  assert.equal(card.tripConfirmed(request), false);
  set('sensor.car_next_trip_charger_time', '07:30:00', {confirmed_at: '2026-11-17T08:01:00+01:00'});
  set('number.wattpilot_next_trip_charging', '2', {unit_of_measurement: 'kWh'});
  assert.equal(card.tripConfirmed(request), false);
  set('number.wattpilot_next_trip_charging', '20000', {unit_of_measurement: 'Wh'});
  assert.equal(card.tripConfirmed(request), true);
});

test('missing power stays unavailable and Eco can be selected while grid control is paused', async () => {
  const {card, calls} = fixture({
    'select.wattpilot_charging_mode': 'Default',
    'sensor.wattpilot_charging_power': 'unavailable',
    'binary_sensor.grid_control_ready': 'off',
  });
  assert.equal(card.chargingPower(), null);
  await card.returnToEco();
  assert.equal(calls[0][1], 'car_return_to_eco');
});

test('completion needs telemetry and an unconfirmed request can be retried', async () => {
  const {card, calls} = fixture();
  await card.submitTrip('07:30', '20');
  assert.equal(card.feedback, null);
  expire();
  assert.equal(card.feedback.kind, 'warning');
  await card.submitTrip('07:30', '20');
  assert.equal(calls.length, 2);
});

test('interprets a departure using the Home Assistant timezone', () => {
  const {card} = fixture();
  const evening = new Date('2026-11-17T18:00:00Z');
  assert.equal(card.departureDay('19:30', evening), 'today');
  assert.equal(card.departureDay('18:30', evening), 'tomorrow');
  assert.equal(card.departureDay('', evening), '');
});
