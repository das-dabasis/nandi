"""Reuse the existing Windows broker for a bot owned outside Genie's process."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import time
import re

from .ownership import process_alive, trading_process_alive


def launch(root: Path, python: str, arguments: list[str]) -> Path:
    close_failed_launch(root,root/'data/genie-trading')
    # Scheduler tasks do not inherit the launching terminal's environment.
    diagnostics=os.environ.get('TRADINGAI_CYCLE_DIAGNOSTICS','').strip().lower() in {'1','true','yes','on'}
    arguments=[*arguments,'--cycle-diagnostics','1' if diagnostics else '0']
    completed=subprocess.run([python,str(root/'scripts/independent_task.py'),
        '--script','scripts/genie_trading_worker.py','--',*arguments],cwd=root,
        capture_output=True,text=True,encoding='utf-8',timeout=40,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if completed.returncode:
        raise ValueError('The independent bot launcher failed; no running bot is confirmed')
    line=next((item for item in completed.stdout.splitlines() if item.startswith('Run record: ')),None)
    if not line:raise ValueError('The bot launcher did not provide a saved run record')
    path=Path(line.removeprefix('Run record: ')).resolve()
    if not path.is_relative_to((root/'artifacts/independent-runs').resolve()) or path.name!='status.json' or not path.is_file():
        raise ValueError('The bot launcher returned an invalid ownership record')
    return path


def saved_launch(root: Path, session: Path) -> dict:
    try:
        value=json.loads((session/'runtime-launch.json').read_text(encoding='utf-8'))
        path=Path(value['record']).resolve()
        if not path.is_relative_to((root/'artifacts/independent-runs').resolve()) or path.name!='status.json':return {}
        record=json.loads(path.read_text(encoding='utf-8'))
        return {**record,'record_path':str(path),'requested_at':value['requested_at']}
    except (OSError,ValueError,KeyError,TypeError):return {}


def alive(record: dict) -> bool:
    if record.get('status') not in {'running','launching'}:return False
    if failed_bot(record):return False
    pids=[record[key] for key in ('worker_pid','child_pid') if record.get(key)]
    if pids:
        if Path(record.get('target','')).name=='genie_trading_worker.py':
            # Windows can reuse a dead bot PID for an unrelated application.
            # Match the same process identity/start-time rules as runtime locks.
            return any(trading_process_alive(pid,record.get('created_at')) is not False for pid in pids)
        return any(process_alive(pid) is not False for pid in pids)
    return time.time()-record.get('created_at',0)<90


def failed_bot(record: dict) -> dict:
    """Only a current failed heartbeat plus two dead PIDs proves startup ended."""
    target=Path(record.get('target',''))
    if target.name!='genie_trading_worker.py' or not record.get('child_pid'):return {}
    session=target.resolve().parents[1]/'data/genie-trading'
    try:
        paths=[path for path in [session/'status.json',*session.glob('status-recovery-*.json')] if path.is_file()]
        if not paths:return {}
        state=json.loads(max(paths,key=lambda path:path.stat().st_mtime).read_text(encoding='utf-8'))
    except (OSError,ValueError,TypeError):return {}
    if state.get('heartbeat',0)<record.get('requested_at',record.get('created_at',0)):return {}
    if state.get('running') is not False or not state.get('last_error'):return {}
    if process_alive(state.get('pid')) is not False or process_alive(record['child_pid']) is not False:return {}
    return state


def close_failed_launch(root: Path, session: Path) -> None:
    record=saved_launch(root,session)
    if not record or record.get('status') not in {'running','launching'} or not failed_bot(record):return
    if Path(record.get('target','')).resolve()!=(root/'scripts/genie_trading_worker.py').resolve():return
    path=Path(record['record_path'])
    if process_alive(record.get('worker_pid')) is not False:
        name=record.get('scheduler_task','')
        if not re.fullmatch(r'CodexIndependent-[a-f0-9]{32}',name):
            raise ValueError('The prior bot failed; close its old task terminal before retrying')
        stopped=subprocess.run(['schtasks.exe','/End','/TN',name],capture_output=True,text=True,
            timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if stopped.returncode:raise ValueError('The failed task terminal could not be closed; close it before retrying Start Bot')
    # No trading process or protection owner is terminated here. The scheduler
    # cleanup is allowed only after both recorded bot processes are confirmed dead.
    record.update(status='failed',exit_code=1,observed_startup_failure=True)
    record.pop('record_path',None);record.pop('requested_at',None)
    from database_creation.progress_report import save_progress_report
    if save_progress_report(path,record)!=path:raise ValueError('Failed launcher status could not be saved; review its task record before retrying')


def read_log(root: Path, session: Path, previous: str = '', position: int = 0) -> dict:
    """Read only the owned bot log; initial view tails a bounded byte window."""
    record=saved_launch(root,session)
    if record:
        target=Path(record.get('target','')).resolve()
        if target!=(root/'scripts/genie_trading_worker.py').resolve():
            raise ValueError('The saved launch does not belong to the trading worker')
        path=Path(record['record_path']).parent/'execution.log'
        state=record.get('status','unknown')
    else:
        path=session/'worker.log'
        state='No independent bot run recorded'
    identity=str(path)
    reset=previous!=identity
    diagnostic=''
    candidates=[item for item in [session/'status.json',*session.glob('status-recovery-*.json')] if item.is_file()]
    if candidates:
        try:
            runtime=json.loads(max(candidates,key=lambda item:item.stat().st_mtime).read_text(encoding='utf-8'))
            current=not record or runtime.get('heartbeat',0)>=record.get('requested_at',0)
            if current and runtime.get('running') is False and runtime.get('last_error'):
                state=runtime.get('status','Bot startup failed')
                diagnostic='Recorded bot status: '+state+'\n'+str(runtime['last_error'])
        except (OSError,ValueError,TypeError):pass
    if not path.is_file():
        return {'record':identity,'content':'','position':0,'reset':reset,
                'status':state,'diagnostic':diagnostic,'message':'Waiting for bot output' if record else 'No bot log yet; output will appear when the bot starts'}
    size=path.stat().st_size
    reset=reset or position<0 or position>size
    start=max(0,size-65536) if reset else int(position)
    with path.open('rb') as stream:
        stream.seek(start)
        if reset and start:
            stream.readline()  # Skip the partial first line, including UTF-8 fragments.
        data=stream.read(65536)
        end=stream.tell()
    # An actively written final codepoint may be incomplete. Leave those bytes
    # for the next read rather than inserting replacement characters.
    try:content=data.decode('utf-8')
    except UnicodeDecodeError as error:
        if error.end==len(data) and error.reason=='unexpected end of data':
            end-=len(data)-error.start
            content=data[:error.start].decode('utf-8',errors='replace')
        else:content=data.decode('utf-8',errors='replace')
    return {'record':identity,'content':content.replace('\r\n','\n'),
            'position':end,'reset':reset,'status':state,'diagnostic':diagnostic,'message':'Bot output'}
