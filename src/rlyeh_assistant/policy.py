"""Fast decisions over reviewed UI states, separate from recognition and input."""
from dataclasses import dataclass
import cv2
import numpy as np
from .events import EventChoice, scroll_needed

NAVIGATION = ('RouteMap','NormalBattleDetail','EventDetail','ShopDetail','RestDetail','LegionDetail','BossDetail','FinalBossDetail','SpecialBattleDetail','ExceedDetail','StageIntro')

@dataclass(frozen=True)
class Action:
    point: tuple[int, int] | None
    targets: tuple[str, ...]
    timeout: float = 18
    drag_to: tuple[int, int] | None = None
    event: EventChoice | None = None
    adjustment: str | None = None
    difficulty: str | None = None
    locked: tuple[str, ...] = ()

def available_cells(image):
    # A side panel must never fall through to map clicks when its type is unknown.
    if image[158:178, 925:1260].mean() < 65:
        raise RuntimeError('unrecognized_map_side_panel')
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([80,100,180]), np.array([115,255,255]))
    mask[:80] = 0; mask[600:] = 0; mask[:,:180] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9,9),np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    cells = []
    for x,y,w,h,area in stats[1:count]:
        if 110 <= w <= 240 and 105 <= h <= 195 and area >= 6500:
            cells.append((int(x+w/2),int(y+h/2)))
    if not 1 <= len(cells) <= 4:
        raise RuntimeError('ambiguous_available_cells')
    return sorted(cells,key=lambda p:(p[1],p[0]))

def choice_rows(image):
    edges=cv2.Canny(image[300:585,280:1010],50,100)
    contours,_=cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    rows=[]
    for x,y,w,h in map(cv2.boundingRect,contours):
        if w>580 and 35<h<105:
            center=300+y+h//2
            if all(abs(center-r)>20 for r in rows):rows.append(center)
    return sorted(rows)

class FastPolicy:
    def __init__(self,allow_start=False, strategy=None, use_skip_tickets=True):
        self.allow_start=allow_start
        self.strategy = strategy
        self.event_layout = None
        self.pending_choice = None
        self.use_skip_tickets = use_skip_tickets

    def delivered(self, state, action):
        self.pending_choice = action.event if state == 'EventChoices' else None

    def choose(self, state, image):
        navigation = NAVIGATION
        if state == 'StageIntro':
            return Action((640,415),navigation[:-1],30)
        if state == 'ThemeTopResume':
            return Action((1138,568),('StarterRelicSelect',)+navigation,45)
        if state == 'ThemeTop' and self.allow_start:
            return Action((1138,568),('DifficultySelect',))
        if state == 'ThemeSelect' and self.allow_start:
            point = self.strategy.selected_theme_point(image) if self.strategy else (213,510)
            return Action(point,('ThemeTop','ThemeTopResume'))
        if state == 'DifficultySelect' and self.allow_start:
            if self.strategy is None:
                raise RuntimeError('difficulty_strategy_required')
            point, name, locked = self.strategy.difficulty_choice(image)
            return Action(point, ('StarterRelicSelect',), 45, difficulty=name, locked=locked)
        if state == 'StarterRelicSelect':
            point = self.strategy.starter_point(image) if self.strategy else (411,340)
            return Action(point,('BomSelect',))
        if state == 'BomSelect':
            return Action((1156,601),('DeckSelect',))
        if state == 'DeckSelect':
            return Action((1169,620),navigation+('EventNext',),45)
        if state == 'RouteMap':
            cells = available_cells(image)
            point = self.strategy.route_point(image,cells) if self.strategy else cells[0]
            return Action(point,navigation[1:])
        if state == 'NormalBattleDetail':
            if not self.use_skip_tickets:
                return Action((1008,567),('BattleAuto',),45)
            return Action((1180,552),('RelicReward','PostBattleRelic','LootReward','RouteMap','StageIntro'))
        if state == 'LootReward':
            return Action((640,520),('RelicReward','PostBattleRelic','RunResult')+navigation)
        if state in ('RelicReward','PostBattleRelic'):
            position = self.strategy.blessing if self.strategy else 'left'
            return Action(({'left':410,'middle':640,'right':870}[position],335),navigation+('ExceedRewardNotice','BlessingUpgradeResult','RelicAcquired','RunResult'),45)
        if state == 'ExceedRewardNotice':
            return Action((1152,553),('ExceedEnhancement',),30)
        if state == 'ExceedEnhancement':
            if self.strategy is None:
                raise RuntimeError('exceed_strategy_required')
            return Action(self.strategy.exceed_point(image),navigation,30)
        event_targets = ('EventChoices','EventChoiceSelected','EventNext','RelicAcquired',
                         'BlessingUpgradeResult','LootReward','RelicReward','BattleAuto') + navigation
        if state == 'EventDetail':
            return Action((1179,554),event_targets,30)
        if state == 'EventChoices':
            if self.event_layout is None:
                raise RuntimeError('event_layout_required')
            position = self.strategy.event_position if self.strategy else 'top'
            if scroll_needed(image,position):
                start,end = ((800,550),(800,330)) if position == 'bottom' else ((800,330),(800,550))
                return Action(start,('EventChoices',),drag_to=end)
            choice = EventChoice.read(image, self.event_layout, position, False)
            return Action((640, choice.y), event_targets, 30, event=choice)
        if state == 'EventChoiceSelected':
            if self.event_layout is None:
                raise RuntimeError('event_layout_required')
            position = self.strategy.event_position if self.strategy else 'top'
            choice = EventChoice.read(image, self.event_layout, position, True)
            if self.pending_choice is not None and not self.pending_choice.matches(choice):
                raise RuntimeError('event_selection_mismatch')
            return Action((1152, 553), event_targets, 30, event=choice)
        if state in ('BlessingUpgradeResult','RelicAcquired'):
            return Action((1152,553),event_targets,30)
        if state == 'ShopDetail':
            return Action((1179,554),('RogueShop',))
        if state == 'RogueShop':
            return Action((1154,586),navigation,45)
        if state == 'RestDetail':
            return Action((1179,554),('EventNext','RestChoices'),30)
        if state == 'EventNext':
            # A known Next button does not authorize an unknown event choice.
            if choice_rows(image):
                raise RuntimeError('unrecognized_event_choices')
            return Action((1152,553),event_targets+('RestChoices',),30)
        if state == 'RestChoices':
            if self.strategy is not None:
                hsv = cv2.cvtColor(image[340:373,420:690],cv2.COLOR_BGR2HSV)
                green = cv2.inRange(hsv,np.array([45,150,150]),np.array([80,255,255]))
                if cv2.countNonZero(green) > 100:
                    return Action((640,357),('RestFormationSelected',))
                return Action((800,550),('RestCoins',),drag_to=(800,340))
            return Action((647,530),('RestElderSelected',))
        if state == 'RestFormationSelected':
            return Action((1152,553),('DeckSelect',),30)
        if state == 'RestCoins':
            return Action((640,542),('RestCoinsSelected',))
        if state == 'RestCoinsSelected':
            return Action((1152,553),('EventNext',)+navigation)
        if state == 'RestElderSelected':
            return Action((1152,553),('EventNext',)+navigation)
        if state in ('LegionDetail','BossDetail','FinalBossDetail','SpecialBattleDetail','ExceedDetail'):
            return Action((1008,567),('BattleAuto',),45)
        if state == 'BattleAuto':
            return Action(None,('BattleVictory','BattleDefeat'),240)
        if state == 'BattleDefeat':
            raise RuntimeError('battle_defeat')
        if state == 'BattleVictory':
            return Action((1038,591),('LootReward','RelicReward','PostBattleRelic','RunResult','ChallengeLevelUp','ExceedRewardNotice')+navigation,45)
        if state == 'RunResult':
            return Action((998,591),('ThemeTop','ThemeSelect','ChallengeLevelUp'),45)
        if state == 'ChallengeLevelUp':
            return Action((640,520),('RunResult','ThemeTop','ThemeSelect'),45)
        raise RuntimeError('no_fast_action:'+state)
