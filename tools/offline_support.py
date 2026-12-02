from pathlib import Path
import time
from maa.controller import CustomController
class Memory(CustomController):
    def connect(self): return True
    def request_uuid(self): return 'offline-fixtures'
    def screencap(self): raise RuntimeError('offline_capture_forbidden')
    def click(self,*args): raise RuntimeError('offline_input_forbidden')
class Guard:
    def check(self): pass
    def wait(self,job,seconds=8):
        deadline=time.monotonic()+seconds
        while not job.done:
            if time.monotonic()>deadline: raise RuntimeError('native_job_timeout')
            time.sleep(.01)
        if not job.succeeded: raise RuntimeError('native_job_failed')
        return job
class Controller:
    def __init__(self):
        self.native=Memory();Guard().wait(self.native.post_connection())
        self.window={'client':[1281,670]};self.input_method='Offline'
