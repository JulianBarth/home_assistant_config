"""Local meter adapter, explicit consent sessions and private accounting.

The external upload is exclusively the separate upstream HACS integration.
No coordinates or remote API credentials are needed here.
"""
from __future__ import annotations
import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import logging
import secrets

import voluptuous as vol
from homeassistant.core import ServiceCall, SupportsResponse
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import discovery, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .model import number, stamp, quote, interval, command_percent, bill, battery_grid

DOMAIN = 'ortsnetz_support'
_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = vol.Schema({DOMAIN: vol.Schema({
    vol.Required('fronius_url'): str,
    vol.Required('ac_limit_w'): vol.Coerce(float),
    vol.Required('dc_limit_w'): vol.Coerce(float),
    vol.Required('capacity_kwh'): vol.Coerce(float),
    vol.Required('export_eur_kwh'): vol.Coerce(float),
    vol.Required('notify_service'): str,
    vol.Optional('control_enabled', default=False): bool,
})}, extra=vol.ALLOW_EXTRA)


def utcnow():
    return datetime.now(timezone.utc)


async def async_setup(hass, config):
    if DOMAIN not in config:
        return True
    engine = Engine(hass, config[DOMAIN])
    hass.data[DOMAIN] = engine
    await engine.restore()
    await discovery.async_load_platform(hass, 'sensor', DOMAIN, {}, config)
    for name, handler in [('quote', engine.make_quote), ('confirm', engine.confirm),
                          ('stop', engine.stop_service), ('apply', engine.apply),
                          ('release', engine.release)]:
        hass.services.async_register(DOMAIN, name, handler,
            supports_response=SupportsResponse.ONLY if name == 'quote' else SupportsResponse.NONE)
    async def started(_):
        engine.unsub = async_track_time_interval(hass, engine.tick, timedelta(seconds=10))
        await engine.tick(utcnow())
    async def stopping(_):
        # Intent is persisted before hardware changes; a restart never resumes it.
        await engine.save()
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, started)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stopping)
    return True


class Engine(DataUpdateCoordinator):
    def __init__(self, hass, settings):
        super().__init__(hass, _LOGGER, name=DOMAIN)
        self.settings = settings
        self.store = Store(hass, 1, DOMAIN)
        self.meter = {}
        self.storage = {}
        self.storage_at = None
        self.samples = deque()
        self.session = None
        self.pending = None
        self.phase = 'idle'
        self.last_reason = None
        self.previous = None
        self.history = []
        self.totals = {'import_kwh':0., 'export_kwh':0., 'grid_bill_eur':0.,
                       'battery_throughput_kwh':0., 'covered_seconds':0., 'gap_seconds':0.}
        self.shadow = {'charge': {'seconds':0., 'estimated_extra_eur':0.},
                       'discharge': {'seconds':0., 'estimated_extra_eur':0.}}
        self.last_notice = {}
        self.last_save = utcnow()
        self.lock = asyncio.Lock()
        self.last_command = None
        self.command_at = None
        self.data = {}

    async def restore(self):
        saved = await self.store.async_load() or {}
        self.totals.update(saved.get('totals', {}))
        self.history = saved.get('history', [])[-100:]
        self.shadow.update(saved.get('shadow', {}))
        self.previous = saved.get('previous')
        if self.previous:
            self.previous['valid'] = False  # Restart downtime is a gap, not energy.
        if saved.get('session'):
            self.session = saved['session']
            self.phase = 'stopping'
            self.last_reason = 'Neustart: Freigabe wird nicht fortgesetzt'

    async def save(self):
        await self.store.async_save(dict(totals=self.totals, history=self.history[-100:],
                                        shadow=self.shadow, session=self.session, previous=self.previous))

    def state(self, entity, age=None):
        state = self.hass.states.get(entity)
        if state is None:
            raise ValueError(f'Messwert fehlt: {entity}')
        if age is not None and not 0 <= (utcnow()-state.last_reported).total_seconds() <= age:
            raise ValueError(f'Messwert veraltet: {entity}')
        return state

    def val(self, entity, low=-1e9, high=1e9, age=None):
        return number(self.state(entity, age).state, low, high)

    def on(self, entity):
        s = self.hass.states.get(entity)
        return bool(s and s.state == 'on')

    def recommendation(self):
        # Select by integration unique ID rather than language-dependent entity name.
        matches = [e for e in er.async_get(self.hass).entities.values()
                   if e.platform == 'ortsnetz_auslastung' and e.unique_id.endswith('_storage_recommendation')
                   and not e.disabled_by]
        if len(matches) != 1:
            raise ValueError('Keine eindeutige Ortsnetz-Empfehlung verfügbar')
        s = self.state(matches[0].entity_id, 420)
        value = {'Laden':'charge', 'Entladen':'discharge', 'Keine Aktion':'none'}.get(s.state, s.state)
        if value not in ('charge','discharge','none'):
            raise ValueError('Ortsnetz-Empfehlung nicht verfügbar')
        return value, (utcnow()-s.last_reported).total_seconds()

    async def fetch(self, endpoint):
        url = self.settings['fronius_url'].rstrip('/')+'/solar_api/v1/'+endpoint+'?Scope=System'
        async with asyncio.timeout(5):
            async with async_get_clientsession(self.hass).get(url, allow_redirects=False) as response:
                response.raise_for_status()
                body = await response.json(content_type=None)
        if body['Head']['Status']['Code'] != 0:
            raise ValueError('Fronius API meldet einen Fehler')
        if abs((utcnow()-stamp(body['Head']['Timestamp'])).total_seconds()) > 30:
            raise ValueError('Fronius API-Zeitstempel veraltet')
        return body['Body']['Data']

    def battery_power(self):
        # Template timestamps can stay unchanged for hours at a genuine 0 W.
        # Validate the polled physical inputs instead of template change time.
        self.val('sensor.reading_energy_inverter_ac_output',-30000,30000,30)
        channels = [self.val(f'sensor.fronius_dc_power_{i}',0,65535,60) for i in (1,2)]
        # SunSpec's uint16 not-implemented sentinel is normal for an unused
        # MPPT. It is distinct from missing/stale telemetry on either channel.
        if all(value == 65535 for value in channels):
            raise ValueError('Keine auswertbaren PV-Eingänge')
        self.val('sensor.fronius_dc_sf',-10,10)
        return self.val('sensor.battery_power',-30000,30000)

    def inputs(self):
        now = utcnow()
        rec, rec_age = self.recommendation()
        age = (now-stamp(self.data['meter_at'])).total_seconds()
        if age > 30 or not self.meter:
            raise ValueError('Smart Meter nicht aktuell')
        raw_soc = self.val('sensor.reading_energy_battery_soc_scaled', .01, 10000, 45)/100
        if not self.storage_at or (now-self.storage_at).total_seconds() > 90:
            raise ValueError('Batterie-API veraltet')
        soc = number(self.storage['StateOfCharge_Relative'],0,100)
        if abs(raw_soc-soc) > 5:
            raise ValueError('Widersprüchliche SOC-Messwerte')
        prices = self.state('sensor.tibber_cached_energy_prices').attributes
        rows = list(prices.get('today', []))+list(prices.get('tomorrow', []))
        # Existing cache uses cached_today/cached_tomorrow attributes if present.
        if not rows:
            rows = list(prices.get('cached_today', []))+list(prices.get('cached_tomorrow', []))
        model = self.state('sensor.reutlingen_energy_model').attributes
        return dict(when=now.isoformat(), recommendation=rec, recommendation_age=rec_age,
            telemetry_age=age, grid_ready=self.on('binary_sensor.grid_control_ready')
                and self.state('sensor.grid_connection_status').state == 'grid',
            inverter_valid=self.on('binary_sensor.inverter_data_valid'),
            master_on=self.on('input_boolean.battery_automation_on'),
            manual=self.on('input_boolean.manual_battery_charge'),
            car_busy=self.on('binary_sensor.car_charging_stable') or self.on('input_boolean.car_boost_active')
                or self.on('input_boolean.car_cheap_grid_active') or self.val('sensor.wattpilot_charging_power',0,30000,60)>100,
            capacity_kwh=self.settings['capacity_kwh'], soc=soc,
            floor_soc=max(self.val('input_number.soc_target_default',0,95)+5,
                          self.val('sensor.computed_target_soc',0,100)),
            eta_charge=number(model.get('charge_efficiency'),.5,1),
            eta_discharge=number(model.get('discharge_efficiency'),.5,1),
            ac_limit_w=self.settings['ac_limit_w'],dc_limit_w=self.settings['dc_limit_w'],
            grid_w=self.meter['PowerReal_P_Sum'],
            battery_w=self.battery_power(),
            wear_eur_kwh=self.val('input_number.battery_wear_cost_per_kwh',0,200)/100,
            export_eur_kwh=self.settings['export_eur_kwh'],
            reference_eur_kwh=self.val('sensor.tibber_energy_average_price_next_12_hours',-500,1000)/100,
            prices=rows)

    async def make_quote(self, call: ServiceCall):
        async with self.lock:
            if self.phase != 'idle':
                raise HomeAssistantError('Eine Netzstützung läuft bereits oder wird beendet')
            try:
                x = self.inputs()
                q = quote(x, x['recommendation'], call.data.get('power_w',1000), call.data.get('minutes',15))
            except (KeyError, ValueError) as err:
                raise HomeAssistantError(str(err)) from err
            q['token'] = secrets.token_urlsafe(18)
            self.pending = q
            return q

    async def confirm(self, call):
        async with self.lock:
            q = self.pending
            if not self.settings['control_enabled']:
                raise HomeAssistantError('Steuerung ist noch nicht freigeschaltet')
            if self.phase != 'idle' or not q or call.data.get('token') != q['token'] or utcnow() >= stamp(q['expires_at']):
                raise HomeAssistantError('Freigabe abgelaufen; bitte neue Kostenschätzung öffnen')
            try:
                x = self.inputs()
                fresh = quote(x,q['direction'],q['power_w'],q['minutes'])
                if fresh['budget_eur'] > q['budget_eur']+.005 or abs(fresh['power_w']-q['power_w']) > 50:
                    raise ValueError('Kosten oder verfügbare Leistung haben sich geändert')
                limit = number(call.data.get('budget_eur'),0,20)
                if fresh['budget_eur'] > limit:
                    raise ValueError('Die geschätzten Kosten übersteigen dein Budget')
            except (ValueError, KeyError) as err:
                self.pending = None
                raise HomeAssistantError(str(err)) from err
            self.pending = None
            now = utcnow()
            self.session = dict(quote=q, started=now.isoformat(),
                until=(now+timedelta(minutes=q['minutes'])).isoformat(),
                budget_eur=limit, totals={k:0. for k in self.totals}, previous=None,
                accounted_estimated_extra_eur=0., accounted_budget_eur=0.)
            self.phase = 'active'
            try:
                await self.save()  # Persist intent BEFORE requesting any hardware action.
            except BaseException:
                # A failed/cancelled save must not leave executable in-memory intent.
                self.session = None
                self.phase = 'idle'
                self.publish()
                raise
            self.publish()
            self.hass.bus.async_fire('ortsnetz_support_tick')

    async def stop_service(self, call):
        async with self.lock:
            await self.stop('Vom Nutzer beendet')

    async def stop(self, reason):
        self.pending = None
        if self.session:
            self.phase = 'stopping'
            self.last_reason = reason
            await self.save()
            self.publish()
            self.hass.bus.async_fire('ortsnetz_support_tick')

    def active_guard(self):
        if not self.settings['control_enabled']:
            raise ValueError('Steuerung wurde deaktiviert')
        if self.phase != 'active' or not self.session:
            raise ValueError('Keine freigegebene Sitzung')
        if utcnow() >= stamp(self.session['until']):
            raise ValueError('Zeitlimit erreicht')
        x = self.inputs()
        q = self.session['quote']
        if x['recommendation'] != q['direction']:
            raise ValueError('Empfehlung beendet oder geändert')
        if not (x['grid_ready'] and x['inverter_valid'] and x['master_on']) or x['manual'] or x['car_busy']:
            raise ValueError('Sicherheitsbedingung oder vorrangiger Betrieb')
        if q['direction'] == 'charge' and x['soc'] >= 95:
            raise ValueError('SOC-Obergrenze erreicht')
        if q['direction'] == 'discharge' and x['soc'] <= max(q['floor_soc'],x['floor_soc']):
            raise ValueError('Reserve erreicht')
        # The tariff must still be covered and may not exceed the accepted maximum.
        price = self.val('sensor.tibber_cached_energy_prices',-5,10)
        if not self.on('binary_sensor.tibber_cached_price_data_valid') or price > q['max_price_eur_kwh']+.00001:
            raise ValueError('Preis nicht mehr durch die Freigabe gedeckt')
        spent = self.session.get('accounted_budget_eur',0.)
        # Reserve worst-case grid cost for one 10-second sampling interval.
        q = self.session['quote']
        buffer = self.settings['ac_limit_w']/1000*(max(price,0)+max(q['reference_eur_kwh'],0)/q['eta_charge']+q['wear_eur_kwh'])/360
        if max(0,spent)+buffer >= self.session['budget_eur']:
            raise ValueError('Kostenbudget erreicht')
        elapsed = (utcnow()-stamp(self.session['started'])).total_seconds()
        # A register acknowledgement is not evidence of physical support.
        actual = x['battery_w']
        desired = q['power_w']*(1 if q['direction']=='charge' else -1)
        effective = actual >= min(100,desired*.25) if desired>0 else actual <= max(-100,desired*.25)
        if not effective and elapsed>90:
            raise ValueError('Keine passende physische Batterieleistung nach 90 Sekunden')
        return x

    async def apply(self, call):
        # Only called inside the single existing battery coordinator. All normal
        # delayed scripts are gated while active/stopping; no second writer loop.
        async with self.lock:
            if self.phase != 'active' or self.session is None:
                return
            try:
                x = self.active_guard()
                q = self.session['quote']
                base = self.val('sensor.reading_max_allowed_discharge_power',1,100000,60)
                pct = command_percent(q['power_w'],base)
                if q['direction'] == 'charge':
                    out, incoming = 65536-pct, pct
                else:
                    out, incoming = pct, 0  # Self-consumption only, never forced export.
                async def write(address,value):
                    self.active_guard()  # Recheck after every awaited hardware operation.
                    await self.hass.services.async_call('modbus','write_register',
                        {'hub':'fronius1','unit':1,'address':address,'value':value}, blocking=True)
                if (self.last_command == (out,incoming) and self.command_at
                    and (utcnow()-self.command_at).total_seconds()<45):
                    return
                # Widen first to avoid an inverted window inherited from any mode.
                await write(40366,10000)
                await write(40365,out)
                await write(40366,incoming)
                self.active_guard()
                await self.hass.services.async_call('switch','turn_on',{'entity_id':'switch.storctl_mod'},blocking=True)
                self.last_command = (out,incoming)
                self.command_at = utcnow()
            except asyncio.CancelledError:
                self.phase = 'stopping'
                self.last_reason = 'Batterieaktion wurde unterbrochen'
                # Shield cleanup against cancellation; persisted session intent
                # also forces cleanup rather than resuming after a restart.
                await asyncio.shield(self._release())
                raise
            except Exception as err:
                await self.stop(str(err))
                # Already inside coordinator: release immediately, not on the next tick.
                await self._release()

    async def release(self, call):
        async with self.lock:
            if self.phase == 'stopping':
                await self._release()

    async def _release(self):
        # Keep stopping state on failure so the coordinator retries cleanup.
        await self.hass.services.async_call('script','stop_battery_charging',{},blocking=True)
        await self.hass.services.async_call('input_boolean','turn_off',
            {'entity_id':'input_boolean.battery_no_discharging_active'},blocking=True)
        if self.session:
            record = dict(self.session, reason=self.last_reason, ended=utcnow().isoformat())
            record.pop('previous',None)
            self.history.append(record)
            self.history = self.history[-100:]
            await self.append_record(dict(type='session', **record))
        self.session = None
        self.last_command = None
        self.phase = 'idle'
        await self.save()
        self.publish()
        await self.notice('ended','Netzstützung beendet',self.last_reason or 'Beendet')
        self.hass.bus.async_fire('ortsnetz_support_tick')

    async def append_record(self, record):
        def append():
            path = Path(self.hass.config.path('ortsnetz_support-'+utcnow().strftime('%Y-%m')+'.jsonl'))
            with path.open('a',encoding='utf-8') as f:
                f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+'\n')
            path.chmod(0o600)
        await self.hass.async_add_executor_job(append)

    async def notice(self,key,title,message):
        # Notifications only open the cost dialog. They never authorize a session.
        now = utcnow()
        if key in self.last_notice and (now-self.last_notice[key]).total_seconds()<3600:
            return
        self.last_notice[key] = now
        domain, service = self.settings['notify_service'].split('.',1)
        if self.hass.services.has_service(domain,service):
            try:
                await self.hass.services.async_call(domain,service,dict(title=title,message=message,
                    data={'tag':'ortsnetz-support','group':'energy','url':'/energy-overview/ortsnetz',
                          'clickAction':'/energy-overview/ortsnetz',
                          'actions':[{'action':'URI','title':'Kosten prüfen','uri':'/energy-overview/ortsnetz'}]}))
            except Exception:
                # A phone outage must not interrupt metering, safety or accounting.
                _LOGGER.warning('Ortsnetz push could not be delivered; metering remains active')

    async def tick(self, now):
        async with self.lock:
            try:
                body = await self.fetch('GetMeterRealtimeData.cgi')
                candidates = [m for m in body.values() if m.get('Enable') == 1 and m.get('Meter_Location_Current') == 0]
                if len(candidates) != 1:
                    raise ValueError('Netzanschluss-Zähler nicht eindeutig')
                meter = candidates[0]
                for i in range(1,4):
                    number(meter[f'Voltage_AC_Phase_{i}'],150,300)
                number(meter['Frequency_Phase_Average'],45,55)
                self.meter = meter
                self.data['meter_at'] = utcnow().isoformat()
                self.samples.append((utcnow(),dict(meter)))
                # Keep one sample before the window boundary for LOCF averaging.
                while len(self.samples)>1 and (utcnow()-self.samples[1][0]).total_seconds()>300:
                    self.samples.popleft()
                if not self.storage_at or (utcnow()-self.storage_at).total_seconds()>50:
                    stores = await self.fetch('GetStorageRealtimeData.cgi')
                    controllers = [s['Controller'] for s in stores.values() if s.get('Controller',{}).get('Enable')==1]
                    if len(controllers) != 1:
                        raise ValueError('Batterie nicht eindeutig')
                    self.storage = controllers[0]
                    self.storage_at = utcnow()
                self.data['error'] = None
            except Exception as err:
                # Never publish stale readings after a failed request.
                self.meter = {}
                self.samples.clear()
                self.data['error'] = 'Lokale Messdaten fehlen'
                _LOGGER.debug('Local telemetry unavailable: %s',type(err).__name__)
            now = utcnow()
            try:
                rec, age = self.recommendation()
            except ValueError:
                rec, age = 'unavailable', None
            self.data.update(recommendation=rec,recommendation_age=age)
            sample = {'when':now.isoformat(),'valid':False}
            try:
                if not self.meter or self.state('sensor.grid_connection_status').state != 'grid':
                    raise ValueError('Keine bestätigten Netzdaten')
                sample.update(valid=True, grid_w=number(self.meter['PowerReal_P_Sum']),
                    battery_w=self.battery_power(),
                    price=self.val('sensor.tibber_cached_energy_prices',-5,10),
                    export_price=self.settings['export_eur_kwh'])
                if not self.on('binary_sensor.tibber_cached_price_data_valid'):
                    sample['valid'] = False
            except (ValueError,KeyError):
                sample['valid'] = False
            if self.previous:
                delta = interval(self.previous,sample)
                for k,v in delta.items():
                    self.totals[k] += v
                if self.session and self.phase == 'active' and self.session['previous']:
                    session_delta = interval(self.session['previous'],sample)
                    for k,v in session_delta.items():
                        self.session['totals'][k] += v
                    if session_delta['covered_seconds']:
                        old = self.session['previous']
                        q = self.session['quote']
                        hours = session_delta['covered_seconds']/3600
                        target, base = old['battery_w'], q['baseline_battery_w']
                        ec, ed = q['eta_charge'], q['eta_discharge']
                        counter_grid = old['grid_w']-battery_grid(target,ec,ed)+battery_grid(base,ec,ed)
                        bill_delta = (bill(old['grid_w'],old['price'],old['export_price'])
                                      -bill(counter_grid,old['price'],old['export_price']))*hours
                        stored_delta = (target-base)/1000*hours
                        value = stored_delta*(ed*q['reference_eur_kwh'] if stored_delta>=0
                                               else q['reference_eur_kwh']/ec)
                        wear = (abs(target)-abs(base))/1000*hours*q['wear_eur_kwh']
                        self.session['accounted_estimated_extra_eur'] += bill_delta-value+wear
                        self.session['accounted_budget_eur'] = self.session.get('accounted_budget_eur',0.) + max(0,bill_delta)+max(0,-stored_delta)/ec*max(0,q['reference_eur_kwh'])+max(0,wear)
            self.previous = sample
            if self.phase == 'active':
                self.session['previous'] = sample
                try:
                    self.active_guard()
                except (ValueError,KeyError) as err:
                    await self.stop(str(err))
            if self.phase == 'stopping' or self.phase == 'active':
                self.hass.bus.async_fire('ortsnetz_support_tick')
            self.data['offer'] = None
            self.data['offer_reason'] = None
            if self.phase == 'idle' and rec in ('charge','discharge'):
                try:
                    q = quote(self.inputs(),rec)
                    self.data['offer'] = q
                    # A 10-second shadow opportunity; do not fill outages or restart gaps.
                    if self.previous and sample['valid']:
                        elapsed = delta.get('covered_seconds',0) if 'delta' in locals() else 0
                        if elapsed:
                            shadow = self.shadow[rec]
                            shadow['seconds'] += elapsed
                            shadow['estimated_extra_eur'] += q['estimated_extra_eur']*elapsed/(q['minutes']*60)
                    await self.notice(rec,'Netzstützung möglich',
                        f"{'Laden' if rec=='charge' else 'Eigenverbrauch aus Batterie'}: "
                        f"Modell-Mehrkosten {q['estimated_extra_eur']:.2f} €, "
                        f"Budgetansatz {q['budget_eur']:.2f} € / {q['minutes']:g} min. Kosten prüfen und selbst entscheiden.")
                except (ValueError,KeyError) as err:
                    self.data['offer_reason'] = str(err)
            if rec == 'unavailable':
                since = self.data.setdefault('unavailable_since',now.isoformat())
                if (now-stamp(since)).total_seconds()>900:
                    await self.notice('unavailable','Ortsnetz-Daten fehlen','Seit 15 Minuten keine gültige Empfehlung. Netzstützung ist gesperrt.')
            else:
                self.data.pop('unavailable_since',None)
            if self.meter and self.settings['control_enabled'] is False:
                self.data['control_note'] = 'Beobachtung: Steuerung noch nicht freigeschaltet'
            if (now-self.last_save).total_seconds() >= 60:
                self.last_save = now
                await self.save()
                try:
                    snapshot = self.inputs()
                    snapshot.pop('prices',None)  # No repeated full daily price tables.
                except (ValueError,KeyError):
                    snapshot = None
                await self.append_record(dict(type='observation',**sample,recommendation=rec,
                    snapshot=snapshot,offer=self.data['offer'],session_active=self.phase=='active'))
            self.publish()

    def publish(self):
        self.data.update(phase=self.phase,last_reason=self.last_reason,
            session=self.session, totals=dict(self.totals), shadow=self.shadow,
            history=self.history[-10:], control_enabled=self.settings['control_enabled'])
        self.async_set_updated_data(dict(self.data))
