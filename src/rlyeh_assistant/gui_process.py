"""One owned worker, cooperative Stop, finite or unlimited batches, no game input in the GUI."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import uuid
from .app_data import data_home, BUILD, progress_text, DEFAULT_DIFFICULTY
from .ipc import StopSignal


class Worker:
    def __init__(self, root):
        self.root=Path(root)
        self.process=None
        self.messages=queue.Queue()
        self.stop_path=None
        self.log_path=None
        self.control_path=None
        self.command_sequence=0
        self.stop_signal=None

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, runs, *, preflight=False, debug=False, difficulty=DEFAULT_DIFFICULTY,
              priority=('special','normal','event','exceed'), blessing='left', event_position='top',
              use_skip_tickets=True, shop_wait=0, resume=False, input_method='AnchoredTouch'):
        if self.running:raise ValueError('이미 실행 중입니다.')
        if runs is not None and (type(runs) is not int or runs<1):raise ValueError('완료할 횟수는 1 이상 또는 무제한이어야 합니다.')
        if input_method not in ('AnchoredTouch', 'SendMessageCursorLease'):
            raise ValueError('invalid_input_method')
        directory=data_home(self.root)/'gui'
        directory.mkdir(parents=True,exist_ok=True)
        identity=f'raa-{time.time_ns()}-{uuid.uuid4().hex[:8]}'
        self.stop_path=directory/f'{identity}.stop'
        self.log_path=directory/f'{identity}.jsonl'
        self.control_path=directory/f'{identity}.control.json'
        self.command_sequence=0
        # Explorer can open the GUI with a system Python that lacks Fast's dependencies.
        python = self.root / 'runtime' / 'python.exe'
        if not python.is_file():
            python = self.root / '.venv' / 'Scripts' / 'python.exe'
        if not python.is_file():
            python = Path(sys.executable)
            if python.name.lower() == 'pythonw.exe':
                python = python.with_name('python.exe')
        args=[str(python),'-u',str(self.root/'fast.py'),'--runs','unlimited' if runs is None else str(runs),'--resume' if resume else '--start',
              '--stop-file',str(self.stop_path),'--parent-pid',str(os.getpid()),
              '--control-file',str(self.control_path),'--shop-wait',str(shop_wait),
              '--input-method',input_method]
        if self.stop_signal:self.stop_signal.close()
        self.stop_signal=StopSignal('Local\\RAA.Stop.'+uuid.uuid4().hex)
        args+=['--stop-signal',self.stop_signal.name]
        if not use_skip_tickets:args.append('--no-skip-tickets')
        args += ['--preflight'] if preflight else ['--execute']
        args += ['--difficulty', difficulty, '--priority', ','.join(priority), '--blessing', blessing, '--event-position', event_position]
        if debug:args.append('--debug')
        env=dict(os.environ,RAA_DATA_DIR=str(data_home(self.root)))
        try:
            self.process=subprocess.Popen(args,cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.PIPE,env=env,
                                          text=True,encoding='utf-8',errors='replace',
                                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except Exception:
            self.stop_signal.close();self.stop_signal=None
            raise
        self._record({'event':'GUI_WORKER_START','pid':self.process.pid,'runs':runs,
                      'preflight':preflight,'python':str(python)})
        threading.Thread(target=self._read,args=(self.process,),daemon=True).start()

    def _record(self, row):
        row={'gui_time':time.time(),**row}
        # Only this GUI instance owns its uniquely named files.
        try:
            with self.log_path.open('a',encoding='utf-8') as f:
                f.write(json.dumps(row,ensure_ascii=False)+'\n')
        except OSError:
            pass
        self.messages.put(row)

    def _read(self, process):
        touch_target=None
        for line in process.stdout:
            try:row=json.loads(line)
            except ValueError:row={'event':'worker_message','message':line.strip()}
            if row.get('event')=='TOUCH_TARGET':
                touch_target=row
                continue
            self._record(row)
        code=process.wait()
        if touch_target and code:
            try:
                from .touch_region import restore_orphan
                if restore_orphan(touch_target,process.pid):
                    self._record({'event':'TOUCH_REGION_RESTORED'})
            except Exception as exc:
                self._record({'event':'worker_message','message':f'게임 창 영역 복원 확인 필요 · {exc}'})
        process.stdout.close()
        try:
            if process.stdin:process.stdin.close()
        except (OSError,ValueError):pass
        if self.stop_signal:self.stop_signal.close();self.stop_signal=None
        self._record({'event':'GUI_WORKER_EXIT','exit_code':code})

    def _send(self,row):
        try:
            self.process.stdin.write(json.dumps(row)+'\n');self.process.stdin.flush()
            return True
        except (OSError,ValueError,AttributeError):return False

    def stop(self):
        if not self.running:return
        delivered=False
        try:
            if self.stop_signal:self.stop_signal.set();delivered=True
        except RuntimeError:pass
        if not delivered:delivered=self._send({'action':'stop'})
        if not delivered:
            try:self.stop_path.write_text('Stop',encoding='utf-8');delivered=True
            except OSError:pass
        self._record({'event':'GUI_STOP_REQUEST' if delivered else 'CONTROL_ERROR',
                      'message':None if delivered else '중단 요청 전달 실패 · F8로 중단하세요.'})
        return delivered

    def set_paused(self,paused,options=None):
        if not self.running:return False
        self.command_sequence+=1
        row={'sequence':self.command_sequence,'action':'pause' if paused else 'resume'}
        if options is not None:row['options']=options
        delivered=self._send(row)
        if not delivered:
            try:
                temporary=self.control_path.with_suffix('.tmp')
                temporary.write_text(json.dumps(row),encoding='utf-8');temporary.replace(self.control_path)
                delivered=True
            except OSError:pass
        self._record({'event':'GUI_CONTROL_REQUEST',**row} if delivered else
                     {'event':'CONTROL_ERROR','message':'일시정지/재개 요청을 전달하지 못했습니다. 중단 버튼 또는 F8을 사용하세요.'})
        return delivered


def reason_text(reason):
    messages={
        'touch_runtime':'터치 호환 모듈을 확인할 수 없습니다. ZIP 전체를 새 폴더에 다시 풀거나 기존 입력 방식을 선택하세요.',
        'cursor_inside_game':'커서를 게임 창 밖에 둔 뒤 다시 시작하세요.',
        'touch_requires_background':'터치 입력은 게임을 배경에 둡니다. GUI나 다른 창을 활성화한 뒤 다시 실행하세요.',
        'unsupported_window':'창 준비를 완료하지 못했습니다. 게임이 응답하는지 확인한 뒤 재개하세요.',
        'window_maximized':'게임을 창 모드로 바꾼 뒤 시작을 누르세요.',
        'window_resize_failed':'게임 창 크기를 조정하지 못했습니다. 창 모드인지 확인하세요.',
        'window_resize_unconfirmed':'게임 창 크기가 목표값으로 적용되지 않았습니다. 창 모드인지 확인하세요.',
        'expected_one_game_window':'실행 중인 게임 창이 정확히 하나인지 확인하세요.',
        'another_assistant_is_running':'다른 실행기가 동작 중입니다.',
        'korean_patch':'한국어 패치의 설치·활성 상태를 확인하세요.',
        'korean_runtime':'한국어 패치 초기화가 끝나지 않았습니다.',
        'fresh_start_requires_theme':'아포칼립스 테마 선택 또는 시작 화면에서 실행하세요.',
        'blocked_screen':'팝업이 열려 있습니다. 내용을 직접 확인하세요.',
        'next_state_timeout':'화면을 확인할 수 없어 멈췄습니다. 추가 클릭은 하지 않습니다.',
        'pre_click_state_changed':'클릭 직전에 화면이 바뀌어 취소했습니다.',
        'tickets_exhausted':'스킵 티켓이 없습니다. 스킵 사용을 끄고 재개하면 일반 전투로 이어갑니다.',
        'skip_button_unrecognized':'스킵 버튼이나 티켓 아이콘이 보이지 않습니다. 화면을 확인하거나 스킵을 꺼 주세요.',
        'ticket_count_unreadable':'티켓 수량을 읽지 못했습니다. 스킵을 끄거나 화면을 확인한 뒤 재개하세요.',
        'setup_not_reviewed':'출격 버튼 또는 자동 전투·배속을 확인한 뒤 재개하세요.',
        'difficulty_locked':'선택한 난이도가 잠겨 있습니다. 난이도를 변경하고 재개하세요.',
        'difficulty_unreadable':'해방 여부를 확인하지 못했습니다. 열려 있는 난이도를 직접 지정하고 재개하세요.',
        'event_selection_mismatch':'선택한 항목이나 비용이 달라 확정하지 않았습니다. 게임에서 선택지를 확인하세요.',
        'event_cost_currency_unrecognized':'비용의 종류를 확인할 수 없습니다. 게임에서 직접 확인하세요.',
        'exceed_cards_unreadable':'익시드 카드 3장을 확인하지 못했습니다. 카드 표시 후 재개하세요.',
        'pre_click_target_changed':'입력 직전에 대상이 바뀌어 취소했습니다. 화면을 확인한 뒤 재개하세요.',
        'returned_without_result':'결과를 확인하지 못하고 테마로 돌아와 반복을 종료했습니다. 이번 판은 집계하지 않았습니다.',
        'unexpected_after_result':'결과 이후 테마 복귀를 확인하지 못해 반복을 종료했습니다.',
        'unexpected_transition':'예상 밖의 화면으로 이동해 반복을 종료했습니다. 현재 화면과 완료 횟수를 확인하세요.',
        'difficulty_locked_or_unrecognized':'선택한 난이도가 잠겨 있거나 읽히지 않습니다. 난이도를 변경하고 재개하세요.',
        'selected_theme_not_visible':'현재 선택된 테마 카드가 화면 안에 보이도록 옮겨 주세요.',
        'selected_theme_ambiguous':'현재 선택된 테마의 강조 테두리를 확인할 수 없습니다.',
        'starter_attack_unrecognized':'시작 은총의 공격 강화 항목을 확인할 수 없습니다.',
        'cursor_interference':'입력 중 커서가 움직여 멈췄습니다.',
        'resume_requires_active_run':'현재 판의 지도·숍·전투·보상 또는 이어하기 화면에서 실행하세요.',
        'resume_crossed_run_boundary':'수동 조작으로 판이 끝났거나 나간 상태입니다. 완료를 임의 집계하지 않습니다.',
    }
    messages.update({
        'manual':'사용자 요청', 'game_foreground':'게임 직접 조작 중 · 다른 창에서 재개하세요.',
        'shop_interaction':'숍 직접 조작 중 · 마친 뒤 재개하세요.',
        'window_changed':'창이 변경됐습니다. 재개하면 크기를 맞추고 이어갑니다.',
        'window_minimized':'게임 창이 최소화됐습니다. 재개하면 자동 복원합니다.',
        'window_restore_failed':'게임 창 복원에 실패했습니다. 게임 응답을 확인한 뒤 재개하세요.',
        'capture_':'화면을 가져오지 못했습니다. 게임 상태를 확인한 뒤 재개하세요.',
        'native_job_':'화면 연결이 응답하지 않습니다. 게임 상태를 확인한 뒤 재개하세요.',
        'event_cost_currency_unrecognized':'선택지의 비용 통화를 확인하지 못했습니다. 직접 처리한 뒤 재개하세요.',
        'depart_unavailable':'출격 버튼이 비활성입니다. 게임에서 편성을 확인한 뒤 재개하세요.',
        'battle_setting_unconfirmed':'자동 전투/배속 적용을 확인하지 못했습니다. 게임에서 설정한 뒤 재개하세요.',
        'no_fast_action:DateChanged':'날짜가 변경되어 멈췄습니다. 게임에서 날짜 변경 안내를 확인한 뒤 아포칼립스 화면에서 재개하세요.',
        'no_fast_action':'아포칼립스 시작·지도·전투·보상 화면으로 이동한 뒤 재개하세요.',
        'startup_screen_unrecognized':'아포칼립스 시작·지도·전투·보상 화면으로 이동한 뒤 재개하세요.',
        'no_progress':'화면의 진행이 확인되지 않습니다. 게임 상태를 확인한 뒤 재개하세요.',
        'window_lost':'게임 창이 닫혔습니다. 다시 실행한 뒤 시작을 누르세요.',
        'user_data_unwritable':'기록/설정을 저장할 사용자 폴더를 사용할 수 없습니다.',
        'unrecognized_route_node':'다음 경로 아이콘을 확인하지 못했습니다. 지도 화면을 확인한 뒤 재개하세요.',
        'ambiguous_available_cells':'이동 가능한 경로 칸을 특정하지 못했습니다. 지도 화면을 확인한 뒤 재개하세요.',
        'unrecognized_map_side_panel':'알 수 없는 오른쪽 안내 패널이 열려 있어 멈췄습니다. 화면을 확인한 뒤 재개하세요.',
        'event_choices_unrecognized':'이벤트 선택지를 확인하지 못했습니다. 직접 선택한 뒤 재개하세요.',
        'event_selection_not_confirmed':'선택된 이벤트 항목을 확인하지 못했습니다. 화면을 확인한 뒤 재개하세요.',
        'unrecognized_event_choices':'새로운 형식의 이벤트 선택지가 있어 멈췄습니다. 직접 선택한 뒤 재개하세요.',
        'unrecognized_exceed_effect':'익시드 강화 선택지를 확인하지 못했습니다. 직접 선택한 뒤 재개하세요.',
        'resume_state_unrecognized':'현재 화면을 인식하지 못해 재개할 수 없습니다. 아포칼립스 화면을 확인한 뒤 다시 재개하세요.',
        'unsupported_aspect_ratio':'게임 창 비율이 지원 범위를 벗어났습니다. 창 모드 크기를 확인한 뒤 다시 시작하세요.',
        'recognition_timeout':'화면 인식 응답이 지연되어 멈췄습니다. 게임 상태를 확인한 뒤 재개하세요.',
        'empty_capture':'게임 화면을 비어 있는 상태로 받았습니다. 게임 창이 정상 표시되는지 확인한 뒤 재개하세요.',
    })
    messages['battle_defeat']='전투 패배 · 완료 횟수에 포함하지 않고 종료했습니다.'
    return next((text for prefix,text in messages.items() if reason.startswith(prefix)),'진행 조건을 확인하지 못했습니다. 현재 화면을 확인한 뒤 재개하세요. 상세 원인: '+reason)


def status_text(row):
    event=row.get('event')
    if event=='WINDOW_RESIZED':return f"게임 창 크기 조정 완료 · {row['after'][0]}×{row['after'][1]}"
    if event=='WORKER_READY':return '실행기 준비 · '+row['build']
    if event=='PREPARING':return '현재 화면 확인 중 · 일시정지/중단 사용 가능'
    if event=='OPTIONS_APPLIED':return '변경한 설정 적용 완료 · 남은 완료 목표 유지'
    if event=='CONTROL_ERROR':return row['message']
    if event=='NAVIGATION_RETRY':return '화면 이동 재시도 · '+state_text(row['state'])
    if event=='BATTLE_SETTING':return '전투 설정 자동 조정 · '+{'auto':'AUTO','speed':'배속'}.get(row['setting'],row['setting'])
    if event=='PREFLIGHT' and row.get('preparation_required'):return '화면 검사 보류 · 시작할 때 창을 조정한 뒤 화면과 선택 옵션을 확인합니다.'
    if event=='PREFLIGHT' and row.get('warning'):return '선택 확인 보류 · '+reason_text(row['warning'])
    if event=='PREFLIGHT':
        return '사전 검사 통과' if row.get('passed') else '시작 불가: '+reason_text(row.get('reason',''))
    if event=='RUN_START':return f"{row['run_index']}번째 판 진행 중"
    if event=='decision':return f"{row.get('run_index',1)}번째 판 · {state_text(row.get('state',''))}"
    if event in ('STOP','BATCH_STOP'):return '안전 중단: '+reason_text(row.get('reason',''))
    if event=='BATCH_COMPLETE':return progress_text(row['completed'],row['requested'])
    if event=='GUI_STOP_REQUEST':return '중단 요청 중 · 입력 해제와 종료 확인 대기'
    if event=='GUI_CONTROL_REQUEST':return '일시정지 요청 · 진행 중인 입력의 결과 확인 대기' if row['action']=='pause' else '재개 요청 · 현재 화면 확인 중'
    if event=='PAUSED' and row.get('reason')=='game_foreground':return '게임이 전경이어서 일시정지 · 다른 창을 활성화한 뒤 설정한 단축키/재개를 누르세요.'
    if event=='PAUSED':return ('재개 대기 · 커서를 게임 창 밖으로 옮긴 뒤 다시 재개하세요.' if row.get('reason')=='cursor_inside_game'
                               else '일시정지 · '+reason_text(row.get('reason','manual'))+' · 화면 확인 후 재개하세요.')
    if event=='RESUMING':return '재개 검사 중 · 알 수 없는 화면에서는 중단합니다.'
    if event=='RESUMED':return '재개 · '+state_text(row['state'])
    if event=='SHOP_ARRIVED':return f"숍 도착 · {row['seconds']}초 동안 대기합니다."
    if event=='SHOP_WAIT':return f"숍 대기 · {row['remaining']}초 후 자동 진행 · 게임으로 전환하면 계속 대기"
    return None


STATE_NAMES=dict(zip(
    'ThemeTop ThemeSelect ThemeTopResume DifficultySelect StarterRelicSelect BomSelect DeckSelect RouteMap NormalBattleDetail BattleAuto BattleVictory BattleDefeat RelicReward PostBattleRelic LootReward EventDetail EventChoices EventChoiceSelected EventNext RestDetail RestChoices RestCoins RestCoinsSelected RestFormationSelected RestElderSelected ShopDetail RogueShop LegionDetail BossDetail FinalBossDetail SpecialBattleDetail ExceedDetail ExceedEnhancement ExceedRewardNotice StageIntro RunResult ChallengeLevelUp RelicAcquired BlessingUpgradeResult'.split(),
    '테마시작 테마선택 이어하기 난이도선택 시작은총 사신확인 팀편성 경로선택 일반전투 전투중 전투승리 전투패배 은총선택 은총선택 보상수령 이벤트진입 이벤트선택 이벤트확정 대화진행 회복진입 회복선택 코인선택 코인확정 편성확정 회복확정 숍진입 숍 군단전투 보스전투 최종보스 스페셜전투 익시드전투 익시드강화 익시드보상 층진입 판결과 레벨상승 은총획득 은총강화'.split()))
def state_text(name):return STATE_NAMES.get(name,'화면 확인')
