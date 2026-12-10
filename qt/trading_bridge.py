"""Manual Qt controls for Kuberas Lotus, isolated from Genie conversation actions."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import threading
import math
from PySide6.QtCore import QObject,Property,Signal,Slot,Qt,QTimer,QUrl
from PySide6.QtGui import QDesktopServices,QGuiApplication

from ..integrations.kuberas_lotus.service import KuberasTradingService
from ..integrations.kuberas_lotus.settings_schema import FIELD_TYPES,groups
from ..decision_review.feedback import voice_summary, voice_explanation


class TradingBridge(QObject):
    changed=Signal()
    draftChanged=Signal()
    _finished=Signal(str,object)
    _integrationNotice=Signal()
    logChanged=Signal()
    openLogRequested=Signal()
    _logFinished=Signal(object)
    reviewChanged=Signal()
    reviewRequested=Signal(str,str)
    _reviewNotice=Signal()
    _readingFinished=Signal(str)

    def __init__(self,root:Path,service=None,review_service=None,speaker=None):
        super().__init__()
        self.service=service or KuberasTradingService(root)
        self.review_service=review_service
        self._review_speaker=speaker
        self._reading=False
        self._reading_message=''
        self._readingFinished.connect(self._finishReading,Qt.ConnectionType.QueuedConnection)
        self._automatic_reviews=False
        self._automatic_mode='follow'
        self._seen_review_moments=set()
        if review_service is not None:
            review_service.on_change=lambda:self._reviewNotice.emit()
            self._reviewNotice.connect(self.reviewChanged.emit,Qt.ConnectionType.QueuedConnection)
        self._state={'connected':False,'runtime':{'status':'Not started','running':False},'candles':[]}
        self._draft={};self._revision='';self._busy=False;self._message='Connect data to load the trading workspace'
        self._operation=None;self._pending_work=None
        self._family='candlestick';self._timeframe=5
        self._extra={};self._trade={};self._trade_revision='';self._dirty=False
        self._errors={}
        self._log_text='';self._log_record='';self._log_position=0
        self._log_notice='Waiting for bot output…'
        self._log_status='No bot log loaded';self._log_busy=False;self._log_visible=False
        self._log_following=True;self._closing=False
        self._logFinished.connect(self._completeLog,Qt.ConnectionType.QueuedConnection)
        self._log_timer=QTimer(self);self._log_timer.setInterval(1000);self._log_timer.timeout.connect(self.refreshLog)
        self._finished.connect(self._complete,Qt.ConnectionType.QueuedConnection)
        self.service.on_change=lambda:self._integrationNotice.emit()
        self._integrationNotice.connect(self._update_integration,Qt.ConnectionType.QueuedConnection)
        self._poll=QTimer(self);self._poll.setInterval(15000);self._poll.timeout.connect(self.refresh)
        if service is None and self.service.connected:
            QTimer.singleShot(0,self._update_integration)

    @Property('QVariantMap',notify=changed)
    def state(self):return self._state
    @Property(bool,notify=reviewChanged)
    def automaticReviews(self):return self._automatic_reviews
    @Property(bool,constant=True)
    def reviewAvailable(self):return self.review_service is not None
    @Property(bool,notify=reviewChanged)
    def reviewVoiceEnabled(self):return bool(self.review_service and getattr(self.review_service,'voice_enabled',True))
    @Slot(bool)
    def setReviewVoice(self,enabled):
        if self.review_service:self.review_service.voice_enabled=bool(enabled)
        self.reviewChanged.emit()
    @Slot(str,result='QVariantList')
    def reviewsForMoment(self,moment_id):
        return self.review_service.store.for_moment(moment_id) if self.review_service and moment_id else []
    @Property(bool,notify=reviewChanged)
    def reviewSpeechAvailable(self):
        return bool(self._review_speaker and getattr(self._review_speaker,'provider_name','unavailable')!='unavailable'
                    and callable(getattr(self._review_speaker,'speak_if_idle',None)))
    @Property(bool,notify=reviewChanged)
    def reviewReading(self):return self._reading
    @Property(str,notify=reviewChanged)
    def reviewReadingMessage(self):return self._reading_message
    @Slot(str,str,str)
    def readReview(self,moment_id,review_id,part):
        if self._reading:
            self._reading_message='A review is already being read.';self.reviewChanged.emit();return
        if not self.reviewSpeechAvailable:
            self._reading_message="Speech is unavailable. Check Genie's voice provider.";self.reviewChanged.emit();return
        if part not in {'verdict','explanation'} or not moment_id or not review_id or not self.review_service:
            self._reading_message='Select a completed review to hear it.';self.reviewChanged.emit();return
        try:
            record=self.review_service.store.get_for_moment(moment_id,review_id)
            if not isinstance(record,dict) or record.get('moment_id')!=moment_id or record.get('review_id')!=review_id:
                record=None
            text=(voice_summary(record) if part=='verdict' else voice_explanation(record)) if record else None
        except Exception:
            text=None
        if not text:
            self._reading_message='The selected review has no completed speech output.';self.reviewChanged.emit();return
        self._reading=True;self._reading_message='Reading selected review...';self.reviewChanged.emit()
        def speak():
            try:
                spoken=self._review_speaker.speak_if_idle(text,language='en')
                message='Reading finished.' if spoken else 'Genie is already speaking. Try again when it finishes.'
            except Exception:
                message='Speech failed. The written review is still available.'
            self._readingFinished.emit(message)
        threading.Thread(target=speak,name='genie-review-playback',daemon=True).start()
    @Slot(str)
    def _finishReading(self,message):
        self._reading=False;self._reading_message=message;self.reviewChanged.emit()
    @Slot('QVariantMap',str)
    def reviewMoment(self,row,mode):
        if self.review_service:
            try:
                record=self.review_service.submit(dict(row),mode)
                if isinstance(record,dict) and record.get('review_id'):
                    self.reviewRequested.emit(str(row.get('id','')),str(record['review_id']))
            except (ValueError,TypeError) as exc:self._message=str(exc);self.changed.emit()
            except Exception:self._message='Advisory review store is unavailable.';self.changed.emit()
    @Slot(str,str,str)
    def retryReview(self,moment_id,review_id,mode):
        if self.review_service:
            try:
                record=self.review_service.retry(moment_id,review_id,mode)
                if isinstance(record,dict) and record.get('review_id'):
                    self.reviewRequested.emit(moment_id,str(record['review_id']))
            except (ValueError,TypeError) as exc:self._message=str(exc);self.changed.emit()
            except Exception:self._message='Advisory review store is unavailable.';self.changed.emit()
    @Slot(str)
    def cancelReview(self,review_id):
        if self.review_service:self.review_service.cancel(review_id)
    @Slot(bool,str)
    def setAutomaticReviews(self,enabled,mode):
        if mode not in {'follow','online','offline'} or (enabled and not self.review_service):return
        if enabled and not self._automatic_reviews:
            self._seen_review_moments.update(str(row.get('id')) for row in
                self._state.get('runtime',{}).get('decision_history',[]) if row.get('id'))
        self._automatic_reviews=bool(enabled)
        self._automatic_mode=mode
        if not enabled and self.review_service:self.review_service.cancel_all(automatic_only=True)
        self.reviewChanged.emit()
    def _capture_auto_reviews(self):
        if not self._automatic_reviews or not self.review_service:return
        rows=self._state.get('runtime',{}).get('decision_history',[])
        for row in rows[-100:]:
            moment_id=str(row.get('id') or '')
            if not moment_id or moment_id in self._seen_review_moments:continue
            self._seen_review_moments.add(moment_id)
            if row.get('decision') in {'LONG','SHORT'} or (
                row.get('decision')=='WAIT' and row.get('events')):
                try:self.review_service.submit(row,self._automatic_mode,automatic=True)
                except Exception:
                    self._automatic_reviews=False
                    self._message='Automatic review stopped: advisory store unavailable.'
                    self.reviewChanged.emit();self.changed.emit()
                    break
        if len(self._seen_review_moments)>1000:
            self._seen_review_moments={str(row.get('id')) for row in rows if row.get('id')}
    @Property('QVariantMap',notify=draftChanged)
    def draft(self):return self._draft
    @Property(bool,notify=changed)
    def busy(self):
        # A periodic read must not disable controls on an already loaded workspace.
        return self._busy and (self._operation!='status' or self._pending_work is not None
                               or not self._state.get('connected'))
    @Property(str,notify=changed)
    def message(self):return self._message
    @Property(bool,notify=changed)
    def integrationConnected(self):return bool(self.service.connected)
    @Property(bool,notify=changed)
    def integrationStopping(self):return bool(self.service.stopping)
    @Property(bool,notify=draftChanged)
    def dirty(self):return self._dirty
    @Property(bool,notify=changed)
    def valid(self):return not self._errors
    @Property('QVariantMap',notify=changed)
    def extra(self):return self._extra
    @Property('QVariantMap',notify=draftChanged)
    def tradeDraft(self):return self._trade
    @Property('QVariantList',constant=True)
    def settingsGroups(self):return groups()
    @Property('QVariantList',notify=changed)
    def families(self):return self._state.get('families',[])
    @Property(str,notify=logChanged)
    def logText(self):return self._log_text or self._log_notice
    @Property(str,notify=logChanged)
    def logStatus(self):return self._log_status
    @Property(bool,notify=logChanged)
    def logFollowing(self):return self._log_following

    def _syncLogPolling(self):
        enabled=self._log_visible and self._log_following and self.integrationConnected and not self._closing
        self._log_timer.start() if enabled else self._log_timer.stop()

    @Slot(bool)
    def setLogVisible(self,value):
        self._log_visible=bool(value);self._syncLogPolling()
        if value:self.refreshLog()

    @Slot(bool)
    def setLogFollowing(self,value):
        self._log_following=bool(value);self._syncLogPolling();self.logChanged.emit()

    @Slot()
    def openLog(self):self.openLogRequested.emit()

    @Slot()
    def refreshLog(self):
        if self._closing or self._log_busy:return
        self._log_busy=True
        record,position=self._log_record,self._log_position
        def read():
            try:result=self.service.read_log(record,position)
            except (OSError,ValueError,TypeError):result={'error':'Bot log could not be read; retry Refresh'}
            if not self._closing:self._logFinished.emit(result)
        threading.Thread(target=read,daemon=True).start()

    @Slot(object)
    def _completeLog(self,result):
        self._log_busy=False
        if not isinstance(result,dict) or result.get('error'):
            self._log_status=result.get('error','Bot log unavailable') if isinstance(result,dict) else 'Bot log unavailable'
            self._log_notice=self._log_status
        else:
            content=result.get('content','')
            self._log_text=(content if result.get('reset') else self._log_text+content)[-200000:]
            self._log_record=result.get('record','');self._log_position=result.get('position',0)
            self._log_status=str(result.get('status') or result.get('message') or 'Bot output')
            self._log_notice=result.get('diagnostic') or result.get('message') or 'Waiting for bot output…'
        self.logChanged.emit()

    @Slot()
    def copyLog(self):QGuiApplication.clipboard().setText(self.logText)
    @Property('QVariantList',notify=draftChanged)
    def features(self):
        inventory=next((row['features'] for row in self.families if row['id']==self._family),[])
        selections={(row['family'],row['feature'],row['timeframe']):row for row in self._draft.get('research_selections',[])}
        return [{'id':name,'name':name.removeprefix('CDL'),'enabled':selections.get((self._family,name,self._timeframe),{}).get('enabled',False),
            'required':selections.get((self._family,name,self._timeframe),{}).get('required',True)} for name in inventory]

    def _work(self,name,function):
        if self._closing:return
        if self._busy:
            if self._operation=='status' and name!='status' and self._pending_work is None:
                self._pending_work=(name,function)
                self._message='Waiting for the current refresh before '+name.replace('_',' ')+'…'
                self.changed.emit()
            return
        self._busy=True
        self._operation=name
        labels={'review_recovery':'Checking saved position against the account…',
            'archive_recovery':'Rechecking account and preserving recovery…',
            'runtime':'Sending bot control request…','status':'Refreshing stored data and bot status…'}
        self._message=labels.get(name,'Processing '+name.replace('_',' ')+'…')
        self.changed.emit()
        def run():
            try:result=function()
            except Exception as error:result={'error':str(error)}
            self._finished.emit(name,result)
        threading.Thread(target=run,daemon=True).start()

    @Slot()
    def refresh(self):
        if not self.integrationConnected:
            self._message='Connect Kuberas Lotus in Project Integrations to enable its resources';self.changed.emit();return
        self._work('status',lambda:self.service.request('status'))
    @Slot()
    def connectProject(self):self._work('connect',self.service.start)
    @Slot()
    def disconnectProject(self):
        # Allow cancelling ownership while a data operation is still in flight.
        self._pending_work=None
        try:result=self.service.stop()
        except (OSError,ValueError) as error:result={'error':str(error)}
        self._message=result.get('error') or result['message'];self._update_integration()

    @Slot()
    def _update_integration(self):
        if self.integrationConnected:
            if not self._poll.isActive():self._poll.start()
            if not self._busy:self.refresh()
        else:
            self._poll.stop()
            self._state={'connected':False,'runtime':{'status':'Disconnected','running':False},'candles':[]}
            self._extra={}
        self._syncLogPolling()
        self.changed.emit()
    @Slot()
    def reloadPreferences(self):self._work('reload',lambda:self.service.request('status'))
    @Slot()
    def evaluate(self):self._work('evaluate',lambda:self.service.request('evaluate'))

    @Slot(str)
    def chooseFamily(self,key):
        if key in {row['id'] for row in self.families}:
            self._family=key;self.draftChanged.emit()
    @Slot(int)
    def chooseTimeframe(self,value):
        if value in self._state.get('timeframes',[]):
            self._timeframe=value;self.draftChanged.emit()
    @Slot(int,bool)
    def enableTimeframe(self,value,enabled):
        if value not in self._state.get('timeframes',[]):return
        values=set(self._draft.get('enabled_timeframes',[]))
        values.add(value) if enabled else values.discard(value)
        self._draft['enabled_timeframes']=sorted(values);self.draftChanged.emit()
        self._dirty=True
    @Slot(str,bool,bool)
    def selectFeature(self,name,enabled,required):
        if name not in {row['id'] for row in self.features}:return
        rows=[row for row in self._draft.get('research_selections',[]) if
            (row['family'],row['feature'],row['timeframe'])!=(self._family,name,self._timeframe)]
        rows.append({'family':self._family,'feature':name,'timeframe':self._timeframe,'weight':1.,'enabled':enabled,'required':required})
        self._draft['research_selections']=rows;self.draftChanged.emit()
        self._dirty=True
    @Slot(bool)
    def selectAll(self,value):
        for row in list(self.features):self.selectFeature(row['id'],value,row['required'])

    @Slot(str,'QVariant')
    def setField(self,name,value):
        kind=FIELD_TYPES.get(name)
        try:
            if name=='scoring_mode' and value in ('legacy','stored_research'):parsed=value
            elif kind=='bool':parsed=bool(value)
            elif kind=='int':parsed=int(str(value))
            elif kind=='nullable' and (value is None or str(value).strip()==''):parsed=None
            elif kind in {'float','nullable'}:
                parsed=float(str(value))
                if not math.isfinite(parsed):raise ValueError()
            else:return
        except (ValueError,TypeError):
            self._errors[name]=True;self._message=f'Invalid {name.replace("_"," ")}';self.changed.emit();return
        self._errors.pop(name,None)
        self._draft[name]=parsed;self._dirty=True;self.draftChanged.emit();self.changed.emit()

    @Slot(str,str,bool)
    def selectLegacy(self,kind,name,enabled):
        catalog=self._state.get('legacy_'+kind,[])
        if name not in catalog:return
        key='enabled_'+kind;values=set(self._draft.get(key,[]))
        values.add(name) if enabled else values.discard(name)
        self._draft[key]=[item for item in catalog if item in values]
        self._dirty=True;self.draftChanged.emit()

    @Slot(str,'QVariant')
    def setTradeField(self,name,value):
        try:
            if name=='entry_mode' and value in {'BOTH','LONG','SHORT'}:parsed=value
            elif name=='manual_side' and value in {'LONG','SHORT'}:parsed=value
            elif name in {'bot_risk','manual_risk'}:
                parsed=float(str(value))
                if not math.isfinite(parsed):raise ValueError()
            elif name in {'leverage','manual_leverage'}:parsed=int(str(value))
            else:return
        except (TypeError,ValueError):
            self._errors['trade_'+name]=True;self._message='Enter a valid trade setting';self.changed.emit();return
        self._errors.pop('trade_'+name,None)
        self._trade[name]=parsed;self.draftChanged.emit();self.changed.emit()

    @Slot()
    def saveTradeSettings(self):
        if self._errors:self._message='Correct invalid fields before saving';self.changed.emit();return
        payload={'settings':deepcopy(self._trade),'revision':self._trade_revision}
        self._work('save_trade_settings',lambda:self.service.request('save_trade_settings',payload))

    @Slot(str,'QVariantMap')
    def inspect(self,name,payload):
        allowed={'candles','events','decisions','schema','database_jobs','launch_database','stop_database','database_log','account','save_account','copy_backtest','export_profile','review_recovery','archive_recovery'}
        if name not in allowed:return
        if name=='export_profile':
            if self._errors:self._message='Correct invalid fields before keeping a profile';self.changed.emit();return
            payload={'preferences':deepcopy(self._draft)}
        self._work(name,lambda:self.service.request(name,payload))

    @Slot(str)
    def openDatabaseFolder(self,value):
        path=Path(value).expanduser().resolve().parent
        if path.is_dir():QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @Slot(str)
    def copyText(self,value):QGuiApplication.clipboard().setText(value)
    @Slot(str,result=str)
    def localPath(self,value):return QUrl(value).toLocalFile()

    @Slot()
    def savePreferences(self):
        if self._errors:self._message='Correct invalid fields before saving';self.changed.emit();return
        payload={'preferences':deepcopy(self._draft),'revision':self._revision}
        self._work('save',lambda:self.service.request('save_preferences',payload))
    @Slot()
    def startPaper(self):self._work('runtime',self.service.start_paper)
    @Slot()
    def startExchange(self):self._work('runtime',lambda:self.service.start_runtime('exchange'))
    @Slot()
    def startBot(self):
        if self._state.get('recovery_available') or self._state.get('recovery_error'):
            self._message='Resolve the saved position before Start Bot. Check saved position, then resume for manual close or confirm it is already closed.'
            self.changed.emit()
            return
        self.openLogRequested.emit()
        self._work('runtime',self._startNewBot)

    def _startNewBot(self):
        # A queued click may outlive a status refresh that discovers recovery.
        if self._state.get('recovery_available') or self._state.get('recovery_error'):
            raise ValueError('Resolve the saved position before Start Bot')
        return self.service.start_runtime('configured')
    @Slot()
    def resumePosition(self):self._work('runtime',lambda:self.service.start_runtime('configured',resume_position=True))
    @Slot(str)
    def runtimeControl(self,action):
        if action=='shutdown':
            # Stop must remain available while an unrelated status/API read is busy.
            try:result=self.service.command(action)
            except (OSError,ValueError) as error:result={'error':str(error)}
            self._message=result.get('error') or result.get('message','Stop requested')
            self.changed.emit();return
        self._work('runtime',lambda:self.service.command(action))
    @Slot(str,'QVariantMap')
    def runtimeAction(self,action,payload):
        self._work('runtime',lambda:self.service.command(action,payload))

    @Slot(str,object)
    def _complete(self,name,result):
        self._busy=False
        self._operation=None
        pending=self._pending_work;self._pending_work=None
        if result.get('error'):
            self._message=result['error']
            if name in {'review_recovery','archive_recovery'}:
                self._extra={**self._extra,'recovery_action':{'error':result['error']}}
        elif name in ('status','reload'):
            if not self.integrationConnected:
                self._update_integration();self._message='Disconnected; no trading polling is active';return
            previous=self._state.get('evaluation')
            if name=='status' and previous and previous.get('profile_revision')==result.get('revision'):
                result={**result,'evaluation':previous}
            self._state=result
            self._capture_auto_reviews()
            if not self._draft or name=='reload':
                self._draft=deepcopy(result['preferences']);self._revision=result['revision'];self._dirty=False
                self._errors={}
                self._trade=deepcopy(result.get('trade_settings',{}).get('settings',{}))
                self._trade_revision=result.get('trade_settings',{}).get('revision','')
                self.draftChanged.emit()
            self._message=result.get('database_error') or 'Connected to stored trading data'
        elif name=='evaluate':
            self._state={**self._state,'evaluation':result};self._message='Stored evidence evaluated; no order action'
        elif name=='save':
            self._draft=deepcopy(result['preferences']);self._revision=result['revision'];self._dirty=False;self.draftChanged.emit()
            self._state={**self._state,'preferences':result['preferences'],'revision':result['revision']}
            self._state.pop('evaluation',None)
            self._message=result['message']
        elif name=='copy_backtest':
            self._errors={name:value for name,value in self._errors.items() if name.startswith('trade_')}
            self._draft=deepcopy(result['preferences']);self._dirty=True;self.draftChanged.emit()
            self._message=result['message']
        elif name=='save_trade_settings':
            self._trade=deepcopy(result['settings']);self._trade_revision=result['revision'];self.draftChanged.emit()
            self._message=result['message']
        elif name in {'candles','events','decisions','schema','database_jobs','launch_database','stop_database','database_log','account','save_account','export_profile','review_recovery','archive_recovery'}:
            self._extra={**self._extra,name:result}
            if name in {'review_recovery','archive_recovery'}:
                self._extra.pop('recovery_action',None)
            if name=='save_account':self._extra['account']={**self._extra.get('account',{}),**result}
            self._message=result.get('message','Inspection completed')
        else:self._message=result.get('message','Runtime control requested')
        if name in ('connect','disconnect'):
            self._update_integration()
        self.changed.emit()
        if pending and self.integrationConnected and not self._closing:
            self._work(*pending)
        elif name in {'runtime','archive_recovery'} and not result.get('error') and self.integrationConnected:self.refresh()

    def shutdown(self):
        if self.review_service:self.review_service.close()
        self._pending_work=None
        self._closing=True;self._log_timer.stop()
        self._poll.stop()
        try:self.service.shutdown()
        except (OSError,ValueError):pass
