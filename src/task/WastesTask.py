"""自动海墟(冥歌海墟): 按「自动打本」页的配队, 一层层进海域详情, 给上半、下半两队编队、切模态、换信物, 开打、看结算。
界面、读字和挑队见 src/endgame/wastes_run.py、wastes_tokens.py、planner.plan_wastes。

和深塔一样: 打之前把两队的队伍代码覆盖挂到任务上, 打完撤掉, configs/custom_teams 一个文件都不动; 两半都照配队表:
上半进场协奏能量满, 配队表默认给上半排内置代码(覆盖成 builtin, 别让用户自己的自定义队伍代码拿满协奏去跑启动轴),
手选了这队的轴就用那份; 下半照配队表的轴(也能选原代码)。
不从任务页启动, 从「自动打本」页的「开始自动海墟」启动。
两种打法(「自动打本」页每个本各选各的, settings.mode_style): 按配队表 = 手选的队、轴、信物照用; 全自动分析 = 不看手选的,
都交给配队自动挑(照深塔的规矩, wastes_model; 漂泊者形态和要的不一样就按现在的形态重排)。
进层读到怪的抗性、海域特性以后重排(手选的照旧); 第一层先打开信物一览看这期的金色, 换期了就读一遍再排。
信物按这队的伤害构成挑(wastes_tokens.token_gain)。按了 F 看挑战开起来了没有(没开再按), 切不上的人这一局不再切(arena_common)。

12-09 实机看过(没开打): 索拉指南 → 冥歌海墟 → 禁忌海域 / 再生海域「前往」→ 地图(禁忌海域 1~6 层往下接再生海域
7~11 层, 无尽湍渊单独一段, 右边箭头在三处跳)→ 点船身 → 海域详情;
点队伍那一行出角色列表(和深塔一样点一下进队、再点拿掉; 点另一队的人会挪过来), 信物格 → 信物一览 → 选一个点「携带」。
换队、换信物不清成绩。开打以后(进场、上下半过图换队、结算)12-20、12-21 实机打过; 认不出的画面存到 screenshots/wastes。
在场内没打成(走不到开战标记、按 F 没开起来…): esc 弹「退出确认」点「返回海墟」(清这次打的进度), 回地图重打这一层,
一共打 LEVEL_TRIES 次(视角不巧这类偶尔的毛病重打一般就过了)。「重新挑战」不点。
海域详情右下「重置」清成绩, 任何时候都不点(列表开着时那个位置是「角色详情」)。
"""
import os
import re
import time
from dataclasses import replace

import cv2

from ok import Logger
from src.endgame.axis_catalog import MODE_WASTES, build_catalog
from src.endgame.characters import ELEMENT_ZH, ROVER, ROVER_FORM_ZH, member_zh, team_zh
from src.endgame.formation import (
    LEARNED_FOLDER, MODE_TITLE_BOX, REF_WIDTH, WASTES_LIST, WASTES_LIST_SCROLL_POINT, WASTES_SCROLLBAR_SPAN,
    WASTES_SCROLLBAR_THUMB_XS, WASTES_SCROLLBAR_TRACK_XS, WASTES_SCROLLBAR_X, HeadLibrary, card_click_point,
    card_element, list_cards, no_fatigue, preview_names, read_preview, selected_cards, unknown_cards,
)
from src.endgame.last_runs import save_last_run
from src.endgame.planner import WASTES_HALVES, WASTES_LABELS, WASTES_LOWER, WASTES_UPPER, plan_wastes
from src.endgame.roster import load_roster
from src.endgame.settings import load_settings, mode_style, plan_options, style_label
from src.endgame.team_code import (
    build_overrides, ensure_local_copy, note_program_f_press, put_opener_on_field, use_team_code,
)
from src.endgame.wastes_run import (
    CARRY_POINT, CLOSE_POINT, LEVEL_RE, MAP_DOWN, MAP_UP, MODE_BUTTON, MODE_TABS, MODES_TITLE_RE, MONSTER_TABS,
    MONSTERS_TITLE_RE, NAME_BELOW, PAGE_DETAIL, PAGE_MAP, PAGE_MONSTERS, magnifier_point, monster_halves, monster_slots,
    monster_tab, monsters_text, read_monsters,
    PAGE_MODES, PAGE_PICKER, PICKER_TITLE_X, PICKER_TRACK, PICKER_TRACK_TOP, START_POINT, TEAM_CIRCLES,
    UNLIMITED, VIEW_FORBIDDEN, VIEW_GAP, Text, digit_box, digit_point, find_cell, gold_stale, join, level_jobs,
    map_move, map_names, parse_count, parse_detail, parse_map, parse_page, parse_picker, resist_slots, resist_text,
    parse_result, result_text, row_shift, same_level_name, save_resist, team_spots, zone_go, feature_slots,
    merge_result, picker_desc, result_settled,
)
from src.endgame.wastes_model import pick_damage
from src.endgame.wastes_tokens import (
    GOLD, LIMITED_USES, catalog, find_token, known_desc, preference, save_gold, token_gain,
)
from src.task.BaseCombatTask import BaseCombatTask, CharDeadException, NotInCombatException, TeamChangedException
from src.endgame.tower_run import PAGE_PERIODIC, PAGE_UNKNOWN, PAGE_WORLD, Page
from src.task.TowerTask import (
    BOOK_LIST_BOX, DIALOG_BOX, LIST_MAX_PAGES, PROBE_MAX, TowerTask, _join,
)
from src.task.WWOneTimeTask import WWOneTimeTask
from src.task.arena_common import FallenWatch, StartCheck
from src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

TITLE_BOX = (0.0, 0.0, 0.42, 0.10)
WASTES_BOOK_TEXT = re.compile(r'冥歌海墟')
START_TEXT = re.compile(r'开启挑战|開啟挑戰|开始挑战|開始挑戰|再次挑战|再次挑戰')
START_BOX = (0.70, 0.88, 0.95, 0.96)  # 右下「开启挑战」「再次挑战」(左边的「重置」不在框里)
RESULT_BOX = (0.05, 0.05, 0.95, 0.95)
RESULT_TEXT = re.compile(r'挑战成功|挑戰成功|挑战失败|挑戰失敗|挑战结束|挑戰結束|本次积分|本次積分|结算|結算|时间耗尽|時間耗盡')
RETURN_TEXT = re.compile(r'^\s*(返回|确认|確認|确定|確定|返回海墟|返回海域|返回地图|离开|離開)\s*$')
DESTRUCTIVE_TEXT = re.compile(r'重置|清空|清除|放弃|放棄')
WORSE_TEXT = re.compile(r'低于|低於|不如|少于|少於|较低|較低')
# 场内 esc 弹的「退出确认」(12-21 实机截图): 「返回海墟」清空当前进度并结束挑战, 「重新挑战」重新开启本轮挑战
EXIT_TITLE = re.compile(r'退出确认|退出確認')
EXIT_BUTTON = re.compile(r'^\s*返回海墟\s*$')
RESTART_BUTTON = re.compile(r'^\s*重新挑战\s*$|^\s*重新挑戰\s*$')
LEVEL_TRIES = 3  # 一层在场内没打成(走不到开战标记、按 F 没开起来…), 点「返回海墟」重打: 连第一次一共打几次
EXIT_PRESSES = 3  # 离场按 esc 没弹「退出确认」、还在场内, 最多按几次(刚进场那一下游戏不理, 12-21 实机)
MAP_WHEEL_POINT = (1280, 720)
MAP_STEPS = 24  # 找一层最多读几次地图(滚、跳箭头都算)
MAP_LOST_MAX = 3  # 一层都认不出: 跳出去再跳回这段开头, 最多这么多次
COMBAT_TIME_OUT = 420  # 一个半场最多打多久
RESULT_READ_INTERVAL = 0.3  # 结算页的分有往上滚的动画: 隔这么久再读一次, 两次一样才算数(同矩阵)
RESULT_SETTLE_TIME = 2.0  # 最多等它停这么久
LEVEL_TIME_OUT = 1000
CAPTURE_FOLDER = os.path.join('screenshots', 'wastes')


def exit_button(texts):
    """「退出确认」框(标题或「重新挑战」认出来)里的「返回海墟」按钮。框上那行说明里也有「【返回海墟】」, 按钮在它下面,
    取最下面那个; 不是这个框、没读到按钮 None。"""
    if not (EXIT_TITLE.search(_join(texts)) or any(RESTART_BUTTON.match(item.name) for item in texts or [])):
        return None
    buttons = [item for item in texts if EXIT_BUTTON.match(item.name)]
    return max(buttons, key=lambda item: item.y) if buttons else None


def merge_cards(selected, listed):
    """这屏的卡 [(列 x, 头像顶 y)]: 选中(金框)的 + 列表里数出来的。金框那张 list_cards 也可能数到, 同一列上下差不到 40
    算同一张(同 formation.scan_cards), 不重复, 不然按张数取前几张会少护住人。从上到下、从左到右排。"""
    cards = list(selected) + [(column_x, top) for column_x, top in listed
                              if not any(column_x == other_x and abs(top - other_top) < 40
                                         for other_x, other_top in selected)]
    return sorted(cards, key=lambda item: (round(item[1] / 40), item[0]))


class WastesTask(StartCheck, FallenWatch, WWOneTimeTask, BaseCombatTask):
    CONFIG_REHEARSAL = '只编队不开打'
    CONFIG_SKIP_MAXED = '满分的层跳过'
    CONFIG_TOKENS = '自动换信物'
    CONFIG_SHOTS = '存过程截图'

    auto_refresh_team = True  # 上半打完过图换下半的队: 框架认出换了队重新认人
    # 角色列表和预览的布局: 海域详情页的(深塔的编队方法借过来用)
    list_layout = WASTES_LIST
    preview_centers = TEAM_CIRCLES[WASTES_UPPER]  # 编哪队换成哪队的(set_team)
    scrollbar_x = WASTES_SCROLLBAR_X
    scrollbar_thumb_xs = WASTES_SCROLLBAR_THUMB_XS
    scrollbar_track_xs = WASTES_SCROLLBAR_TRACK_XS
    scrollbar_span = WASTES_SCROLLBAR_SPAN
    list_scroll_point = WASTES_LIST_SCROLL_POINT
    card_check = staticmethod(no_fatigue)

    open_book_periodic = TowerTask.open_book_periodic
    wait_page = TowerTask.wait_page
    ref_box = TowerTask.ref_box
    click_ref = TowerTask.click_ref
    set_formation = TowerTask.set_formation
    locate_card = TowerTask.locate_card
    target_element = TowerTask.target_element
    probe_card = TowerTask.probe_card
    find_card_scrolling = TowerTask.find_card_scrolling
    list_bar = TowerTask.list_bar
    scroll_list_to_top = TowerTask.scroll_list_to_top
    page_list_down = TowerTask.page_list_down
    wheel_list = TowerTask.wheel_list
    wheel_at = TowerTask.wheel_at
    switch_modes = TowerTask.switch_modes
    switch_mode = TowerTask.switch_mode
    read_mode = TowerTask.read_mode
    modes_not_set = TowerTask.modes_not_set
    dismiss_arena_details = TowerTask.dismiss_arena_details
    find_start_marker = TowerTask.find_start_marker
    handle_overwrite_dialog = TowerTask.handle_overwrite_dialog
    handle_result_dialogs = TowerTask.handle_result_dialogs
    fight_over = TowerTask.fight_over  # 结算页的「挑战结束」也在深塔看的那个框里
    _over_checked = 0.0

    def keep_new_record(self, text):
        """海墟问不问覆盖、框长什么样还没见过: 字上说这次更差才不覆盖(深塔是数印记)。"""
        return not WORSE_TEXT.search(text)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动海墟'
        self.description = '按「自动打本」页的配队, 自动给冥歌海墟每层编队、换信物、开打'
        self.icon = task_icon('nightmare')
        self.visible = False  # 从「自动打本」页启动, 任务页不列
        self.default_config.update({
            self.CONFIG_REHEARSAL: False,
            self.CONFIG_SKIP_MAXED: True,
            self.CONFIG_TOKENS: True,
            self.CONFIG_SHOTS: False,
        })
        self.config_description.update({
            self.CONFIG_REHEARSAL: '只编好每层的两队、换好信物就退回地图, 不点开始挑战(先看编得对不对)',
            self.CONFIG_SKIP_MAXED: '总分到了最高那档(S)的层不打',
            self.CONFIG_TOKENS: '按配队表给每队换信物(金色、紫色次数用完了换下一个); 关掉就用游戏里现在带的',
            self.CONFIG_SHOTS: '每层的编队、结算画面存到 screenshots/wastes',
        })
        self.add_first_run_alert('自动海墟会真的一层层开打, 金色、紫色信物一期每个只能用 2 次。'
                                 '第一次建议先勾「只编队不开打」, 看编得、信物换得对不对。')
        self.heads = HeadLibrary(learned_folder=LEARNED_FOLDER)
        self.results = []
        self.tokens = catalog()
        self.catalog = None
        self.roster = None
        self.options = None
        self.other_team = ()  # 正在编的那队之外, 另一队现在的人(点认不出的卡时别把他们挪过来)
        self.row_dy = {}  # 这层两队那一行比量坐标的版式往下挪了多少(怪物特性有抗性标签时整页下移, row_shift)
        self.map_refresh = None  # 地图左下读到的离刷新还有多久(存抗性时记过期时间)
        self.map_level_names = {}  # 点进海域详情前地图上认出的各层名字(核对点进来的是不是这层)
        self.gold_checked = False  # 这次打本看过信物一览上这期的金色了(第一层看一次)
        self.gold_learned = False  # 这次打本挨个点开读过金色了(读不出也不再读)
        self.rover_seen = None  # 角色列表上看到的漂泊者形态
        self.monsters_seen = {}  # 这次打本放大镜里读过的层 {层: {slot_id: (Monster, …)}}(重打这层不再读)

    # ---------------- 入口 ----------------

    def run(self):
        WWOneTimeTask.run(self)
        self.results = []
        self.planned = 0  # 这次排了几层(首页记「上次 x/y 层」)
        self.gold_checked = self.gold_learned = False
        self.rover_seen = None
        self.monsters_seen = {}
        self.info_set(self.name, '准备配队')
        try:
            jobs = self.prepare_jobs()
            if not jobs:
                self.log_info('没有要打的层', notify=True)
                return
            self.planned = len(jobs)
            for job in jobs:
                for attempt in range(1, LEVEL_TRIES + 1):
                    if attempt > 1:
                        self.log_info(f'{job.label} 重打(第 {attempt} 次)')
                    self.go_to_map(job.zone)  # 上一层没回到地图就在这补一下; 回不去会抛错停下(别后面几层全报找不到)
                    if not self.run_level(job, retry=attempt < LEVEL_TRIES):
                        break
        finally:
            self.report()

    def revive_action(self):
        return False  # 海墟里倒人不能传送回血

    # ---------------- 配队 ----------------

    def prepare_jobs(self):
        settings = load_settings()
        self.roster = load_roster()  # 「自动打本」用人里勾的人(三个本共用)
        self.catalog = build_catalog()
        self.options = plan_options(settings, MODE_WASTES)  # 全自动分析: 不看手选的队和信物(见 settings.for_style)
        self.log_info(f'自动海墟: {style_label(mode_style(settings, MODE_WASTES))}')
        self.tokens = catalog(self.options.wastes_gold)
        plan = plan_wastes(self.catalog, self.roster, self.options)
        jobs, notes = level_jobs(plan)
        for note in notes:
            self.log_info(note)
        for job in jobs:
            self.log_info(f'{job.label}: ' + '; '.join(self.pick_line(half, pick) for half, pick in job.picks.items()))
        return jobs

    def replan(self, job, why='重排'):
        """进了这层读到怪的抗性、海域特性(和这期的金色、漂泊者形态)以后重排一遍(手选的照旧), 取这一层的两队;
        和原来不一样的那半记一笔。"""
        plan = plan_wastes(self.catalog, self.roster, self.options)
        picks = {pick.key[2]: pick for pick in plan.picks if pick.key[1] == job.level}
        if not all(half in picks for half in WASTES_HALVES):
            return job
        for half in WASTES_HALVES:
            line = self.pick_line(half, picks[half])
            if half not in job.picks or self.pick_line(half, job.picks[half]) != line:
                self.log_info(f'{job.label} {why}: {line}')
        job.picks = picks
        return job

    def pick_line(self, half, pick):
        entry = pick.entry
        token = '不换'
        if pick.token is not None:
            gain = token_gain(pick.token, pick_damage(pick.candidate, self.roster))
            token = pick.token.name + (f'(伤害 x{gain:.2f})' if gain > 1.0 else '')
        return f'{WASTES_LABELS[half]} {team_zh(pick.order, entry.rover_form)} · {entry.title} · 信物 {token}'

    # ---------------- 读页面 ----------------

    def read_texts(self, frame=None):
        """整屏的字 -> [Text](2560 下的中心点)。"""
        k = self.width / REF_WIDTH
        boxes = self.ocr(0, 0, 1, 1, frame=frame, name='wastes_screen') or []
        return [Text((box.x + box.width / 2) / k, (box.y + box.height / 2) / k, box.name) for box in boxes]

    def read_page(self):
        self.next_frame()
        if self.in_team_and_world():
            return Page(PAGE_WORLD)
        title = _join(self.ocr(*TITLE_BOX, name='wastes_title'))
        kind = parse_page(title)
        if not kind and re.search(r'周期挑战|週期挑戰', title):
            kind = PAGE_PERIODIC
        if kind in ('', PAGE_DETAIL):
            panel = self.panel_title()
            if MODES_TITLE_RE.search(panel):
                kind = PAGE_MODES
            elif MONSTERS_TITLE_RE.search(panel):
                kind = PAGE_MONSTERS
        return Page(kind or PAGE_UNKNOWN)

    def panel_title(self):
        """叠在海域详情上的框的标题: 「共鸣模态临时切换」、「怪物详情」(放大镜)。标题(y≈166~172)比左上角标题那块
        (TITLE_BOX)低, 单独读(同深塔 formation.MODE_TITLE_BOX; 12-20 实机: 只看 TITLE_BOX 认不出, 开着的面板挡住后面的
        信物格)。"""
        return _join(self.ocr(*self.ref_box(MODE_TITLE_BOX), name='wastes_panel_title'))

    def wait_kind(self, kinds, time_out=8.0):
        page = self.wait_page(lambda item: item.kind in kinds, time_out=time_out)
        return page.kind if page is not None else None

    # ---------------- 进地图、找层 ----------------

    def go_to_map(self, zone=VIEW_GAP):
        """到冥歌海墟的地图: 已经在海墟里就关到地图; 不然开索拉指南 → 冥歌海墟 → 这段(禁忌海域 / 再生海域)的「前往」。"""
        for _ in range(4):
            kind = self.read_page().kind
            if kind == PAGE_MAP:
                return
            if kind in (PAGE_PICKER, PAGE_MODES, PAGE_MONSTERS):
                self.send_key('esc', after_sleep=1.2)
                continue
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            break
        self.info_set(self.name, '进冥歌海墟')
        self.open_book_periodic()
        if entry := self.ocr(*BOOK_LIST_BOX, match=WASTES_BOOK_TEXT, name='wastes_book_list'):
            self.click_box(entry[0], after_sleep=1.5)
        go = zone_go(self.read_texts(self.next_frame()), VIEW_FORBIDDEN if zone == VIEW_FORBIDDEN else VIEW_GAP)
        if go is None:
            self.capture('book_no_go')
            raise RuntimeError('周期挑战页没找到冥歌海墟的「前往」')
        self.click_ref(go.x, go.y, after_sleep=2)
        if self.wait_kind((PAGE_MAP,), time_out=60) is None:
            self.capture('unknown_no_map')
            raise RuntimeError('点了前往, 60 秒没进冥歌海墟地图')

    def read_map(self, frame, rows):
        """地图 -> MapView; 整屏读字漏掉的层号(压在锚的图上)在每个名字上面单独放大再读一遍。"""
        extra = []
        for name in map_names(rows):
            if any(LEVEL_RE.match(row.text) and NAME_BELOW[0] <= name.y - row.y <= NAME_BELOW[1]
                   and abs(name.x - row.x) <= 90 for row in rows):
                continue
            digit = self.read_level_digit(frame, name)
            if digit is not None:
                extra.append(Text(*digit_point(name), digit))
        return parse_map(rows + extra)

    def read_level_digit(self, frame, name):
        """名字上面那块放大三倍读层号: 先原样读, 读不出再只留白字(黑字白底)读。读不出 None。"""
        k = self.width / REF_WIDTH
        x1, y1, x2, y2 = (int(round(value * k)) for value in digit_box(name))
        crop = frame[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        if crop.size == 0:
            return None
        big = cv2.resize(crop, None, fx=3 / k, fy=3 / k, interpolation=cv2.INTER_CUBIC)
        white = 255 - cv2.threshold(cv2.cvtColor(big, cv2.COLOR_BGR2GRAY), 200, 255, cv2.THRESH_BINARY)[1]
        for image in (cv2.copyMakeBorder(big, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=(0, 0, 0)),
                      cv2.cvtColor(cv2.copyMakeBorder(white, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255),
                                   cv2.COLOR_GRAY2BGR)):
            for box in self.ocr(frame=image, name='wastes_level_digit') or []:
                if LEVEL_RE.match(box.name):
                    return box.name.strip()
        return None

    def open_level(self, job):
        """地图上找到这一层点船身, 进海域详情。返回地图上这层的名字(进去以后核对; 无尽湍渊是 ''), 没找到 None。"""
        lost = 0
        for _ in range(MAP_STEPS):
            frame = self.next_frame()
            rows = self.read_texts(frame)
            kind = parse_page(join([row for row in rows if row.y < 150 and row.x < 1075]))
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            if kind != PAGE_MAP:
                self.capture('unknown_not_map')
                return None
            view = self.read_map(frame, rows)
            self.map_refresh = view.refresh or self.map_refresh
            action, value = map_move(view, job.level)
            if action == 'wheel':
                self.wheel_at(MAP_WHEEL_POINT, value, settle=1.0)
                continue
            if action == 'lost':  # 这段里一层都没认出: 跳到别的段再跳回来, 就在这段开头了
                lost += 1
                if lost > MAP_LOST_MAX:
                    break
                action = 'down' if view.view == VIEW_FORBIDDEN else 'up'
            if action in ('up', 'down'):
                self.click_ref(*(MAP_UP if action == 'up' else MAP_DOWN), after_sleep=1.5)
                continue
            self.click_ref(*value, after_sleep=1.5)
            if self.wait_kind((PAGE_DETAIL,), time_out=6) == PAGE_DETAIL:
                self.map_level_names = dict(view.names)
                return view.names.get(job.level, '')
        self.capture('unknown_level_not_found')
        return None

    def close_detail(self):
        self.click_ref(*CLOSE_POINT, after_sleep=1.5)
        self.wait_kind((PAGE_MAP,), time_out=6)

    def read_detail(self):
        return parse_detail(self.read_texts(self.next_frame()))

    def look_monsters(self, job, detail):
        """「怪物特性」写「无」的半场(无尽湍渊, 怪各是各的属性): 点那行右头的放大镜开「怪物详情」, 两个页签都读, esc 关掉。
        返回 {半场: (Monster, …)}(没打开 / 没读到的半场不放)。12-21 用户: 无尽湍渊写着无, 其实有属性, 点放大镜看。"""
        halves = monster_halves(detail)
        if not halves:
            return {}
        self.click_ref(*magnifier_point(detail.halves[halves[0]]), after_sleep=1.0)
        opened = self.wait_kind((PAGE_MONSTERS,), time_out=4) == PAGE_MONSTERS
        found = {}
        try:
            if not opened:
                self.capture(f'{job.level}_monsters_not_opened')
                self.log_info(f'{job.label}: 怪物详情没打开, 当这层的怪不抗什么排')
                return {}
            for half in halves:
                frame = self.next_frame()
                for _ in range(2):
                    if monster_tab(frame) == half:
                        break
                    self.click_ref(*MONSTER_TABS[half], after_sleep=0.8)
                    frame = self.next_frame()
                if monster_tab(frame) != half:
                    logger.info(f'wastes {job.label}: 怪物详情没切到{WASTES_LABELS[half]}')
                    continue
                monsters = read_monsters(self.read_texts(frame), frame)
                if monsters:
                    found[half] = monsters
                    logger.info(f'wastes {job.label} {WASTES_LABELS[half]} 怪: '
                                + ', '.join(f'{monster.name}({ELEMENT_ZH.get(monster.element, "物理/没认出")})'
                                            for monster in monsters))
        finally:
            # 关掉(esc; 海域详情上按 esc 没反应): 没认出来、其实开着的也关, 不然挡住后面的编队
            for _ in range(2):
                if not opened and self.read_page().kind != PAGE_MONSTERS:
                    break
                self.send_key('esc', after_sleep=1.2)
                opened = False
        self.log_info(f'{job.label} 怪物详情: ' + '; '.join(f'{WASTES_LABELS[half]} {monsters_text(found.get(half))}'
                                                         for half in halves))
        return found

    # ---------------- 一层 ----------------

    def enter_level(self, job):
        """进这一层的海域详情, 核对点进来的就是这层(地图上的名字 = 详情里的名字)。返回 (Detail, 没进成的原因)。"""
        reason = '地图上没找到这一层'
        for _attempt in range(2):
            name = self.open_level(job)
            if name is None:
                return None, reason
            detail = self.read_detail()
            if not detail.halves:
                self.capture(f'{job.level}_unknown_detail')
                reason = '没读出海域详情'
            elif job.endless != detail.endless or (name and not same_level_name(
                    name, detail.name, [other for level, other in self.map_level_names.items() if level != job.level])):
                self.capture(f'{job.level}_unknown_wrong_level')
                reason = f'点进去的是「{detail.name}」, 不是这层(地图上是「{name or job.label}」)'
            else:
                return detail, ''
            self.log_info(f'{job.label}: {reason}, 回地图再找一次')
            self.close_detail()
        return None, reason

    def run_level(self, job, retry=False):
        """打一层。返回 True: 在场内没打成、已经点「返回海墟」离场, 要重打(retry 时才会); 别的(打完、记了失败)False/None。"""
        self.info_set(self.name, f'{job.label} 进海域详情')
        detail, reason = self.enter_level(job)
        if detail is None:
            self.record(job, '失败', reason)
            return
        self.row_dy = row_shift(detail)
        if any(self.row_dy.values()):
            logger.info(f'wastes {job.label}: team rows shifted {self.row_dy}')
        self.log_info(f'{job.label}({detail.name}): 总分 {detail.total} / 最高档 {detail.top_target}; '
                      + '; '.join(f'{WASTES_LABELS[half]} {resist_text(info.resisted)}'
                                  for half, info in detail.halves.items()))
        if self.config.get(self.CONFIG_SKIP_MAXED) and detail.maxed:
            self.record(job, '跳过', f'总分 {detail.total} 到了最高档')
            self.close_detail()
            return
        resist, features = resist_slots(job.level, detail), feature_slots(job.level, detail)
        monsters = self.monsters_seen.get(job.level) or monster_slots(job.level, self.look_monsters(job, detail))
        if monsters:
            self.monsters_seen[job.level] = monsters
        try:
            save_resist(resist, self.map_refresh, features=features, monsters=monsters)
        except OSError as e:
            logger.warning(f'wastes: save resist failed: {e}')
        self.options = replace(self.options, wastes_resist={**self.options.wastes_resist, **resist},
                               wastes_features={**self.options.wastes_features, **features},
                               wastes_monsters={**self.options.wastes_monsters, **monsters})
        if self.config.get(self.CONFIG_TOKENS) and not self.gold_checked:
            self.check_gold()
        self.replan(job, '按这层的怪重排')
        ok, reason = self.setup_level(job)
        if not ok and self.adopt_rover_form():
            self.replan(job, f'漂泊者现在是{ROVER_FORM_ZH.get(self.rover_seen, "")}, 重排')
            ok, reason = self.setup_level(job)
        self.capture(f'{job.level}_formation' if ok else f'{job.level}_formation_failed', always=not ok)
        if not ok:
            self.record(job, '失败', reason)
            self.close_detail()
            return
        if self.config.get(self.CONFIG_REHEARSAL):
            self.record(job, '编好了', '只编队不开打')
            self.close_detail()
            return
        try:
            entries = [ensure_local_copy(job.picks[half].entry) for half in WASTES_HALVES]
            overrides = build_overrides(entries)
        except Exception as e:  # noqa: BLE001 下载失败、两半同一队选了不同代码: 只跳过这层
            self.record(job, '失败', f'队伍代码准备不了: {e}')
            self.close_detail()
            return
        with use_team_code(self, overrides):
            outcome = self.fight_level(job)
        return self.finish_level(job, outcome, retry)

    def finish_level(self, job, outcome, retry=False):
        """打完(或没打成)回地图、记一笔。还在场内没打成(没开打起来、走不到开战点…): 「退出确认」点「返回海墟」离场,
        retry 时不记, 返回 True 让 run 重打这一层(视角不巧之类偶尔出的毛病, 重打一般就过了)。"""
        left = False
        if outcome is not True and self.read_page().kind == PAGE_WORLD:
            self.capture(f'{job.level}_stuck_in_arena')
            left = self.leave_arena()
        self.capture(f'{job.level}_result')
        result = self.back_to_map(job)
        if outcome is True:
            self.record(job, '打完', result_text(result))
        elif left and retry:
            self.log_info(f'{job.label} 没打成({outcome}), 点了「返回海墟」, 重打这一层')
            return True
        else:
            self.record(job, '失败', str(outcome))
        return False

    def setup_level(self, job):
        """两队编队、切模态、换信物。返回 (成没成, 原因)。"""
        for half in WASTES_HALVES:
            pick = job.picks[half]
            self.info_set(self.name, f'{job.label} {WASTES_LABELS[half]} 编队')
            ok, reason = self.set_team(half, pick)
            if not ok:
                return False, f'{WASTES_LABELS[half]}: {reason}'
        for half in WASTES_HALVES:
            ok, reason = self.set_modes_for(half, job.picks[half])
            if not ok:
                return False, f'{WASTES_LABELS[half]}: {reason}'
        if self.config.get(self.CONFIG_TOKENS):
            for half in WASTES_HALVES:
                pick = job.picks[half]
                ok, reason = self.set_token(half, pick, job.endless)
                if not ok:
                    return False, f'{WASTES_LABELS[half]}信物: {reason}'
        return True, ''

    # ---------------- 编队 ----------------

    def spots(self, half):
        """这队的队伍行、信物格、圆头像, 照这层的版式挪好。"""
        return team_spots(half, self.row_dy.get(half, 0))

    def read_team(self, half, frame=None):
        frame = frame if frame is not None else self.next_frame()
        return preview_names(read_preview(frame, self.heads.all_names(), self.heads, self.spots(half).circles))

    def set_team(self, half, pick):
        """点这队那一行打开(换到)这队的角色列表, 编成 pick 的三个人。"""
        spots = self.spots(half)
        self.click_ref(*spots.row, after_sleep=1.2)
        self.preview_centers = spots.circles
        other = WASTES_LOWER if half == WASTES_UPPER else WASTES_UPPER
        self.other_team = tuple(name for name in self.read_team(other) if name is not None)
        ok, reason = self.check_rover_form(pick)
        if not ok:
            return False, reason
        return self.set_formation(pick.order, pick.entry.rover_form)

    def check_rover_form(self, pick):
        """队里有漂泊者: 他那张卡的元素图标就是现在的形态, 和轴要的不一样就不打这层(形态只能在共鸣者界面切)。"""
        form = pick.entry.rover_form
        if ROVER not in pick.order or form is None:
            return True, ''
        hit, frame = self.find_card_scrolling(ROVER, self.heads.all_names())
        if hit is None:
            return False, '角色列表里没找到漂泊者'
        current = card_element(frame, hit)
        if current is not None:
            self.rover_seen = current
        if current is not None and current != form:
            now = ROVER_FORM_ZH.get(current) or ELEMENT_ZH.get(current, str(current))
            return False, f'漂泊者现在是{now}, 这队的轴要{ROVER_FORM_ZH.get(form, form)}(先在共鸣者界面切形态)'
        return True, ''

    def adopt_rover_form(self):
        """全自动分析: 编队时看到漂泊者现在的形态和排的队要的不一样 -> 以后按现在的形态排(要别的形态的队不排)。
        返回要不要重排这层(按配队表的照旧报错, 手选的队用户自己换形态)。"""
        seen = self.rover_seen
        if not self.options.tower_auto or seen is None or self.options.rover_form == seen:
            return False
        self.options = replace(self.options, rover_form=seen)
        return True

    def find_selected_by_slot(self, slot, current=None):
        """这队 slot 号位那张金框卡(穿着认不出的皮肤时拿掉他用): 海墟卡上的牌子写的是队伍「I」「II」不是号位;
        列表最前面是队伍一的人、再是队伍二的, 正在编的这队是金框、按号位排, 数前面几个号位有人就是第几张金框卡。"""
        current = tuple(current or (None, None, None))
        index = sum(1 for name in current[:slot] if name is not None)
        self.scroll_list_to_top()
        frame = self.next_frame()
        cards = sorted(selected_cards(frame, self.list_layout), key=lambda item: (round(item[1] / 40), item[0]))
        if index < len(cards):
            return card_click_point(frame, *cards[index], self.list_layout)
        return None

    def probe_unknown_cards(self, target, current, names, rover_form=None):
        """target 认不出(穿着素材里没有的皮肤): 挨个点列表里认不出的同元素卡, 看这队的圆圈里进来的是谁(同深塔)。
        海墟列表最前面是两队现在的人(另一队的是灰框, 点了会被挪过来), 这几张不点。"""
        if None not in current:
            return False
        slot = current.index(None)
        element = self.target_element(target, rover_form)
        self.log_info(f'列表里认不出{member_zh(target)}, 挨个点认不出的卡看看(可能穿了新皮肤)')
        self.scroll_list_to_top()
        frame = self.next_frame()
        grid = merge_cards(selected_cards(frame, self.list_layout), list_cards(frame, self.list_layout))
        protected = {(column_x, round(top / 40)) for column_x, top in
                     grid[:sum(1 for name in current if name is not None) + len(self.other_team)]}
        tried = 0
        for page in range(LIST_MAX_PAGES):
            frame = self.next_frame()
            for card in unknown_cards(frame, names, self.heads, element, self.card_check, self.list_layout):
                k = self.width / REF_WIDTH
                key = (round(card.card_left / k), round(card.card_top / k / 40))
                if page == 0 and key in protected:
                    continue
                if tried >= PROBE_MAX:
                    return False
                tried += 1
                outcome = self.probe_card(frame, card, slot, current, target, names)
                if outcome == 'hit':
                    return True
                if outcome == 'mess':
                    return False
            if not self.page_list_down(self.next_frame()):
                break
        return False

    def set_modes_for(self, half, pick):
        """双模态角色切到这支队用的模态: ✦ 打开「共鸣模态临时切换」, 点这队的页签, 再和深塔一样切(switch_modes)。"""
        if not pick.entry.play_modes:
            return True, ''
        self.click_ref(*MODE_BUTTON, after_sleep=1.2)
        opened = self.wait_kind((PAGE_MODES,), time_out=4) == PAGE_MODES
        try:
            if not opened:
                return self.modes_not_set(pick.entry, pick.order, '没打开共鸣模态切换面板')
            self.click_ref(*MODE_TABS[half], after_sleep=1.0)
            return self.switch_modes(pick.entry, pick.order, label=f'{WASTES_LABELS[half]} ')
        finally:
            # 关掉面板(esc; 海域详情上按 esc 没反应): 没认出来、其实开着的也关, 不然挡住后面的信物格
            for _ in range(2):
                if not opened and self.read_page().kind != PAGE_MODES:
                    break
                self.send_key('esc', after_sleep=1.2)
                opened = False

    # ---------------- 信物 ----------------

    def read_count(self, cell, frame):
        """次数那一小块放大三倍单独读(整屏读字常漏掉细的「1」)。读不出 None。"""
        k = self.width / REF_WIDTH
        x1, y1, x2, y2 = (int(round(value * k)) for value in cell.count_box)
        crop = frame[max(0, y1):y2, max(0, x1):x2]
        if crop.size == 0:
            return None
        big = cv2.resize(crop, None, fx=3 / k, fy=3 / k, interpolation=cv2.INTER_CUBIC)
        padded = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        return parse_count(_join(self.ocr(frame=padded, name='wastes_token_count')))

    def open_picker(self, half):
        self.click_ref(*self.spots(half).token, after_sleep=1.5)
        if self.wait_kind((PAGE_PICKER,), time_out=5) != PAGE_PICKER:
            return None
        frame = self.next_frame()
        return parse_picker(self.read_texts(frame)), frame

    def check_gold(self):
        """第一层编队以前: 打开上半的信物一览看这期的金色和记着的对不上(换期了 / 还没读过)就挨个读一遍,
        再按读到的排这层(不然换期第一天按上一期的金色挑)。看完 esc 回海域详情(不换信物)。一次打本只看一次。"""
        self.gold_checked = True
        self.info_set(self.name, '看这期的金色信物')
        opened = self.open_picker(WASTES_UPPER)
        if opened is None:
            self.log_info('没打开信物一览, 先按记着的金色排')
            if self.read_page().kind == PAGE_PICKER:
                self.send_key('esc', after_sleep=1.2)
            return
        picker, _frame = opened
        picker, _moved = self.show_gold_row(picker)
        if gold_stale(picker, self.tokens) and not self.gold_learned:
            self.learn_gold(picker)
        frame = self.next_frame()
        uses = self.read_uses(parse_picker(self.read_texts(frame)), frame)
        if uses:
            self.options = replace(self.options, wastes_uses={**self.options.wastes_uses, **uses})
            self.log_info('这期信物还剩: ' + '、'.join(f'{name} {count} 次' for name, count in uses.items()))
        self.send_key('esc', after_sleep=1.2)
        if self.wait_kind((PAGE_DETAIL,), time_out=4) != PAGE_DETAIL:
            logger.info('wastes check gold: not back on the detail page after esc')

    def read_uses(self, picker, frame):
        """信物一览这屏上金色、紫色(一期 2 次的)每个还剩几次 {全名: 次数}: 每格放大单读(整屏读字会把「1」漏掉/读成 0);
        读不出的不记(排的时候按 2 次, 换信物时再看)。"""
        uses = {}
        for token in self.tokens:
            if not token.limited or token.rank <= 0:
                continue
            cell = find_cell(picker, token, self.tokens)
            count = self.read_count(cell, frame) if cell is not None else None
            if isinstance(count, int) and 0 <= count <= LIMITED_USES:
                uses[token.name] = count
        return uses

    def learn_gold(self, picker):
        """金色信物这期的名字、说明(和记着的对不上: 换期了 / 还没读过): 挨个点开读, 存起来(配队表下次也按这个排)。
        内置里有的名字说明用内置的(游戏数据原文, 不怕读错字), 没有的用读到的。按格子的位置存。"""
        self.gold_learned = True
        others = [token for token in self.tokens if token.tier != GOLD]
        cells = sorted((cell for cell in picker.cells if cell.tier == GOLD), key=lambda cell: cell.column)
        gold = [('', '')] * (max((cell.column for cell in cells), default=-1) + 1)
        for cell in cells:
            self.click_ref(*cell.point, after_sleep=0.8)
            rows = self.read_texts(self.next_frame())
            right = [row for row in rows if row.x >= PICKER_TITLE_X]
            title = min((row for row in right if 170 <= row.y <= 260), key=lambda row: row.y, default=None)
            name = re.sub(r'\s', '', title.text) if title is not None else ''
            if name and find_token(name, others) is None and all(name != got for got, _desc in gold):
                gold[cell.column] = (name, known_desc(name) or picker_desc(rows))  # 还停在别的信物上 = 没点中, 不记
        if any(name for name, _desc in gold):
            save_gold(gold, self.map_refresh)
            self.tokens = catalog(gold)
            self.options = replace(self.options, wastes_gold=tuple(gold))
            self.log_info('这期的金色信物: ' + '; '.join(
                f'{token.name}({token.effect})' for token in self.tokens if token.tier == GOLD))

    def show_gold_row(self, picker):
        """金色那排被滚上去了(打开时停在现在带的那个上): 点滚动条上头, 重读。"""
        if any(cell.tier == GOLD for cell in picker.cells):
            return picker, None
        self.click_ref(*PICKER_TRACK_TOP, after_sleep=0.8)
        frame = self.next_frame()
        return parse_picker(self.read_texts(frame)), frame

    def set_token(self, half, pick, endless):
        """给这队换上配队表挑的信物: 次数用完了、没解锁的按自动的先后换下一个。返回 (成没成, 原因)。
        挑中的哪怕就是现在带的也点一次「携带」(信物格空着时, 打开默认选中的不一定是带着的; 带着的那个按钮也是「携带」)。"""
        opened = self.open_picker(half)
        if opened is None:
            return False, '没打开信物一览'
        picker, frame = opened
        current = find_token(picker.title, self.tokens)  # 打开时选中的一般是现在带的(只用来写日志)
        picker, moved = self.show_gold_row(picker)
        frame = moved if moved is not None else frame
        if gold_stale(picker, self.tokens) and not self.gold_learned:
            self.learn_gold(picker)
        planned = find_token(pick.token.name, self.tokens) if pick.token is not None else None  # 刚读过金色: 按名字对
        wanted = [planned] if planned is not None else []
        wanted += [token for token in preference(pick_damage(pick.candidate, self.roster), self.tokens)
                   if token not in wanted]
        chosen = None
        for token in wanted:
            cell = find_cell(picker, token, self.tokens)
            if cell is None:  # 这排没露出来: 金、紫在上头, 蓝、绿在下头
                self.click_ref(*(PICKER_TRACK_TOP if token.tier == GOLD else PICKER_TRACK), after_sleep=0.8)
                frame = self.next_frame()
                picker = parse_picker(self.read_texts(frame))
                cell = find_cell(picker, token, self.tokens)
            if cell is None:
                continue
            count = UNLIMITED if endless else self.read_count(cell, frame)
            if count is not None and count != UNLIMITED and count <= 0:
                continue
            self.click_ref(*cell.point, after_sleep=0.8)
            after = parse_picker(self.read_texts(self.next_frame()))
            selected = find_token(after.title, self.tokens)
            if selected != token and not (token.tier == GOLD and not token.title):
                logger.info(f'wastes token: clicked {token.name} but panel shows {after.title}')
                continue
            if not after.usable:
                self.log_info(f'{WASTES_LABELS[half]} {token.name}带不了({after.button})')
                continue
            chosen = token
            break
        if chosen is None:
            self.send_key('esc', after_sleep=1.2)
            return True, ''  # 一个都换不上: 用现在带的(不算失败)
        if pick.token is not None and chosen.name != pick.token.name:
            self.log_info(f'{WASTES_LABELS[half]} {pick.token.name}用不了了, 换成{chosen.name}')
        self.log_info(f'{WASTES_LABELS[half]} 带{chosen.name}' + ('(本来就是)' if chosen == current else ''))
        self.click_ref(*CARRY_POINT, after_sleep=1.5)
        if self.wait_kind((PAGE_DETAIL,), time_out=5) != PAGE_DETAIL:
            self.send_key('esc', after_sleep=1.2)
            if self.wait_kind((PAGE_DETAIL,), time_out=4) != PAGE_DETAIL:
                return False, '换完信物没回到海域详情'
        return True, ''

    # ---------------- 开打 ----------------

    def click_start(self):
        """右下「开启挑战」(没打过的层)/「再次挑战」(先确认在海域详情; 左边的「重置」不碰)。"""
        if self.read_page().kind != PAGE_DETAIL:
            return False
        buttons = self.ocr(*START_BOX, match=START_TEXT, name='wastes_start')
        if buttons:
            self.click_box(buttons[0], after_sleep=2)
        else:
            self.click_ref(*START_POINT, after_sleep=2)
        return True

    def start_dialog(self):
        """开打前后可能弹的确认框: 写着重置/清空/放弃的点取消, 别的记下来、截图、点确认。"""
        texts = self.ocr(*DIALOG_BOX, name='wastes_dialog') or []
        text = _join(texts)
        confirm = next((item for item in texts if re.match(r'^\s*(确认|確認|确定|確定)\s*$', item.name)), None)
        cancel = next((item for item in texts if re.match(r'^\s*取消\s*$', item.name)), None)
        if confirm is None or cancel is None:
            return False
        self.capture('dialog')
        button = cancel if DESTRUCTIVE_TEXT.search(text) else confirm
        self.log_info(f'确认框: {text} -> {button.name}')
        self.click_box(button, after_sleep=1.5)
        return True

    def fight_level(self, job):
        """点开始挑战 → 上半(找开战点按 F、打)→ 过图换下半的队接着打 → 结算。返回 True 或没打成的原因。"""
        self.info_set(self.name, f'{job.label} 开打')
        if not self.click_start():
            return '没点到开始挑战'
        self.reset_combat_state(f'wastes {job.label}')
        self.reset_fallen()
        started = time.time()
        fought = 0
        while time.time() - started < LEVEL_TIME_OUT:
            state = self.wait_arena_or_result()
            if state == 'result':
                return True if fought else '没打就出结算了'
            if state is None:
                self.capture(f'{job.level}_unknown_arena')
                return '没进场或没找到开战标记' if not fought else '没认出结算'
            fought += 1
            self.reset_fallen()
            # 上半打完去下半的漩涡也是这个标记, 常在镜头背后(arena_common.walk_to_marker)
            if state == 'marker' and not self.walk_to_marker(time_out=30):
                self.capture(f'{job.level}_marker_unreached', always=True)
                return '走不到开战标记'
            if not self.load_chars():
                return '认不出场上的队伍'
            loaded = tuple(char.__class__.__name__ for char in self.chars if char is not None)
            self.log_info(f'{job.label} 第 {fought} 段开打: ' + ', '.join(loaded))
            pressed_at = None
            if state == 'marker':
                put_opener_on_field(self)  # 站场的不是 1 号位(轴的起手)就先切回来
                pressed_at = self.press_start()  # 按了 F 看开起来了没有, 没开起来再按
                if pressed_at is None:
                    self.capture(f'{job.level}_not_started', always=True)
                    return '按了 F 挑战没开始'
            # 持宏队伍从启动轴第一格开始: 按了 F 就等够「F 之后等待(秒)」再开打(跟手动一样, 从开起来的那一下 F 算),
            # 没按 F 不用等
            note_program_f_press(self, now=pressed_at, pressed=pressed_at is not None)
            self.force_abyss_combat()
            self.lock_first_target()
            self.combat_loop()
        return '打太久了'

    def wait_arena_or_result(self, time_out=90):
        """等: 开战标记 'marker'; 计时在走(没标记直接开打) 'running'; 结算/回到海域详情 'result'; 超时 None。"""
        deadline = time.time() + time_out
        first = None
        while time.time() < deadline:
            self.next_frame()
            if self.find_start_marker():
                return 'marker'
            if self.in_team()[0]:
                if self.in_combat():
                    return 'running'
                remaining = self.get_abyss_remaining_time(force=True)
                if remaining is not None:
                    if first is None:
                        first = (time.time(), remaining)
                    elif first[1] - remaining >= 1:
                        return 'running'
            else:
                if self.read_page().kind in (PAGE_DETAIL, PAGE_MAP):
                    return 'result'
                if RESULT_TEXT.search(_join(self.ocr(*RESULT_BOX, name='wastes_result'))):
                    return 'result'
                self.start_dialog()
            self.sleep(0.4)
        return None

    def combat_loop(self):
        started = time.time()
        while time.time() - started < COMBAT_TIME_OUT:
            try:
                while self.in_combat():
                    char = self.get_current_char()
                    if char is None:
                        break
                    char.perform()
            except TeamChangedException:
                self.log_info('换队了(上半打完过图到下半)')
                self.chars = [None, None, None]
                self.reset_fallen()
                note_program_f_press(self, pressed=False)  # 下半的持宏队伍从启动轴第一格开始(没按 F, 不用等怪)
                self.lock_first_target()
                continue
            except CharDeadException as e:
                self.log_info('有角色倒下')
                self.note_fallen(e, dead=True)
            except NotInCombatException as e:
                logger.info(f'wastes combat out of combat: {e}')
                self.note_fallen(e)  # 切人 10 秒没切上: 多半倒了, 这一局不再切他
            if self.in_team()[0] and (self.get_abyss_remaining_time(force=True) or 0) > 0 and self.in_combat():
                self.force_abyss_combat()
                continue
            break
        self.combat_end()

    def leave_arena(self):
        """还在场内(没打成): esc 弹「退出确认」, 点「返回海墟」(清空这次的进度、结束挑战; 「重新挑战」不点)。
        刚进场按的 esc 游戏不理(12-21 实机): 没弹框、右边队伍还看得见(框开着时看不见)就再按, 最多 EXIT_PRESSES 次。
        弹了别的(或这个框读不出字)关掉, 返回 False(12-21 以前照深塔找「返回」认不出这个框, 关了以后回不到地图)。
        按 esc 前先记成脱战: 框挡住队伍 HUD, 还记着在打的话, 按键后的等待(sleep_check)会当脱战抛出来、任务直接停
        (12-20 矩阵重开实机撞过, 见 MatrixTask.pause_combat_checks)。"""
        self.reset_to_false(reason='wastes exit dialog: leave')
        for _ in range(EXIT_PRESSES):
            self.send_key('esc', after_sleep=1.5)
            button = self.wait_until(lambda: exit_button(self.ocr(*DIALOG_BOX, name='wastes_exit')), time_out=3)
            if button:
                self.log_info('离开场内: 「退出确认」点「返回海墟」(这次打的进度清掉)')
                self.click_box(button, after_sleep=2)
                return True
            if not self.in_team_and_world():
                self.capture('unknown_exit_dialog')
                self.send_key('esc', after_sleep=1.0)  # 弹了别的(或这个框读不出字): 关掉, 不乱点
                return False
            self.log_info('按了 esc 没弹「退出确认」(还在场内), 再按')
        self.capture('unknown_exit_dialog')  # 按了几次都没弹: 不再按(再按弹出来的框就留在那了)
        return False

    def back_to_map(self, job):
        """打完回地图: 结算页(「挑战结束」)记下分数、点「返回海墟」(esc 在那页没用; 不点「继续挑战」: 下一层按配队表
        从地图进, 进去先编队、换信物), 处理覆盖/离开确认框, 回到海域详情再关到地图。返回读到的结算(没读到 None)。"""
        result = None
        for _ in range(20):
            kind = self.read_page().kind
            if kind == PAGE_MAP:
                return result
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            if kind == PAGE_WORLD:
                self.sleep(1)
                continue
            page = parse_result(self.read_texts(self.frame))
            if page is not None:
                if result is None:
                    result = self.settle_result(page)
                    self.log_info(f'{job.label} 结算: {result_text(result) or "没读到分数"}')
                self.click_ref(*page.back, after_sleep=2)
                continue
            if self.handle_result_dialogs() or self.start_dialog():
                continue
            buttons = self.ocr(*RESULT_BOX, match=RETURN_TEXT, name='wastes_return')
            if buttons:
                self.click_box(buttons[-1], after_sleep=2)
                continue
            self.capture(f'{job.level}_unknown_after_result')
            self.send_key('esc', after_sleep=1.5)
        self.capture(f'{job.level}_unknown_no_map')
        return result

    def settle_result(self, first):
        """结算页的分有往上滚的动画: 隔 RESULT_READ_INTERVAL 秒再读, (补过没读到的项)两次一样才算数, 最多等
        RESULT_SETTLE_TIME 秒; 等不到就用最后读到的。"""
        deadline = time.time() + RESULT_SETTLE_TIME
        last = first
        while time.time() + RESULT_READ_INTERVAL <= deadline:
            self.sleep(RESULT_READ_INTERVAL)
            current = parse_result(self.read_texts(self.next_frame()))
            if current is None:  # 结算页没了(被按过去了)
                return last
            merged = merge_result(current, last)
            if result_settled(last, merged):
                return merged
            last = merged
        logger.info(f'wastes result: not settled in {RESULT_SETTLE_TIME}s, using {result_text(last)}')
        return last

    # ---------------- 记录 ----------------

    def record(self, job, status, reason=''):
        teams = ' / '.join(team_zh(pick.order, pick.entry.rover_form) for pick in job.picks.values())
        self.results.append((job.label, teams, status, reason))
        self.log_info(f'{job.label} {status}' + (f': {reason}' if reason else ''))
        self.info_set(job.label, f'{status} {reason}'.strip())

    def report(self):
        if not self.results:
            return
        done = sum(1 for _label, _team, status, _reason in self.results if status in ('打完', '编好了', '跳过'))
        summary = f'自动海墟结束: {done}/{len(self.results)} 层'
        self.info_set(self.name, summary)
        save_last_run(MODE_WASTES, self.results, self.planned, bool(self.config.get(self.CONFIG_REHEARSAL)))
        self.log_info(summary + '\n' + '\n'.join(
            f'  {label} {team} {status} {reason}'.rstrip() for label, team, status, reason in self.results),
            notify=True)

    def capture(self, tag, always=False):
        """存一张当前画面(打开「存过程截图」才存; 认不出的画面、编队没成的总是存)。"""
        always = always or 'unknown' in tag or tag.startswith(('book_', 'dialog'))
        if not (self.config.get(self.CONFIG_SHOTS) or always):
            return None
        frame = self.frame
        if frame is None:
            return None
        try:
            os.makedirs(CAPTURE_FOLDER, exist_ok=True)
            path = os.path.join(CAPTURE_FOLDER, f'{time.strftime("%Y%m%d_%H%M%S")}_{tag}.png')
            ok, data = cv2.imencode('.png', frame)
            if ok:
                data.tofile(path)
                return path
        except Exception as e:  # noqa: BLE001 截图失败不影响打本
            logger.warning(f'wastes capture failed: {e}')
        return None
