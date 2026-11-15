"""Check the installed Next Trip service without Home Assistant or hardware."""
import ast
import asyncio
import datetime
import sys
import time
import types
import unittest
from pathlib import Path

ROOT = Path(sys.argv.pop(1)) if len(sys.argv)>1 else Path('/config/custom_components/wattpilot')


class DepartureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tree=ast.parse((ROOT/'services.py').read_text())
        node=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='async_service_SetNextTrip')
        self.props={'ftt':43200,'tds':1};self.events=[];self.writes=[]
        self.confirm=True;self.sent=True;self.readbacks=None;self.disconnect_on_send=False
        self.hass=types.SimpleNamespace(bus=types.SimpleNamespace(async_fire=lambda *args:self.events.append(args)))
        self.charger=types.SimpleNamespace(name='test',connected=True,allPropsInitialized=True)
        async def charger(*args):return self.charger
        async def get_prop(_charger,key):
            if self.readbacks:return self.readbacks.pop(0)
            return self.props.get(key)
        async def set_prop(_charger,key,value):
            self.writes.append((key,value))
            if self.confirm:self.props[key]=value
            if self.disconnect_on_send:self.charger.connected=False
            return self.sent
        async def sleep(_seconds):pass
        ns=dict(HomeAssistant=object,ServiceCall=object,datetime=datetime,time=time,
                CONF_DEVICE_ID='device_id',CONF_TRIGGER_TIME='trigger_time',DOMAIN='wattpilot',
                async_GetChargerFromDeviceID=charger,async_GetChargerProp=get_prop,
                async_SetChargerProp=set_prop,asyncio=types.SimpleNamespace(sleep=sleep))
        import logging
        ns['_LOGGER']=logging.getLogger('next-trip-test')
        exec(compile(ast.Module(body=[node],type_ignores=[]),'services.py','exec'),ns)
        self.run_service=ns['async_service_SetNextTrip']

    async def request(self,when):
        await self.run_service(self.hass,types.SimpleNamespace(data={'device_id':'test-device','trigger_time':when}))

    async def test_0730_is_local_0730_with_european_automatic_dst(self):
        await self.request('07:30:00')
        self.assertEqual(self.writes,[('ftt',27000)])
        self.assertEqual(self.events[-1][0],'wattpilot_next_trip_applied')

    async def test_midnight_and_end_of_day_stay_within_local_day(self):
        for text,seconds in [('00:00:00',0),('23:59:59',86399)]:
            await self.request(text);self.assertEqual(self.props['ftt'],seconds)

    async def test_dst_mode_does_not_shift_local_deadline(self):
        for mode in (0,1,2):
            self.props['tds']=mode;await self.request('08:00:00')
            self.assertEqual(self.props['ftt'],28800)

    async def test_invalid_time_rejected_without_writes(self):
        with self.assertRaises(ValueError):await self.request('25:00:00')
        self.assertEqual(self.writes,[])

    async def test_unconfirmed_property_does_not_report_success(self):
        self.confirm=False
        with self.assertRaises(TimeoutError):await self.request('07:00:00')
        self.assertEqual(self.events,[])

    async def test_failed_send_does_not_report_success(self):
        self.sent=False
        with self.assertRaises(RuntimeError):await self.request('07:00:00')
        self.assertEqual(self.events,[])

    async def test_reapplying_same_time_still_confirms_the_current_property(self):
        self.props['ftt']=25200
        await self.request('07:00:00')
        self.assertEqual(self.events[-1][1]['seconds'],25200)

    async def test_malformed_readbacks_never_report_a_confirmed_deadline(self):
        self.confirm=False
        for value,requested in [(False,'00:00:00'),(27000.9,'07:30:00'),
                                ('unavailable','07:30:00'),({},'07:30:00'),
                                (float('nan'),'07:30:00')]:
            with self.subTest(value=value):
                self.props['ftt']=value
                with self.assertRaises(TimeoutError):await self.request(requested)
                self.assertEqual(self.events,[])

    async def test_temporary_invalid_readback_can_recover_within_the_deadline(self):
        self.confirm=False
        self.readbacks=['unavailable',None,27000]
        await self.request('07:30:00')
        self.assertEqual(self.events[-1][1]['seconds'],27000)

    async def test_disconnect_after_send_cannot_confirm_cached_time(self):
        self.disconnect_on_send=True
        with self.assertRaises(RuntimeError):await self.request('07:30:00')
        self.assertEqual(self.events,[])

    async def test_disconnected_or_uninitialized_charger_cannot_receive_a_request(self):
        for attr in ('connected','allPropsInitialized'):
            with self.subTest(attr=attr):
                self.charger.connected=True;self.charger.allPropsInitialized=True
                setattr(self.charger,attr,False)
                with self.assertRaises(RuntimeError):await self.request('07:30:00')
                self.assertEqual(self.writes,[])


if __name__=='__main__':unittest.main(verbosity=2)
