"""Bounded Fast execution. Unknown conditions stop the entire batch."""
import json
import time
import itertools
from dataclasses import replace
import cv2
from .controller import save_image, TouchRequiresBackground
from .policy import FastPolicy, available_cells, Action, NAVIGATION
from .recognizer import point_to_client
from .session_control import validate_resume, user_at_game, cursor_in_game
from .window import check_identity, info, fit_game_client
from .app_data import diagnostic_home
from .progress import RunProgress
from .vision import normalize
from .strategy import Strategy


class InputCancelled(RuntimeError):
    """Raised exclusively before a DOWN has been submitted."""


class RetryNavigation(RuntimeError):
    pass


class Reobserve(RuntimeError):
    pass


class FastRunner:
    def __init__(self, root, controller, recognizer, guard, profile, log,
                 *, execute=False, debug=False, allow_start=False, screen_checks=None, strategy=None,
                 use_skip_tickets=True, control=None, shop_wait=0):
        self.root, self.ctrl, self.recog = root, controller, recognizer
        self.guard, self.profile, self.log = guard, profile, log
        self.execute, self.debug = execute, debug
        self.policy = FastPolicy(allow_start=allow_start, strategy=strategy, use_skip_tickets=use_skip_tickets)
        self.policy.event_layout = recognizer.events
        self.pending = root / 'local/fast-pending.json'
        self.screen_checks = screen_checks
        self.control, self.shop_wait = control, shop_wait
        self.controls_enabled = False
        self.shop_waited = False
        self.battle_adjustments={}
        self.battle_settings_ready=False
        self.retry_navigation=False
        self.theme_select_retries=0
        self.event_retries=0
        self.read_retries = 0

    def clear_pending(self):
        try:
            self.pending.unlink(missing_ok=True)
        except OSError:
            pass  # Diagnostic state never owns permission to start.

    def recover(self, reason, state):
        if not self.execute or not self.control or self.control.path is None:
            raise RuntimeError(reason)
        self.ctrl.inactive()
        self.control.pause(reason)
        return self.manual_pause(state)

    def touch_foreground(self):
        if self.ctrl.input_method != 'AnchoredTouch':
            return False
        try:
            return check_identity(self.ctrl.window)['foreground']==self.ctrl.window['hwnd']
        except RuntimeError as exc:
            if str(exc).startswith(('window_changed:client','window_minimized')):
                return False
            raise

    def pause_for_game_foreground(self):
        if not self.touch_foreground():
            return
        if self.control is None or self.control.path is None:
            raise RuntimeError('touch_requires_background')
        self.control.pause('game_foreground')

    def apply_options(self):
        options=self.control.take_options()
        if not options:return
        strategy=Strategy(self.root,options['difficulty'],options['priority'],options['blessing'],options['event_position'])
        skip=bool(options['use_skip_tickets']);wait=int(options['shop_wait'])
        if wait not in (0,10,20,30,40,50,60):raise RuntimeError('invalid_strategy')
        self.policy.strategy=strategy;self.policy.use_skip_tickets=skip
        self.shop_wait=wait
        if self.screen_checks:self.screen_checks.use_skip_tickets=skip
        self.log('OPTIONS_APPLIED',**options)

    def manual_pause(self, previous):
        self.ctrl.inactive()
        while True:
            self.log('PAUSED',reason=self.control.reason,state=previous)
            with self.guard.suspend_deadline():
                while self.control.poll():
                    self.guard.check();time.sleep(.1)
            self.log('RESUMING',previous=previous)
            try:
                self.apply_options()
                if 'hwnd' in self.ctrl.window:
                    before=list(self.ctrl.window['client'])
                    current,changed=fit_game_client(self.ctrl.window,check=self.guard.check)
                    self.ctrl.window.update(current)
                    if changed:self.log('WINDOW_RESIZED',before=before,after=current['client'])
                if self.touch_foreground():raise RuntimeError('game_foreground')
                if self.ctrl.input_method=='SendMessageCursorLease' and cursor_in_game(self.ctrl.window):
                    raise RuntimeError('cursor_inside_game')
                state,image=self.stable(time.monotonic()+15,recoverable=False)
                validate_resume(previous,state)
            except (RuntimeError,ValueError,KeyError) as exc:
                self.control.pause(str(exc));continue
            self.battle_adjustments={}
            self.battle_settings_ready=False
            self.theme_select_retries=0
            self.event_retries=0
            self.progress_time = time.monotonic()
            self.log('RESUMED',state=state)
            return state,image

    def wait_at_shop(self, image):
        self.shop_waited = True
        self.ctrl.inactive()
        self.log('SHOP_ARRIVED', seconds=self.shop_wait)
        started = time.monotonic()
        last_remaining = None
        mismatch_since = None
        with self.guard.suspend_deadline():
            while True:
                self.guard.check()
                if self.control.poll():
                    break
                current = self.ctrl.screenshot()
                state = self.recog.recognize(current, self.ctrl.window['client']).state
                mismatch_since = (mismatch_since or time.monotonic()) if state != 'RogueShop' else None
                if user_at_game(self.ctrl.window, allow_covered_cursor=self.ctrl.input_method=='AnchoredTouch') or (mismatch_since is not None and time.monotonic()-mismatch_since > 2):
                    self.control.pause('shop_interaction')
                    break
                remaining = max(0, int(self.shop_wait - (time.monotonic()-started) + .999))
                if remaining != last_remaining:
                    self.log('SHOP_WAIT', remaining=remaining)
                    last_remaining = remaining
                if remaining == 0:
                    break
                time.sleep(.2)
        if self.control.paused:
            return self.manual_pause('RogueShop')
        self.log('SHOP_WAIT_COMPLETE')
        return self.stable(time.monotonic()+15)

    def stable(self, deadline, targets=None, source=None, source_image=None, allow_same=False, recoverable=True):
        previous, repeats = None, 0
        previous_cells = None
        cells_since = None
        started = time.monotonic()
        trace = 0
        last_probe = None
        while time.monotonic() < deadline:
            if self.controls_enabled and recoverable:
                self.pause_for_game_foreground()
            if self.controls_enabled and recoverable and self.control and self.control.poll():
                return self.manual_pause(source or previous or 'startup')
            try:
                image = self.ctrl.screenshot()
            except RuntimeError as exc:
                if recoverable and str(exc).startswith(('window_changed:client','window_minimized','empty_capture','capture_unavailable','capture_not_client_sized','native_job_')):
                    return self.recover(str(exc), source or 'startup')
                raise
            state = self.recog.recognize(image, self.ctrl.window['client']).state
            cells = None
            map_reason = None
            if state == 'RouteMap' and self.policy.strategy is not None:
                normalized = normalize(image, self.profile['reference_size'])
                try:
                    cells = available_cells(normalized)
                    self.policy.strategy.route_point(normalized, cells)
                except RuntimeError as exc:
                    map_reason = str(exc)
                    state = 'UNKNOWN'  # Map icons appear after the HUD during scrolling.
            if state == 'BLOCKED':
                if not recoverable:
                    raise RuntimeError('blocked_screen')
                return self.recover('blocked_screen', source or 'startup')
            if (self.debug and state == 'UNKNOWN' and source in ('PostBattleRelic','DeckSelect','BattleVictory')
                    and trace < 4 and time.monotonic()-started >= 2*(trace+1)):
                save_image(diagnostic_home(self.root)/'captures'/f'wait-{time.time_ns()}-{source}.png',image)
                trace += 1
            repeats = repeats + 1 if state == previous else 1
            if state == 'RouteMap' and self.policy.strategy is not None:
                # The HUD appears before map recentering finishes. A repeated
                # screen name alone does not make moving node coordinates ready.
                settled = (cells is not None and previous_cells is not None
                           and len(cells) == len(previous_cells)
                           and all(abs(x-px) <= 3 and abs(y-py) <= 3
                                   for (x,y),(px,py) in zip(cells, previous_cells)))
                # UNKNOWN may have yielded identical cells but no valid route.
                # Start a fresh interval on the first valid sample after it.
                if cells_since is None or not settled:
                    cells_since = time.monotonic()
                if time.monotonic() - cells_since < 1.0:
                    repeats = 1
            else:
                cells_since = None
            if self.debug:
                probe = (state, cells, map_reason)
                if probe != last_probe:
                    self.log('observation', source=source, state=state, cells=cells, reason=map_reason)
                    last_probe = probe
            previous_cells = cells
            previous = state
            changed = allow_same or state != source or source_image is None
            if not changed and state == 'EventNext':
                current = normalize(image, self.profile['reference_size'])
                old = normalize(source_image, self.profile['reference_size'])
                delta = cv2.absdiff(current[130:310,280:1010], old[130:310,280:1010])
                changed = float((delta.max(axis=2) > 60).mean()) > .01
            if state != 'UNKNOWN' and repeats >= 2 and changed and (targets is None or state in targets or (allow_same and state==source)):
                return state, image
            if targets is not None and state not in ('UNKNOWN', source) and state not in targets and repeats >= 2:
                raise RuntimeError(f'unexpected_transition:{source}->{state}')
            self.guard.check()
            time.sleep(.35)
        if self.debug:
            save_image(diagnostic_home(self.root)/'captures'/f'wait-timeout-{time.time_ns()}-{source}.png',image)
        if self.retry_navigation and previous==source and repeats>=2:
            raise RetryNavigation('navigation_not_delivered')
        if not recoverable:
            raise RuntimeError('next_state_timeout')
        return self.recover('startup_screen_unrecognized' if source is None else 'next_state_timeout', source or 'startup')

    def prepare_action(self, state):
        # A new popup cancels the prior decision. Policy uses this newest image.
        image = self.ctrl.screenshot()
        observed = self.recog.recognize(image, self.ctrl.window['client']).state
        if state=='BattleAuto' and observed=='UNKNOWN':
            # The battle HUD disappears before the result panel is ready.
            # Reobserve for the existing bounded interval; never click this frame.
            self.log('BATTLE_TRANSITION_WAIT', observed=observed)
            raise Reobserve('battle_result_transition')
        if state in ('EventChoices', 'EventChoiceSelected') and observed == 'UNKNOWN' and self.event_retries < 3:
            self.event_retries += 1
            self.log('EVENT_TRANSITION_WAIT', state=state, observed=observed, attempt=self.event_retries)
            raise Reobserve('event_transition')
        if observed in ('UNKNOWN','BLOCKED') or (observed != state and observed not in self.profile.get('states',{})):
            if state in ('EventChoices', 'EventChoiceSelected'):
                self.event_retries = 0
            raise RuntimeError(f'pre_click_state_changed:{state}->{observed}')
        if observed != state:
            raise Reobserve(f'pre_click_state_changed:{state}->{observed}')
        if state != 'ThemeSelect':
            self.theme_select_retries = 0
        if state not in ('EventChoices', 'EventChoiceSelected'):
            self.event_retries = 0
        if state != 'BattleAuto':
            self.battle_adjustments = {}
            self.battle_settings_ready = False
        try:
            action = self.plan(state, image)
            if state == 'BattleAuto' and action.point is None:
                self.battle_settings_ready = True
        except RuntimeError as exc:
            reason = str(exc)
            if reason.startswith(('difficulty_unreadable:', 'exceed_cards_unreadable', 'event_cost_currency_unrecognized')) and self.read_retries < 2:
                self.read_retries += 1
                self.log('READ_WAIT', state=state, reason=reason, attempt=self.read_retries)
                raise Reobserve(reason) from None
            self.read_retries = 0
            if state == 'ThemeSelect' and reason in ('selected_theme_not_visible', 'selected_theme_ambiguous') and self.theme_select_retries < 3:
                self.theme_select_retries += 1
                self.log('THEME_SELECT_WAIT', reason=reason, attempt=self.theme_select_retries)
                raise Reobserve(reason) from None
            # The touch ripple can cover the chosen row for several frames.
            # Re-read only. Never replay the selection or replace its evidence.
            if self.debug and reason == 'event_selection_mismatch':
                save_image(diagnostic_home(self.root) / 'captures' / f'mismatch-{time.time_ns()}.png', image)
            if (state in ('EventChoices', 'EventChoiceSelected') and self.event_retries < 3
                    and reason in ('event_selection_not_confirmed', 'event_choices_unrecognized',
                                   'event_selection_mismatch')):
                self.event_retries += 1
                self.log('EVENT_CHOICE_WAIT', state=state, reason=reason, attempt=self.event_retries)
                raise Reobserve(reason) from None
            if state == 'ThemeSelect':
                self.theme_select_retries = 0
            if state in ('EventChoices', 'EventChoiceSelected'):
                self.event_retries = 0
            raise
        if state == 'ThemeSelect':
            self.theme_select_retries = 0
        if state in ('EventChoices', 'EventChoiceSelected'):
            self.event_retries = 0
        self.read_retries = 0
        return action, image

    def plan(self, state, image):
        """Same side-effect-free decision for preview, preparation and final authorization."""
        if self.screen_checks is not None:
            if state == 'BattleAuto':
                if not self.battle_settings_ready:
                    adjustment = self.screen_checks.battle_adjustment(image)
                    if adjustment:
                        name, point = adjustment
                        if self.battle_adjustments.get(name, 0) >= (3 if name == 'speed' else 2):
                            raise RuntimeError('battle_setting_unconfirmed:' + name)
                        return Action(point, ('BattleAuto', 'BattleVictory', 'BattleDefeat'), 6,
                                      adjustment=name)
            else:
                self.screen_checks.check(state, image)
        return self.policy.choose(state, normalize(image, self.profile['reference_size']))

    def authorize(self, state, action):
        def poll():
            self.guard.check()
            if self.control and self.control.poll():
                raise InputCancelled('manual')

        poll()
        image = self.ctrl.screenshot()
        observed = self.recog.recognize(image, self.ctrl.window['client']).state
        if observed != state:
            raise InputCancelled(f'pre_click_state_changed:{state}->{observed}')
        try:
            current = self.plan(state, image)
        except RuntimeError as exc:
            raise InputCancelled(str(exc)) from exc
        if state == 'ThemeSelect' and current.point and action.point:
            # The two gold corner arrows pulse around a stationary card.
            # Live frames of the stationary card span y=506..511. The
            # horizontal center distinguishes cards; the top decoration
            # moves vertically even when the card content is pixel-identical.
            x, y = action.point
            if abs(current.point[0] - x) <= 4 and abs(current.point[1] - y) <= 8:
                current = replace(current, point=action.point)
        if action.event and action.event.matches(current.event):
            # EventChoice.matches checks every row and the intended position.
            point = action.point if state == 'EventChoices' else current.point
            current = replace(current, point=point, event=action.event)
        if current != action:
            raise InputCancelled('pre_click_target_changed:' + state)
        poll()

    @staticmethod
    def map_in_motion(reason):
        if reason in ('pre_click_target_changed:RouteMap', 'unrecognized_route_node',
                      'ambiguous_available_cells', 'unrecognized_map_side_panel'):
            return True
        prefix = 'pre_click_state_changed:RouteMap->'
        return reason.startswith(prefix) and reason[len(prefix):] in NAVIGATION + ('UNKNOWN',)

    def recheck_map(self, attempts):
        # Only called before DOWN. Never retry a delivered route selection.
        if attempts >= 3:
            state, image = self.recover('pre_click_target_changed:RouteMap', 'RouteMap')
            return state, image, 0
        self.log('MAP_RECHECK', attempt=attempts + 1)
        # A reward can return through a scrolling map directly to a detail
        # panel. Drop the stale point and require a new stable observation.
        state, image = self.stable(time.monotonic() + 10, targets=NAVIGATION)
        return state, image, attempts + 1 if state == 'RouteMap' else 0

    def deliver(self, state, action):
        def verify():
            self.authorize(state, action)

        point = point_to_client(action.point, self.profile['reference_size'], self.ctrl.window['client'])
        if action.drag_to is not None:
            end = point_to_client(action.drag_to, self.profile['reference_size'], self.ctrl.window['client'])
            focus = self.ctrl.drag(*point, *end, before_contact=verify)
        else:
            focus = self.ctrl.click(*point, before_contact=verify)
        # If delivery is uncertain the exception propagates and ends the batch.
        self.policy.delivered(state, action)
        if action.adjustment:
            name = action.adjustment
            self.battle_adjustments[name] = self.battle_adjustments.get(name, 0) + 1
            self.log('BATTLE_SETTING', setting=name, attempt=self.battle_adjustments[name])
        self.log('input', state=state, **focus)

    def run_once(self, run_id, *, max_actions=None, require_fresh=False, initial=None):
        try:
            self.controls_enabled = True
            self.shop_waited = False
            self.theme_select_retries = 0
            self.event_retries = 0
            self.read_retries = 0
            self.policy.pending_choice = None
            self.battle_adjustments = {}
            self.battle_settings_ready = False
            progress = RunProgress()
            map_rechecks = 0
            state, image = initial if initial is not None else self.stable(time.monotonic() + 15)
            if require_fresh and state not in ('ThemeTop', 'ThemeSelect', 'DifficultySelect'):
                raise RuntimeError('fresh_start_requires_theme')
            self.clear_pending()
            self.progress_time = time.monotonic()
            progress_state, progress_image = None, None
            retries={}
            for step in (range(max_actions) if max_actions else itertools.count()):
                if progress.observe(state):
                    if self.debug:
                        save_image(diagnostic_home(self.root) / 'captures' / f'{run_id}-COMPLETE.png', image)
                    self.log('RUN_COMPLETE', result='observed_result_and_return')
                    return True
                if state not in ('EventChoices', 'EventChoiceSelected'):
                    self.policy.pending_choice = None
                self.pause_for_game_foreground()
                if self.control and self.control.poll():
                    state, image = self.manual_pause(state)
                    continue
                if state != 'RogueShop':
                    self.shop_waited = False
                elif self.shop_wait and not self.shop_waited and self.execute:
                    state, image = self.wait_at_shop(image)
                    continue
                normalized = normalize(image)
                region = normalized[130:585,280:1010]
                progressed = state != progress_state or progress_image is None
                if not progressed and state in ('EventNext','EventChoices','RestCoins','BattleAuto'):
                    progressed = float((cv2.absdiff(region,progress_image).max(axis=2)>60).mean()) > .01
                if progressed:
                    self.progress_time = time.monotonic()
                    progress_state, progress_image = state, region.copy()
                elif time.monotonic()-self.progress_time > 120:
                    state, image = self.recover('no_progress',state)
                    self.progress_time = time.monotonic()
                    continue
                try:
                    # A map can look stationary for a second before a second
                    # camera pan. Never promote a single moving frame to a plan.
                    settled = self.plan(state, image) if state == 'RouteMap' else None
                    action, image = self.prepare_action(state)
                    if settled and settled != action:
                        raise InputCancelled('pre_click_target_changed:RouteMap')
                except Reobserve as exc:
                    if state == 'RouteMap' and self.map_in_motion(str(exc)):
                        state, image, map_rechecks = self.recheck_map(map_rechecks)
                    elif str(exc) == 'event_selection_mismatch':
                        state, image = self.stable(time.monotonic()+5, targets=('EventChoiceSelected',))
                    else:
                        state, image = self.stable(time.monotonic()+15)
                    continue
                except InputCancelled as exc:
                    state, image, map_rechecks = self.recheck_map(map_rechecks)
                    continue
                except RuntimeError as exc:
                    if state == 'RouteMap' and self.map_in_motion(str(exc)):
                        state, image, map_rechecks = self.recheck_map(map_rechecks)
                        continue
                    if str(exc) == 'battle_defeat':
                        raise
                    state, image = self.recover(str(exc), state)
                    continue
                # A command arriving during recognition must cancel the prepared input.
                if self.control and self.control.poll():
                    state, image = self.manual_pause(state)
                    continue
                if self.debug:
                    save_image(diagnostic_home(self.root) / 'captures' / f'{run_id}-{step}-{state}.png', image)
                self.log('decision', step=step, state=state, point=action.point,
                         targets=action.targets, dry_run=not self.execute,
                         difficulty=action.difficulty, skipped_locked=action.locked,
                         requested_difficulty=getattr(self.policy.strategy, 'difficulty', None),
                         event_y=action.event.y if action.event else None,
                         currency=action.event.currency if action.event else None)
                if not self.execute:
                    return False
                if action.point is not None:
                    try:
                        self.deliver(state, action)
                        progress.delivered(state)
                        map_rechecks = 0
                    except InputCancelled as exc:
                        self.log('INPUT_CANCELLED', state=state, reason=str(exc))
                        if self.control and self.control.paused:
                            state, image = self.manual_pause(state)
                        elif state == 'RouteMap' and self.map_in_motion(str(exc)):
                            state, image, map_rechecks = self.recheck_map(map_rechecks)
                        else:
                            state, image = self.recover(str(exc), state)
                        continue
                    except TouchRequiresBackground:
                        # This exception is only raised before contact delivery.
                        # All unknown/partially delivered input failures stay pending.
                        self.clear_pending()
                        if self.control is None or self.control.path is None:
                            raise
                        self.control.pause('game_foreground')
                        state, image = self.manual_pause(state)
                        continue
                # Only opening a non-consuming detail page is replayable once.
                retryable=state in ('ThemeTop','ThemeSelect','EventDetail','ShopDetail','RestDetail')
                self.retry_navigation=retryable and retries.get(state,0)<1
                if state=='BattleAuto':
                    self.guard.check();time.sleep(.8)
                try:
                    new_state,new_image=self.stable(time.monotonic()+(6 if self.retry_navigation else action.timeout),action.targets,state,image,
                        allow_same=action.drag_to is not None or state=='BattleAuto')
                except RetryNavigation:
                    retries[state]=retries.get(state,0)+1
                    self.log('NAVIGATION_RETRY',state=state,attempt=retries[state])
                    continue
                finally:self.retry_navigation=False
                if new_state!=state:retries={}
                state,image=new_state,new_image
                self.clear_pending()
                self.log('transition_confirmed', state=state)
            raise RuntimeError('action_limit')
        except Exception as exc:
            try:
                save_image(diagnostic_home(self.root) / 'captures' / f'{run_id}-STOP.png', self.ctrl.screenshot())
            except Exception:
                pass
            self.log('STOP', reason=str(exc))
            raise
        finally:
            self.ctrl.release_input()


def run_batch(count, run_once, between_runs, log):
    """None repeats until stopped. Exceptions prevent the next run in either mode."""
    if count is not None and (type(count) is not int or count < 1):
        raise ValueError('runs_must_be_positive')
    indices = itertools.count(1) if count is None else range(1, count + 1)
    for index in indices:
        if not run_once(index):
            return 0  # A dry run cannot count as a completed game.
        log('batch_progress', completed=index, requested=count)
        if count is None or index < count:
            between_runs(index)
    log('BATCH_COMPLETE', completed=count, requested=count)
    return count
