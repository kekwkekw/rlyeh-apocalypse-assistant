"""Read-only collision audit and explicitly reviewed local holdouts. No input."""
import json,sys
from pathlib import Path
import cv2,numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src'))
from rlyeh_assistant.controller import Controller,initialize
from offline_support import Guard, Controller
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.policy import FastPolicy
guard=Guard();initialize(root);ctrl=Controller()
manifest=json.loads((root/'fixtures-private/manifest.json').read_text());profile=json.loads((root/'fixtures-private/profile.json').read_text())
recog=Recognizer(root,ctrl,guard,profile);rows=[]
cases=[(s['source'],'BLOCKED' if s.get('blocked') else s.get('canonical',name),'source_collision') for name,s in manifest['states'].items()]
holdouts=[('starter-current-FramePool-0.png','StarterRelicSelect'),('open-apocalypse-after.png','ThemeTopResume'),('apply-formation-after.png','DeckSelect'),('fast-1794515483950847400-STOP.png','NormalBattleDetail'),('restore-elder-after.png','RestElderSelected'),('dismiss-loot-after.png','RelicReward'),('legion-progress-FramePool-0.png','BattleAuto')]
holdouts.append(('fast-1794516952405110300-STOP.png','DifficultySelect'))
holdouts.append(('fast-1794548886922878900-r1-STOP.png','RestChoices'))
holdouts.append(('fast-1794550429704360400-r1-STOP.png','WagerChoices'))
holdouts.append(('fast-1794553891919145400-r1-STOP.png','BlessingUpgradeResult'))
holdouts.extend([('continuation-FramePool-0.png','ThemeTop'),('blocked-help-after.png','BLOCKED'),('unregistered-mission-after.png','UNKNOWN')])
holdouts.extend((f'theme{i}-top-FramePool-0.png','ThemeTop') for i in range(1,5))
holdouts.append(('zeus-top-FramePool-0.png','ThemeTop'))
holdouts.append(('wait-1794831006058135700-PostBattleRelic.png','StageIntro'))
holdouts.extend([
    ('fast-1794811704786886200-r1-3-StarterRelicSelect.png','StarterRelicSelect'),
    ('fast-1794812026053506100-r1-STOP.png','RelicAcquired'),
    ('fast-1794810197493955600-r1-STOP.png','SpecialBattleDetail'),
    ('fast-1794812103008469800-r1-STOP.png','RepairOffer'),
])
cases.extend((f,s,'reviewed_holdout') for f,s in holdouts)
cases.extend([
    ('fast-1794835768552102000-r1-25-EventChoices.png','RestChoices','other_theme_rest'),
    ('fast-1794835768552102000-r1-26-EventChoiceSelected.png','RestFormationSelected','other_theme_rest'),
])
generic_choices = {'CatGift','CatCoinGift','CatCoinGift500','BlessingUpgradeEvent','WagerChoices','ElderOffer','RepairOffer'}
generic_selected = {'WagerRefused','ElderOfferDeclined','RepairOfferSelected'}
for filename,expected,kind in cases:
    if expected in generic_choices:expected='EventChoices'
    if expected in generic_selected:expected='EventChoiceSelected'
    img=cv2.imread(str(root/'local/captures'/filename))
    if img is None:raise FileNotFoundError(filename)
    recog.event_context = None  # Each capture is independent, not a gameplay sequence.
    actual=recog.recognize(img,profile['reference_size']).state
    row=dict(source=filename,kind=kind,expected=expected,actual=actual,passed=actual==expected)
    rows.append(row);print(json.dumps(row),flush=True)
base=cv2.imread(str(root/'local/captures/select-first-battle-after.png'))
for name,img in [('black',np.zeros_like(base)),('dim_dialog',(base*.45).astype(np.uint8))]:
    actual=recog.recognize(img,profile['reference_size']).state
    rows.append(dict(source=name,kind='negative',expected='UNKNOWN',actual=actual,passed=actual=='UNKNOWN'))
(root/'local/fast-fixture-audit.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
print('PASS' if all(r['passed'] for r in rows) else 'FAIL',len(rows),flush=True)
raise SystemExit(0 if all(r['passed'] for r in rows) else 1)
