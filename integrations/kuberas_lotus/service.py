"""Fixed-operation subprocess connection to the trading project's Python runtime."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid
from .ownership import lock_present,active_jobs
from .launcher import launch,saved_launch,alive,read_log
from .mode import observation_mode


class KuberasTradingService:
    OPERATIONS={'status','evaluate','save_preferences','save_trade_settings','candles','events','decisions',
        'schema','database_jobs','launch_database','stop_database','database_log','account','save_account',
        'copy_backtest','export_profile','review_recovery','archive_recovery'}
    COMMANDS={'pause','resume','shutdown','close_paper','register_position','set_profit_lock',
              'manual_entry','close_exchange','start_trailing','apply_profile','attach_exchange','sound'}

    def __init__(self,root:Path,python:Path|None=None):
        self.root=Path(root).resolve()
        self.project=self.root
        self.connected=False
        self.stopping=False
        self.enabled=False
        self.on_change=lambda:None
        self._cached={}
        self._requests=0
        self.config_path=self.root/'genie_assistant/data/kuberas_lotus_integration.json'
        try:
            self.enabled=bool(json.loads(self.config_path.read_text())['connect_on_start'])
        except (OSError,ValueError,KeyError):
            pass
        candidate=self.root/'venv/Scripts/python.exe'
        self.python=str(python or (candidate if candidate.is_file() else sys.executable))
        self.worker=self.root/'scripts/genie_trading_worker.py'
        self.session=self.root/'data/genie-trading'
        self._process=None
        self._lock=threading.RLock()
        # Reopening Genie must surface an independently running protection worker.
        if lock_present(self.session) or alive(saved_launch(self.root,self.session)):
            self.connected=True
            self._cached={'runtime':{'running':True,'status':'Existing worker requires status review'}}
        jobs=active_jobs(self.root,self.session)
        if jobs:
            self.connected=True;self._cached['database_jobs']=jobs

    def snapshot(self):
        """Registry metadata is cached; catalog display never boots the runtime."""
        runtime=self._cached.get('runtime',{})
        return {'connected':self.connected,'running':self.connected,'enabled':self.enabled,
            'supports_connection':True,'kind':'trading','auto_start_label':'Connect data when Genie opens',
            'status':'Stopping; waiting for in-flight work or position protection to finish' if self.stopping else
                'Connected · '+runtime.get('status','stored data available') if self.connected else 'Disconnected · no Genie trading polling',
            'project':str(self.root),'worker_running':bool(runtime.get('running')),'stopping':self.stopping,
            'purpose':'Native Kuberas Lotus interface and explicit runtime controls',
            'sent':0,'failed':0,'activity':runtime.get('activity',[]),
            'detail':'Connected resources: trading data refresh and any explicitly started worker' if self.connected else 'No project workers or polling are started by this disconnected adapter'}

    def set_enabled(self,value):
        self.enabled=bool(value)
        self.config_path.parent.mkdir(parents=True,exist_ok=True)
        temporary=self.config_path.with_name('integration-'+uuid.uuid4().hex+'.tmp')
        temporary.write_text(json.dumps({'connect_on_start':self.enabled}),encoding='utf-8')
        temporary.replace(self.config_path)
        self.on_change()

    def start(self):
        with self._lock:
            if self.stopping:
                raise ValueError('Wait for the existing worker to stop before reconnecting')
            self.connected=True
        self.on_change()
        return {'message':'Trading data connected. Runtime entry remains an explicit action.'}

    def stop(self):
        with self._lock:
            owned_alive=self._owned_alive()
            if owned_alive or lock_present(self.session):
                self.command('shutdown')
                self.stopping=True
                self.on_change()
                return {'message':'Stopping entries; disconnect completes when the managed worker is flat and stopped'}
            if self._requests or self._cached.get('database_jobs'):
                self.stopping=True;self.on_change()
                return {'message':'Disconnect requested; waiting for the current operation to finish'}
            self.connected=False;self._cached={}
        self.on_change()
        return {'message':'Disconnected. Trading polling and worker startup are disabled.'}

    def request(self,operation:str,payload:dict|None=None):
        if operation not in self.OPERATIONS:
            raise ValueError('Unsupported trading operation')
        with self._lock:
            if not self.connected:
                raise ValueError('Connect Kuberas Lotus in Project Integrations before accessing its runtime')
            if self.stopping and operation not in {'status','database_jobs','database_log'}:
                raise ValueError('The integration is stopping; trading mutations are disabled')
            self._requests+=1
        try:
            return self._request(operation,payload)
        finally:
            with self._lock:
                self._requests-=1
                owned_alive=self._owned_alive()
                if self.stopping and not self._requests and not owned_alive and not lock_present(self.session) and not self._cached.get('database_jobs'):
                    self.connected=False;self.stopping=False;self._cached={};self.on_change()

    def _request(self,operation,payload):
        flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
        request_started=time.perf_counter() if operation=='status' and os.environ.get('TRADINGAI_CYCLE_DIAGNOSTICS','').strip().lower() in {'1','true','yes','on'} else None
        completed=subprocess.run([self.python,str(self.worker),'--operation',operation],
            cwd=self.root,input=json.dumps(payload or {},allow_nan=False),capture_output=True,
            text=True,encoding='utf-8',timeout=90,creationflags=flags)
        if completed.returncode:
            # Runtime diagnostics can contain private exchange details; return
            # only the worker's structured error, not arbitrary stderr.
            try:
                result=json.loads(completed.stdout)
            except (ValueError,TypeError):
                raise RuntimeError('Trading runtime could not load. Check the project Python dependencies.') from None
            raise ValueError(result.get('error','Trading operation failed'))
        result=json.loads(completed.stdout)
        if operation=='status':
            compute=result.pop('_cycle_diag_status_compute_s',None)
            if request_started is not None:
                elapsed=time.perf_counter()-request_started
                print('CYCLE_DIAG GENIE_STATUS '+json.dumps({
                    'subprocess_total_s':round(elapsed,6),
                    'worker_status_compute_s':compute,
                    'startup_import_ipc_estimate_s':round(max(0,elapsed-compute),6) if isinstance(compute,(int,float)) else None,
                    'worker_cycle_active_snapshot':result.get('runtime',{}).get('cycle_active'),
                },sort_keys=True),flush=True)
            self._cached=result
        elif operation=='launch_database':
            self._cached['database_jobs']=[*self._cached.get('database_jobs',[]),{'record_path':result['record'],'status':'launching'}]
        return result

    def start_paper(self):
        return self.start_runtime('paper')

    def _owned_alive(self):
        return (self._process is not None and self._process.poll() is None) or alive(saved_launch(self.root,self.session))

    def start_runtime(self,mode,resume_position=False,enable_entries=False):
        if mode not in {'configured','paper','exchange'}:raise ValueError('Unsupported trading runtime mode')
        with self._lock:
            if not self.connected or self.stopping:
                raise ValueError('Connect the project before starting the bot')
            if self._owned_alive() or lock_present(self.session):
                raise ValueError('A bot is already running or starting; inspect its status before restarting')
            if not resume_position and (self._cached.get('recovery_available') or self._cached.get('recovery_error')):
                raise ValueError('Resolve the saved position before starting a new bot. Resume saved position or confirm it is already closed after checking the account.')
            self.session.mkdir(parents=True,exist_ok=True)
            requested=time.time()
            arguments=['--configured-session','--observation-mode','1' if observation_mode() else '0'] if mode=='configured' else ['--paper-session'] if mode=='paper' else ['--exchange-session']
            arguments+=['--started-at',str(requested)]
            if resume_position:arguments.append('--resume-position')
            if enable_entries:arguments.append('--enable-entries')
            launch_started=time.perf_counter()
            record=launch(self.root,self.python,arguments)
            if os.environ.get('TRADINGAI_CYCLE_DIAGNOSTICS','').strip().lower() in {'1','true','yes','on'}:
                print('CYCLE_DIAG GENIE_LAUNCH '+json.dumps({'broker_request_s':round(time.perf_counter()-launch_started,6)}),flush=True)
            from database_creation.progress_report import save_progress_report
            path=self.session/'runtime-launch.json'
            if save_progress_report(path,{'record':str(record),'requested_at':requested})!=path:
                raise ValueError('The bot launch was requested, but its ownership pointer could not be saved. Inspect the independent terminal before retrying.')
            self._cached['runtime']={'running':False,'status':'Bot starting; waiting for the worker heartbeat','launching':True}
        self.on_change()
        return {'message':'Bot startup requested in an independent terminal; waiting for confirmed runtime status'}

    def command(self,action,payload=None):
        if action not in self.COMMANDS:
            raise ValueError('Unsupported runtime control')
        if self.stopping and action not in {'shutdown','pause','close_exchange','close_paper','sound'}:
            raise ValueError('The integration is stopping; new actions are disabled')
        owned_alive=self._owned_alive()
        if not lock_present(self.session) and not owned_alive:
            raise ValueError('No managed paper worker is connected')
        self.session.mkdir(parents=True,exist_ok=True)
        path=self.session/'command.json'
        temporary=path.with_name('command-'+uuid.uuid4().hex+'.tmp')
        temporary.write_text(json.dumps({'id':uuid.uuid4().hex,'action':action,'payload':payload or {},'requested_at':time.time()},allow_nan=False),encoding='utf-8')
        temporary.replace(path)
        return {'message':f'{action} requested; the worker will confirm it in runtime status'}

    def shutdown(self):
        # Closing Genie detaches the UI only. Stop Bot / Disconnect are explicit
        # operator actions; a running bot continues under the independent broker.
        return None

    def read_log(self,previous='',position=0):
        # File inspection does not spawn the project's interpreter or a bot.
        return read_log(self.root,self.session,previous,position)
