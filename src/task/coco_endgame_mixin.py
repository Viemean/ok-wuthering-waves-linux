"""Minimal compatibility mixin providing coco-ww endgame combat hooks."""
import time

from ok import Logger

logger = Logger.get_logger(__name__)

FIRST_LOCK_INTERVAL = 0.3
FIRST_LOCK_TIME_OUT = 1.0
FIGHT_OVER_INTERVAL = 0.5


class TeamChangedException(BaseException):
    """Raised when the active team members change mid-combat.

    Inherits from BaseException so custom rotation handlers using
    ``except Exception`` do not swallow the interruption while ``finally``
    blocks still release held inputs.
    """


class CocoEndgameMixin:
    """Thin mixin isolating coco-ww endgame hooks from upstream BaseCombatTask."""

    _result_seen = False
    _over_looked = 0.0

    def lock_first_target(self) -> bool:
        """Attempt to lock an enemy with middle-click before starting a macro."""
        started = time.monotonic()
        clicked = 0.0
        locked = False
        while not (locked := self.has_target()) and time.monotonic() - started < FIRST_LOCK_TIME_OUT:
            if time.monotonic() - clicked >= FIRST_LOCK_INTERVAL:
                clicked = time.monotonic()
                self.middle_click()
            super().next_frame()
        self.log_info(
            f'开打前锁怪: {"锁上了" if locked else "没锁上, 照样开打"}({time.monotonic() - started:.1f}s)'
        )
        return locked

    def stop_at_result(self, message: str):
        """Exit combat immediately once an endgame result screen is detected."""
        from src.task.BaseCombatTask import NotInCombatException

        logger.info(message)
        self.reset_to_false(reason=message)
        self._result_seen = True
        raise NotInCombatException(message)

    def stop_after_fight(self):
        """Abort lingering inputs/waits when a task implementing fight_over ends."""
        from src.task.BaseCombatTask import NotInCombatException

        if self._result_seen:
            if not self.in_team()[0]:
                raise NotInCombatException('结算页上了, 宏停手')
            self._result_seen = False
        over = getattr(self, 'fight_over', None)
        if over is None or not (
            getattr(self, '_abyss_combat_active', False)
            and (getattr(self, 'skip_combat_check', False) or getattr(self, 'in_liberation', False))
        ):
            return
        now = time.time()
        if now - self._over_looked < FIGHT_OVER_INTERVAL:
            return
        self._over_looked = now
        self.executor.next_frame()
        if not self.in_team()[0] and over():
            self.stop_at_result('结算页出来了, 宏停手')

    def click(self, *args, **kwargs):
        self.stop_after_fight()
        return super().click(*args, **kwargs)

    def send_key(self, *args, **kwargs):
        self.stop_after_fight()
        return super().send_key(*args, **kwargs)

    def sleep(self, timeout):
        if self._result_seen:
            self.stop_after_fight()
        return super().sleep(timeout)
