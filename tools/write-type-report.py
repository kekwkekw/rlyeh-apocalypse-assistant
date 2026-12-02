"""Publish selected metadata signatures, never DLLs or runtime/account values."""
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
data = json.loads((root/'local/interop-types.json').read_text(encoding='utf-8-sig'))
selected = {
'Rog.ViewController.RogueStateController': ['m_theme','m_playContext','m_starterRelicId','m_runSummary','OnThemeSelect','OnStartClick','OnStarterRelicSelect','OpenThemeTopPage','OpenDifficultySelectPage','OpenStarterRelicSelectPage','OpenBomSelectPage','OpenDeckPage','StartGameAsync','ResumeGameAsync'],
'Rog.ViewController.RogueGameStateController': ['m_engine','m_coordinator','m_header','m_footer','ActLoadingStart','ActLateResume'],
'Rog.ViewController.RogueGameSystem': ['GameSetting','SetGameSetting'],
'Rog.ViewController.RogueGameStateCoordinator': ['m_engine','m_playContext','m_mapView','m_cellSelectRequest','m_stageIndex','m_storyPage','OnCellClick','OnCellDecideClick','OnUserActionRequestAsync','OpenCellInfo'],
'Rog.Domain.RogueGame.RogueEngine': ['PlayContext','PhaseType','IsStarted','OnUserActionRequestAsObservable'],
'Rog.Domain.RogueGame.RoguePhaseType': [],
'Rog.Domain.RoguePlayContext': ['PlayState','Theme','Stage','Map','CurrentCell','OracleInventory','RelicInventory','ArtifactInventory','Shop','Deck','GoldWalletModel'],
'Rog.Domain.RoguePlayState': ['PhaseId','StageIndex','CellId','Route','WaitReEnter','PossRelics','PossArtifacts','OracleLevel','OracleEffects','MapData','Gold'],
'Rog.UserData2.RogueState': ['RunSummary','m_themes','GetThemeData'],
'Rog.Domain.RogueRunSummaryModel': ['ThemeId','StageNo','Difficulty','NeedRetire'],
'Rog.Domain.RogueMapModel': ['Cells','ColumnCount','GetCell'],
'Rog.Domain.RogueCellModel': ['ID','InfoId','RowIndex','ColumnIndex','Type','Info','_Connections_k__BackingField'],
'Rog.Domain.RogueCellType': [],
'Rog.Domain.RogueStageModel': ['Index','No','Name','VanguardMax','RearguardMax'],
'Rog.Domain.RogueThemeModel': ['Id','Name','Stages','StarterRelics','IsPlaying','GetRunSummary','IsUnlocked'],
'Rog.Domain.RogueRelicModel': ['Id','UniqueId','Level','Name','AbilityText','AbilityId','Rarity','Category','IconKeysData'],
'Rog.Domain.RogueOracleCardModel': ['Id','Effects'],
'Rog.Domain.RogueGame.RogueNextCellSelectRequest': ['SelectableCells','IsReEnter'],
'Rog.Domain.RogueGame.RogueOracleCardSelectRequest': ['Cards','SelectableCount','BeforeLevel','AfterLevel'],
'Rog.Domain.RogueGame.RogueRewardRelicSelectRequest': ['Relics','SelectableCount'],
'Rog.Domain.RogueGame.RogueShopRequest': ['Shop','m_shop','_Shop_k__BackingField'],
'Rog.Domain.RogueShopModel': ['Slots','Name','ResourceId'],
'Rog.Domain.RogueShopSlotModel': ['Type','Price','Stock','Item','Name','IsMaxPossess'],
'Rog.Domain.RogueShopSlotType': [],
'Rog.View.RogueThemeSelectPage': ['m_onDecideAction','Setup','OnContentClick'],
'Rog.View.RogueThemeTopPage': ['m_startButton','m_resumeButton','m_retireButton','m_onStartAction','m_model','Model','Setup','OnStartClick'],
'Rog.View.RogueRelicSelectPage': ['Setup','SetupForStarterRelic','m_inputLockBinding','m_inputLockEndOffset'],
'Rog.View.RogueOracleCardSelectPage': ['Setup','OnDecide','OnDecideClick'],
'Rog.View.RogueMapCellView': ['Model','OnClick','m_model','OnClickAction','CurrentMode'],
}
lines=['# Rogue interop 확인 서명', '',
'조사일: 2026-11-13 KST. 생성 interop를 Mono.Cecil로 읽었으며 게임 코드를 실행하지 않았다.', '',
f'- Assembly: `{data["assembly"]}`', f'- SHA-256: `{data["sha256"]}`',
f'- 키워드 검색 결과: {data["count"]}개 타입(컴파일러 생성 타입과 일반 Event/Node도 포함).',
'- 전체 원자료는 Git 제외 `local/interop-types.json`; 공통 UI 상속은 `local/core-ui-types.json`.',
'- 아래는 **정확한 메타데이터 서명**이다. `m_*`도 생성 interop에서는 property로 노출된다. 원본 네이티브 필드 offset을 의미하지 않는다.',
'- 메서드 존재/인자/반환형은 확인했다. 네이티브 호출 그래프, 실제 인스턴스 수명, getter 부작용 없음은 확인하지 않았다.',
'- 관측 후보와 UI callback의 구분을 위한 조사이며, 아래 메서드를 PoC에서 호출하지 않는다.', '',
'## 공통 UI 상속', '',
'`WindowCreatePage : WindowPage : UnityEngine.MonoBehaviour`', '',
'`WindowStateController : WindowController`', '',
'`RogueGameSystem : Singleton<RogueGameSystem>`은 GameSetting만 노출한다. 실행 엔진의 전역 접근점이라고 단정하면 안 된다.', '']
by_name={t['name']:t for t in data['types']}
for name, members in selected.items():
    t=by_name[name]
    lines += [f'## {name}', '', f'Base: `{t["base"]}`', '']
    if t['enum']:
        lines += ['```text']+[f'{f["signature"]} = {f["constant"]}' for f in t['fields'] if f['constant'] is not None]+['```','']
        continue
    signatures=[]
    for s in t['properties']+t['methods']:
        member=s.split('::')[-1].split('(')[0]
        if member in members:
            signatures.append(s)
    lines += ['```text']+signatures+['```',''] if signatures else ['선택한 이름의 직접 선언 멤버 없음. 아래 base와 전체 원자료를 참조한다.','']
lines += ['## 해석의 한계', '',
'- `RogueCellType`은 Battle/EliteBattle/BossBattle/Event/Shop/Rest/Bonus/RelicTransform/LegionBattle/ExceedBattle을 구분한다.',
'- `RoguePhaseType`에는 Battle/Shop 개별 값이 없다. PhaseType 하나만으로 UI 상태를 완전히 판별할 수 없으며, 셀 종류와 현재 user-action request를 함께 조사해야 한다.',
'- 은총 선택 UI와 `OnStarterRelicSelect(RogueRelicModel)`의 대응은 화면 순서와 서명에 근거한 강한 추정이다. 콜백 실행을 계측한 사실은 아니다.',
'- `OracleCard`와 `Relic`는 별개 타입이다. Blessing이라는 임의의 한 데이터 구조로 합치지 않는다.',
'- `StageIndex/Stage.No`는 진행 관측 후보이다. 화면상의 층/스테이지 번호와 0/1 기반 대응은 run 실기에서 확인해야 한다.',
'- `RoguePlayState` 일부 값은 `ObscuredInt`이다. 메모리 쓰기/우회/변조 없이 공식 getter만 관측 후보로 검토한다.',
'- 서버 세션, resolver, Buy/Reward 계열 변경 메서드는 실행 대상에서 제외한다. 패킷/URL/인증 데이터는 수집하지 않았다.', '']
(root/'docs/ROGUE_TYPES.md').write_text('\n'.join(lines),encoding='utf-8')
print(f'Wrote {len(selected)} selected type entries')
