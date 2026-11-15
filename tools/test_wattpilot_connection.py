import ast,asyncio,logging,threading,types,unittest,sys
from pathlib import Path
root=Path(sys.argv.pop(1)) if len(sys.argv)>1 else Path('/config/custom_components/wattpilot')
def functions(file,names,ns):
 tree=ast.parse(file.read_text()); nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(file),'exec'),ns)
 return ns
class Charger:
 def __init__(self,connected=False,initialized=False,fail=False):
  self.connected=connected; self.allPropsInitialized=initialized; self.fail=fail; self.stopped=False; self.name='test'
 def connect(self):
  if self.fail: raise OSError('connection failed')
 def disconnect(self): self.stopped=True
class SetupTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.ns={'_LOGGER':logging.getLogger('test'),'CONF_CONNECTION':'connection','CONF_LOCAL':'local','CONF_CLOUD':'cloud','CONF_IP_ADDRESS':'ip_address','CONF_PASSWORD':'password','CONF_SERIAL':'serial','CONF_TIMEOUT':'timeout','DEFAULT_TIMEOUT':15,'asyncio':asyncio,'wattpilot':types.SimpleNamespace()}
  functions(root/'utils.py',{'async_ConnectCharger','async_DisconnectCharger'},self.ns)
 async def connect(self,c): return await self.ns['async_ConnectCharger']('entry',{'timeout':0},c)
 async def test_unreachable_attempt_stops_worker(self):
  c=Charger(); self.assertIs(await self.connect(c),False); self.assertTrue(c.stopped)
 async def test_incomplete_status_stops_worker(self):
  c=Charger(True); self.assertIs(await self.connect(c),False); self.assertTrue(c.stopped)
 async def test_connect_exception_stops_worker(self):
  c=Charger(fail=True); self.assertIs(await self.connect(c),False); self.assertTrue(c.stopped)
 async def test_success_keeps_connection(self):
  c=Charger(True,True)
  self.assertIs(await self.ns['async_ConnectCharger']('entry',{'timeout':1},c),c); self.assertFalse(c.stopped)
 async def test_repeated_failures_release_every_attempt(self):
  cs=[Charger() for _ in range(20)]
  for c in cs: await self.connect(c)
  self.assertTrue(all(c.stopped for c in cs))
 async def test_ready_on_final_timeout_tick_is_accepted(self):
  c=Charger()
  async def final_tick(_seconds):
   c.connected=True; c.allPropsInitialized=True
  self.ns['asyncio']=types.SimpleNamespace(sleep=final_tick,CancelledError=asyncio.CancelledError)
  self.assertIs(await self.ns['async_ConnectCharger']('entry',{'timeout':1},c),c)
  self.assertFalse(c.stopped)
 async def test_incomplete_status_on_final_tick_still_disconnects(self):
  c=Charger()
  async def final_tick(_seconds): c.connected=True
  self.ns['asyncio']=types.SimpleNamespace(sleep=final_tick,CancelledError=asyncio.CancelledError)
  self.assertIs(await self.ns['async_ConnectCharger']('entry',{'timeout':1},c),False)
  self.assertTrue(c.stopped)
 async def test_cancelled_setup_stops_worker_and_propagates_cancellation(self):
  c=Charger(); entered=asyncio.Event()
  async def waiting_sleep(_seconds):
   entered.set()
   await asyncio.Future()
  self.ns['asyncio']=types.SimpleNamespace(sleep=waiting_sleep,CancelledError=asyncio.CancelledError)
  task=asyncio.create_task(self.ns['async_ConnectCharger']('entry',{'timeout':60},c))
  await entered.wait()
  task.cancel()
  with self.assertRaises(asyncio.CancelledError): await task
  self.assertTrue(c.stopped,'Cancelled setup must stop the background reconnect worker')
class NewClientTests(SetupTests):
 async def asyncSetUp(self):
  await super().asyncSetUp()
  original=self.ns['async_ConnectCharger']
  async def create(entry,data,c):
   self.ns['wattpilot']=types.SimpleNamespace(Wattpilot=lambda **kwargs:c)
   return await original(entry,{**data,'ip_address':'192.0.2.1'})
  self.ns['async_ConnectCharger']=create
class InitializationTests(unittest.TestCase):
 def test_new_hello_clears_previous_initialization(self):
  file=root/'wattpilot/src/wattpilot/__init__.py'; tree=ast.parse(file.read_text())
  cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Wattpilot')
  hello=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='__on_hello')
  ns={'_LOGGER':logging.getLogger('test')}
  exec(compile(ast.Module(body=[hello],type_ignores=[]),str(file),'exec'),ns)
  c=types.SimpleNamespace(_allPropsInitialized=True)
  msg=types.SimpleNamespace(serial='test',manufacturer='test',devicetype='test',protocol='test')
  ns['__on_hello'](c,msg)
  self.assertFalse(c._allPropsInitialized)
class Socket:
 def __init__(self,block=False): self.calls=0; self.entered=threading.Event(); self.closed=threading.Event(); self.block=block
 def run_forever(self):
  self.calls+=1; self.entered.set()
  if self.block: self.closed.wait(2)
 def close(self): self.closed.set()
class WorkerTests(unittest.TestCase):
 def setUp(self):
  file=root/'wattpilot/src/wattpilot/__init__.py'; tree=ast.parse(file.read_text())
  cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Wattpilot')
  cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in {'connect','disconnect','_set_disconnected','__on_open'}]
  ns={'threading':threading,'_LOGGER':logging.getLogger('test'),'RECONNECT_SECONDS':30,'CONST_CONNECTION_SENTINEL':'connection'}
  exec(compile(ast.Module(body=[cls],type_ignores=[]),str(file),'exec'),ns)
  self.c=ns['Wattpilot'](); self.c._wst=threading.Thread(); self.c._wsapp=Socket(); self.c._property_callback=None
 def tearDown(self):
  self.c.disconnect()
  if self.c._wst.ident is not None: self.c._wst.join(2)
 def test_open_callback_accepts_active_connection(self):
  self.c._wsapp=Socket(True); self.c.connect(); self.assertTrue(self.c._wsapp.entered.wait(1))
  self.c._Wattpilot__on_open(self.c._wsapp)
  self.assertFalse(self.c._wsapp.closed.is_set())
 def test_open_callback_closes_late_handshake_after_disconnect(self):
  self.c.disconnect(); late=Socket()
  self.c._Wattpilot__on_open(late)
  self.assertTrue(late.closed.is_set())
 def test_close_interrupts_backoff(self):
  self.c.connect(); self.assertTrue(self.c._wsapp.entered.wait(1)); self.c.disconnect(); self.c._wst.join(1); self.assertFalse(self.c._wst.is_alive())
 def test_duplicate_connect_does_not_spawn_second_worker(self):
  self.c._wsapp=Socket(True); self.c.connect(); self.assertTrue(self.c._wsapp.entered.wait(1)); worker=self.c._wst; self.c.connect(); self.assertIs(worker,self.c._wst); self.assertEqual(self.c._wsapp.calls,1)
 def test_socket_shutdown_stops_worker(self):
  self.c._wsapp=Socket(True); self.c.connect(); self.assertTrue(self.c._wsapp.entered.wait(1)); self.c.disconnect(); self.c._wst.join(1); self.assertFalse(self.c._wst.is_alive()); self.assertFalse(self.c._connected)
if __name__=='__main__':
 logging.disable(logging.CRITICAL); unittest.main(verbosity=2)
