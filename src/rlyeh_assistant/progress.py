"""Run boundaries survive re-observation, manual navigation and pauses."""
from enum import Enum, auto


class Phase(Enum):
    ENTRY = auto()
    ACTIVE = auto()
    RESULT = auto()
    COMPLETE = auto()


class RunProgress:
    def __init__(self):
        self.phase = Phase.ENTRY

    def observe(self, state):
        if self.phase is Phase.COMPLETE:
            raise RuntimeError('run_already_complete')
        if state in ('ThemeTop', 'ThemeSelect'):
            if self.phase is Phase.ACTIVE:
                raise RuntimeError('returned_without_result')
            if self.phase is Phase.RESULT:
                self.phase = Phase.COMPLETE
        elif state == 'RunResult':
            self.phase = Phase.RESULT
        elif self.phase is Phase.RESULT:
            if state != 'ChallengeLevelUp':
                raise RuntimeError('unexpected_after_result:' + state)
        elif state == 'DifficultySelect':
            if self.phase is Phase.ACTIVE:
                raise RuntimeError('returned_without_result')
        else:
            self.phase = Phase.ACTIVE
        return self.phase is Phase.COMPLETE

    def delivered(self, state):
        # Commitment to a new run may precede the first recognized in-run frame.
        if state == 'DifficultySelect':
            self.phase = Phase.ACTIVE
