"""Stable, local sensors for upstream HACS mapping and the private dashboard."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from . import DOMAIN, utcnow
from .model import number, stamp, window_stats

# (entity suffix, Solar API key, unit, device class)
FIELDS = [(f'voltage_l{i}', f'Voltage_AC_Phase_{i}', 'V', 'voltage') for i in range(1,4)] + [
    ('frequency','Frequency_Phase_Average','Hz','frequency'),
    ('grid_power','PowerReal_P_Sum','W','power'),
    ('apparent_power','PowerApparent_S_Sum','VA','apparent_power'),
    ('power_factor','PowerFactor_Sum',None,'power_factor'),
] + [(f'current_l{i}',f'Current_AC_Phase_{i}','A','current') for i in range(1,4)]


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    engine = hass.data[DOMAIN]
    entities = [Meter(engine,*f) for f in FIELDS]
    for suffix,key,unit,device in FIELDS[:4]:
        entities += [Meter(engine,suffix+'_'+stat,key,unit,device,stat) for stat in ['min','max','avg']]
    entities += [StorageSOC(engine), Support(engine), Totals(engine,'grid_bill_eur','EUR','monetary'),
                 Totals(engine,'import_kwh','kWh','energy'),
                 Totals(engine,'export_kwh','kWh','energy'),
                 Totals(engine,'battery_throughput_kwh','kWh','energy')]
    async_add_entities(entities)


class Meter(CoordinatorEntity,SensorEntity):
    _attr_should_poll = False
    _attr_state_class = 'measurement'
    def __init__(self,engine,suffix,key,unit,device,stat=None):
        super().__init__(engine)
        self._attr_unique_id = 'ortsnetz_meter_'+suffix
        self.entity_id = 'sensor.ortsnetz_meter_'+suffix
        self._attr_name = 'Ortsnetz Meter '+suffix.replace('_',' ')
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device
        self.key,self.stat = key,stat

    @property
    def available(self):
        engine = self.coordinator
        if not engine.meter:
            return False
        # Public measurements must be grid-side; do not publish island data.
        grid = engine.hass.states.get('sensor.grid_connection_status')
        if not grid or grid.state != 'grid':
            return False
        try:
            if not 0 <= (utcnow()-stamp(engine.data['meter_at'])).total_seconds() <= 30:
                return False
            if self.stat:
                window_stats(engine.samples,self.key,utcnow())
            else:
                raw=number(engine.meter[self.key])
                if self.key=='PowerFactor_Sum':
                    number(abs(raw),0,1)
                elif self.key.startswith('Current_'):
                    number(abs(raw),0,1000)
                elif self.key=='PowerApparent_S_Sum':
                    number(raw,0,100000)
            return True
        except (KeyError,ValueError):
            return False

    @property
    def native_value(self):
        if not self.available:
            return None
        e = self.coordinator
        if self.stat:
            result = window_stats(e.samples,self.key,utcnow())[self.stat]
        else:
            result = number(e.meter[self.key])
        # Fronius signs current/PF by flow direction. API requires magnitudes;
        # signed total real power retains import/export direction independently.
        if self.key.startswith('Current_') or self.key=='PowerFactor_Sum':
            result = abs(result)
        return round(result,4)

    @property
    def extra_state_attributes(self):
        return {'source':'Smart Meter at grid connection', 'window_seconds':300 if self.stat else None}


class Support(CoordinatorEntity,SensorEntity):
    _attr_unique_id = 'ortsnetz_support_session'
    _attr_name = 'Ortsnetz Netzstützung'
    _attr_icon = 'mdi:transmission-tower'
    _attr_should_poll = False
    entity_id = 'sensor.ortsnetz_support_session'
    def _handle_coordinator_update(self):
        # The detailed card's attributes are larger than meter readings. Keep
        # regular recorder writes to once/minute, with immediate mode changes.
        e=self.coordinator
        key=(e.phase,e.data.get('recommendation'),e.data.get('control_enabled'))
        now=utcnow()
        if key!=getattr(self,'_last_key',None) or not getattr(self,'_last_push',None) or (now-self._last_push).total_seconds()>=60:
            self._last_key,self._last_push=key,now
            super()._handle_coordinator_update()

    @property
    def available(self):
        return True  # Session/release intent must stay visible during telemetry loss.
    @property
    def native_value(self):
        return self.coordinator.phase
    @property
    def extra_state_attributes(self):
        e=self.coordinator
        # Deliberately contains no settings, IPs, coordinates or upload payloads.
        attributes = {k:e.data.get(k) for k in ['recommendation','recommendation_age','offer','offer_reason',
            'last_reason','session','totals','shadow','error','control_enabled']}
        attributes['history'] = [{k:h.get(k) for k in ['ended','reason','totals','accounted_estimated_extra_eur']}
                                 for h in e.history[-5:]]
        return attributes


class Totals(CoordinatorEntity,SensorEntity):
    _attr_should_poll = False
    def __init__(self,engine,key,unit,device):
        super().__init__(engine)
        self.key=key
        self._attr_unique_id='ortsnetz_observed_'+key
        self.entity_id='sensor.ortsnetz_observed_'+key
        self._attr_name='Ortsnetz Beobachtung '+key
        self._attr_native_unit_of_measurement=unit
        self._attr_device_class=device
        self._attr_state_class='total' if key=='grid_bill_eur' else 'total_increasing'
    @property
    def available(self):
        return True
    @property
    def native_value(self):
        return round(self.coordinator.totals[self.key],6)
    @property
    def extra_state_attributes(self):
        return {'scope':'Gesamter Hausanschluss; keine kausal gemessenen Netzstützungs-Mehrkosten',
                'covered_seconds':self.coordinator.totals['covered_seconds'],
                'gap_seconds':self.coordinator.totals['gap_seconds']}


class StorageSOC(CoordinatorEntity,SensorEntity):
    _attr_unique_id = 'ortsnetz_storage_soc'
    _attr_name = 'Ortsnetz Speicher Ladezustand'
    _attr_native_unit_of_measurement = '%'
    _attr_device_class = 'battery'
    _attr_state_class = 'measurement'
    entity_id = 'sensor.ortsnetz_storage_soc'
    @property
    def available(self):
        e=self.coordinator
        try:
            number(e.storage.get('StateOfCharge_Relative'),0,100)
            return bool(e.storage_at and 0 <= (utcnow()-e.storage_at).total_seconds()<=90 and e.meter)
        except ValueError:
            return False
    @property
    def native_value(self):
        return round(number(self.coordinator.storage['StateOfCharge_Relative'],0,100),2) if self.available else None
