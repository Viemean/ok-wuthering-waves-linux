"""深塔、矩阵、海墟场内共用的两样(混进任务类, 放在 WWOneTimeTask / BaseCombatTask 前面):

StartCheck  站在开战标记上按 F 以后看挑战开起来了没有, 没开起来再按(12-18 矩阵实机: 按了 F 没开起来, 对着空气打了
            一分钟, 认不出结算页停了)。要任务有 find_f_with_text、walk_to_box、find_start_marker、
            find_abyss_start_marker、get_abyss_remaining_time(BaseCombatTask, 加上深塔那个 find_start_marker)。
            walk_to_marker: 走到标记跟前, 目标在镜头背后也走得过去(海墟上半打完去下半的漩涡, 12-21 实机)。
FallenWatch 框架切人 10 秒没切上(failed switch chars)/ 看到了「使用复苏道具」框: 刚挑的那个人多半倒了(这几个本里不会
            复活), 这一局不再切他, 免得每回切到他都白等 10 秒(12-09 矩阵 1 级灯灯开场就倒了, 框架反复切她)。
            持宏队伍(MacroKit)自己切人, 不走这里。矩阵另外看号码键和队伍 HUD(MatrixTask.check_switches), 倒了还会重开。
"""
import time

from src.endgame.characters import member_zh

# 程序自己开打前找开战标记的框(深塔、矩阵、海墟共用): 比 BaseCombatTask 默认的上边多放 5%。出生点离标记近时
# 图标在画面 12% 上下(12-17 残响之塔 4 层离 9 米: 图标上沿 y=172/1440), 默认的框从 15% 起把它切掉, 60 秒没找到。
# 左边照样去 15%(任务栏有同样的图标); 右上角那排菜单图标在 7% 以内, 框不到
START_MARKER_BOX = (0.15, 0.10, 0.85, 0.85)
START_CHECK_TIME = 3.0  # 按了 F 等这么多秒
START_GONE_TIME = 0.4  # 开战提示(F「与回音之钥交互开启挑战」)连着没了这么久才算(一帧没认出不算); 跟「F 之后等待」
# 一起等(从按 F 那一下算), 那个设 0.3 秒的话开打只晚零点一两秒
START_PRESSES = 3  # 挑战没开始再按, 一共按几次 F
# 走向标记(walk_to_marker)。框架 walk_to_box 的上下线照旧: 标记中心在 WALK_AHEAD_Y 以上按 W, WALK_BEHIND_Y 以下按 S。
# 目标在镜头背后时游戏把标记挂在屏幕中心外一圈椭圆上(正背后在底部 y≈0.78、正右边在 x≈0.81; 12-21 录屏逐帧量的)
WALK_AHEAD_Y = 0.50
WALK_BEHIND_Y = 0.62
WALK_SIDE_ON, WALK_SIDE_OFF = 0.08, 0.03  # 标记偏中线超过 8% 加上 A/D 斜着走, 回到 3% 以内撤掉
WALK_SIDE_ONLY = 0.25  # 偏出 25%(挂在屏幕左右边上, 目标在侧面): 只按 A/D 横着走(没在退着走时)
WALK_PASS_TIME = 1.5  # 退着走时镜头先穿过目标(标记从底下跳到上面), 这时人离目标还有 3~4 米: 再退这么久才改 W
FAILED_SWITCH = 'failed switch chars'  # 框架切人 10 秒没切上时报的
FAILED_SWITCH_WINDOW = 15  # 挑完切谁以后这么多秒内报的才算这个人切不上


class StartCheck:

    def press_start(self):
        """站在开战标记上按 F, 看挑战开起来了(start_confirmed); 没开起来再按, 一共按 START_PRESSES 次
        (开战提示没了、标记还在: 走开了, 先走回去)。返回开起来那一下 F 是什么时候按的; 开不起来 None。"""
        for press in range(START_PRESSES):
            if press:
                if not self.find_f_with_text() and not self.walk_to_box(
                        self.find_start_marker, end_condition=self.find_f_with_text, time_out=10):
                    self.log_info('按了 F 挑战没开始, 也走不回开战标记')
                    return None
                self.log_info(f'按了 F 挑战没开始(开战提示还在), 再按一次 F(第 {press + 1} 次)')
            self.send_key('f')
            pressed_at = time.time()
            if self.start_confirmed():
                return pressed_at
        return None

    def walk_to_marker(self, time_out=30):
        """走到开战标记(海墟上半打完是去下半的漩涡)跟前, 出了 F 提示算到了; 没走到 False。

        框架的 walk_to_box 左右只对一次, 之后只看标记高低按 W/S。目标在镜头背后时标记挂在屏幕底下, 按 S 人朝镜头走,
        镜头先穿过目标, 标记一下跳到画面上方(这时人离目标还有 3~4 米), 它就改 W 往回走, 镜头又穿回去 —— 12-21 实机
        无尽湍渊打完上半漩涡在背后, 人在离漩涡 3~5 米来回走了 30 秒, 漩涡的 F 提示 2 米才出, 没过去。
        这里: 退着走时标记跳到上面以后接着退 WALK_PASS_TIME 秒(人走到目标跟前就出 F; 走过了也不要紧, 目标到了前面,
        再按 W 正对着走回去); 左右一直跟着修(A/D 和 W/S 一起按, 斜着走)。"""
        held = {}

        def hold(axis, key):
            if held.get(axis) == key:
                return
            if held.get(axis):
                self.send_key_up(held[axis])
            if key:
                self.send_key_down(key)
            held[axis] = key

        start, last, passed_at = time.time(), None, None
        try:
            while time.time() - start < time_out:
                self.next_frame()
                if self.find_f_with_text():
                    return True
                marker = self.find_start_marker()
                if marker:
                    x, y = marker.center()
                    last = (x / self.width_of_screen(1), y / self.height_of_screen(1))
                if last is None:
                    continue
                x, y = last
                vertical, offset = held.get('v'), x - 0.5
                if vertical == 's':
                    if y < WALK_AHEAD_Y:  # 镜头穿过目标了, 人还没到
                        passed_at = passed_at or time.time()
                        if time.time() - passed_at >= WALK_PASS_TIME:
                            vertical, passed_at = 'w', None
                elif y > WALK_BEHIND_Y:
                    vertical = 's'
                else:
                    vertical = None if abs(offset) > WALK_SIDE_ONLY else 'w'
                lateral = held.get('h')
                if abs(offset) > WALK_SIDE_ON:
                    lateral = 'd' if offset > 0 else 'a'
                elif abs(offset) < WALK_SIDE_OFF:
                    lateral = None
                hold('v', vertical)
                hold('h', lateral)
            return False
        finally:
            for key in held.values():
                if key:
                    self.send_key_up(key)

    def start_confirmed(self):
        """按了 F 以后 START_CHECK_TIME 秒内: 开战提示(F)连着 START_GONE_TIME 秒没了, 开战标记也没了(开打时跟着淡掉,
        框架认手动开打也是这么认的: check_abyss_start)算开起来了; 标记一直在的, 看计时往下走了也算。"""
        deadline, gone_at, timer = time.time() + START_CHECK_TIME, None, None
        while time.time() < deadline:
            self.next_frame()
            now = time.time()
            if self.find_f_with_text():
                gone_at = None
            elif gone_at is None:
                gone_at = now
            elif now - gone_at >= START_GONE_TIME:
                if not self.find_abyss_start_marker(box=self.box_of_screen(*START_MARKER_BOX)):
                    return True
                remaining = self.get_abyss_remaining_time()
                if remaining is not None:
                    if timer is not None and timer - remaining >= 1:
                        return True
                    timer = timer if timer is not None else remaining
            self.sleep(0.1)
        return False


class FallenWatch:
    fallen = frozenset()  # 这一局切不上的人(号位), 不再切他(reset_fallen 换成 set)
    switch_target = (None, 0.0)  # 最近一次挑的切人目标和时刻

    def reset_fallen(self):
        """开打一局 / 换了一队(海墟上半打完过图换下半): 谁都能切。"""
        self.fallen = set()
        self.switch_target = (None, 0.0)

    def switchable(self, char):
        return char.index not in self.fallen

    def _choose_switch_target(self, current_char, has_intro, target_low_con=False):
        target = super()._choose_switch_target(current_char, has_intro, target_low_con=target_low_con)
        self.switch_target = (target, time.time())
        return target

    def note_fallen(self, error, dead=False):
        """战斗里接到的脱战(NotInCombatException): 框架切人 10 秒没切上(FAILED_SWITCH), 或 dead = 看到了复苏道具框
        (CharDeadException): 刚挑的切人目标多半倒了, 这一局不再切他。返回记下的人(没记 None)。"""
        target, chosen_at = self.switch_target
        if target is None or time.time() - chosen_at > FAILED_SWITCH_WINDOW:
            return None
        if not dead and str(error) != FAILED_SWITCH:
            return None
        if not isinstance(self.fallen, set):
            self.fallen = set(self.fallen)
        if target.index in self.fallen:
            return None
        self.fallen.add(target.index)
        self.log_info(f'切不到{member_zh(str(target))}(多半倒了), 这一局不再切他')
        return target
