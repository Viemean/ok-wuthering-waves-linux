"""自动深塔: 按「自动打本」页的配队, 进深境区一层层编队、开打、结算, 打完回层列表接着打下一层。

界面流程(12-08 实机):
  大世界 → 索拉指南(F2) → 周期挑战(左边第 3 个页签) → 逆境深塔 → 深境区「前往」(传送进深境区)
  → 选塔页(残响/深境/回音之塔, 左下「离开深境区」) → 点塔 → 层列表(标题「深境区 · X之塔」, 右下 重置 / 挑战开始)
  → 点层 → 挑战开始 → 编队页(标题「X之塔 · 第N层」, 左边角色列表, 右下预览三人和「开启挑战」)
  → 编队(src/endgame/formation.py 认卡片和预览) → 开启挑战
  → 场内: 关说明弹窗、走到开战标记、按 F(记成玩家按的, 持宏队伍从启动轴开打)、打到出结算
  → 结算页(12-08 用户截图): 标题「挑战成功」/「挑战失败」, 下面三条印记条件, 左下「返回深塔」, 右下
    中间层打完是「继续挑战」(下写「即将前往深境之塔-第3层」)、最后一层打完和打输了是「再次挑战」(旁边「调整阵容」开关)。
    esc 关不掉这一页。成功点「返回深塔」(下一层要换队, 照常从层列表进); 输了按次数点「再次挑战」, 用完点「返回深塔」
  → 回到层列表打下一层; 一座塔打完 esc 回选塔页进下一座

每层用配队里那份轴: 打之前把这一层的队伍代码覆盖挂到任务上(工坊才有的先下到存档), 打完撤掉,
configs/custom_teams 一个文件都不动。不从任务页启动, 从「自动打本」页的「开始自动深塔」启动。
两种打法(「自动打本」页每个本各选各的, settings.mode_style): 按配队表 = 照配队表(手选的照用), 原来的排法;
全自动分析(prepare_auto) = 不看手选的: 先看每层的印记、怪的属性和深境干扰(这期读过就用存的), 再到编队页读每人剩的疲劳,
没满印记的层放在一起排队(主C不逆抗性、命座高的先上, 见 tower_model)。
"""
import datetime
import os
import re
import time
from dataclasses import replace

import cv2
import win32api
import win32con
import win32gui

from ok import Logger, PostMessageInteraction
from src.endgame.axis_catalog import MODE_TOWER, build_catalog
from src.endgame.characters import (
    DUAL_MODES, ELEMENT_ZH, ROVER, ROVER_FORM_ZH, char_info, member_zh, mode_by_team,
)
from src.endgame.formation import (
    LEARNED_FOLDER, LIST_SCROLL_POINT, MODE_BUTTON, MODE_TITLE_BOX, PREVIEW_CENTERS, REF_WIDTH, SCROLLBAR_END_SLACK,
    TOWER_LIST, HeadLibrary, badge_box, card_click_point, card_crop, card_element, card_insufficient,
    fatigue_mask_image, fatigue_ocr_image, find_card, is_selected_card, level_box, list_scrollbar, list_signature,
    mode_icon_point, mode_label_box, mode_selected_side, parse_level, parse_mode_label, parse_tower_fatigue,
    plan_team_changes, preview_names, read_preview, read_record_team, same_list, scan_cards, scrollbar_page_down,
    selected_cards, tower_fatigue_arrow, tower_fatigue_boxes, unknown_cards,
)
from src.endgame.last_runs import save_last_run
from src.endgame.matrix_run import settle_unseen
from src.endgame.planner import (
    COPY_NONE, COPY_TOWERS, TOWER_FATIGUE, TOWER_LABELS, TOWER_LEFT, TOWER_MIDDLE, TOWER_ORDER, TOWER_RIGHT,
    plan_tower, tower_floors,
)
from src.endgame.roster import load_roster
from src.endgame.settings import is_auto, load_settings, mode_style, plan_options, style_label, tower_copy
from src.endgame.team_code import (
    build_overrides, ensure_local_copy, note_program_f_press, put_opener_on_field, use_team_code,
)
from src.endgame.tower_model import TeamFit
from src.endgame.tower_run import (
    NEW_RECORD_MARKS, OLD_RECORD_MARKS, PAGE_FLOORS, PAGE_FORMATION, PAGE_OTHER_ZONE, PAGE_PERIODIC, PAGE_SELECT,
    PAGE_UNKNOWN, PAGE_WORLD, RESULT_FAILED, RESULT_MARKS, RESULT_SUCCESS, Page, effect_slot, floor_jobs, gold_marks,
    load_effects, parse_reset, parse_title, read_floor, read_result, save_effects, towers_in,
)
from src.task.BaseCombatTask import BaseCombatTask, CharDeadException, NotInCombatException, TeamChangedException
from src.task.WWOneTimeTask import WWOneTimeTask
from src.task.arena_common import START_MARKER_BOX, FallenWatch, StartCheck
from src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

# ---- 界面位置(相对坐标, 2560x1440 实机量的) ----
TITLE_BOX = (0.0, 0.0, 0.42, 0.10)  # 左上角标题
LEAVE_ZONE_BOX = (0.03, 0.85, 0.30, 0.97)  # 选塔页左下「离开深境区」
BOOK_TAB_X = 0.039  # 索拉指南左边一排页签
BOOK_TAB_YS = (0.424, 0.299, 0.549, 0.178, 0.674, 0.799)  # 周期挑战一般是第 3 个(0.424), 找不到挨个点
BOOK_LIST_BOX = (0.09, 0.12, 0.36, 0.45)  # 周期挑战页左边: 逆境深塔 / 冥歌海墟 / 终焉矩阵
BOOK_PANEL_BOX = (0.36, 0.12, 0.99, 0.97)  # 右边各区的卡片和「前往」
TOWER_LABEL_BOX = (0.10, 0.06, 0.90, 0.16)  # 选塔页三座塔的名字
TOWER_FALLBACK_X = {TOWER_LEFT: 0.232, TOWER_MIDDLE: 0.5, TOWER_RIGHT: 0.768}
TOWER_CLICK_Y = 0.5  # 点塔身(名字正下方)
TOWER_COUNT_BOX = (0.20, 0.57, 0.95, 0.65)  # 塔身旁的「12/12」
TOWER_COUNT_OFFSET = 0.07  # 「12/12」左边在塔名中心往右这么多(画面宽的比例)
TOWER_COUNT_MAX_OFF = 0.1  # 离那儿再远就不是这座塔的(三座塔隔约 0.27 宽): 本塔的没读出来, 不拿隔壁塔的数
FLOOR_CLICK_X = 0.13
FLOOR_ROW_YS = {1: 0.213, 2: 0.356, 3: 0.497, 4: 0.639}
PANEL_BOX = (0.40, 0.13, 0.95, 0.82)  # 层列表右边: 深境干扰、挑战目标、挑战对象(怪)
RESET_BOX = (0.0, 0.08, 0.16, 0.17)  # 选塔页左上「距周期重置 21天0小时」
EFFECT_REFRESH_FALLBACK = datetime.timedelta(days=3)  # 没读出离重置多久: 存 3 天, 过了再读
FULL_MARKS = '三个印记都拿了'
LOW_LEVEL_GAP = 10  # 全自动分析: 比练得最高的低这么多级以上的当没练, 不上场
MARK_XS = (0.1008, 0.1313, 0.1617)  # 层列表每行三个印记
MARK_HALF = (0.0117, 0.0194)  # 量印记的小块(半宽, 半高)
MARK_LIT = 0.09  # 小块里亮像素(>200)占比: 实测点亮的 0.18
START_BOX = (0.55, 0.86, 0.98, 0.97)  # 右下「挑战开始」「开启挑战」
FLOORS_START_FALLBACK = (0.832, 0.912)
FORMATION_START_FALLBACK = (0.80, 0.912)
RESULT_TEXT_BOX = (0.15, 0.08, 0.85, 0.55)
RESULT_TITLE_BOX = (0.4, 0.24, 0.6, 0.36)  # 只框「挑战成功 / 失败 / 结束」那几个字(海墟的也在这): 打的时候看, 要快
RESULT_BUTTON_BOX = (0.10, 0.55, 0.95, 0.98)
RESULT_RETURN_POINT = (0.37, 0.853)  # 结算页「返回深塔」(12-08 截图), 字没认到时点这儿
RESULT_BUTTON_STILL = 0.002  # 结算页的按钮边淡入边往上滑: 两次读到的位置差这么多以内算停稳了
RESULT_BUTTON_CLICKS = 3  # 点完按钮还在就再点, 最多点这么多下
DIALOG_BOX = (0.2, 0.25, 0.8, 0.75)
PAUSE_MENU_BOX = (0.05, 0.25, 0.95, 0.95)  # 场内 esc 出来的菜单(「返回」「重新挑战」)

LEAVE_TEXT = re.compile(r'离开(深境区|稳定区|实验区|超载区)')
FLOORS_START_TEXT = re.compile(r'挑战开始|挑戰開始')  # 层列表右下: 只是进编队页, 不花疲劳
FORMATION_START_TEXT = re.compile(r'开启挑战|開啟挑戰|开始挑战|開始挑戰')  # 编队页右下: 真开打
DEEP_ZONE_TEXT = re.compile(r'^\s*深境区\s*$')
ZONE_TITLE_TEXT = re.compile(r'^\s*(深境区|超载区|实验区|稳定区)\s*$')
GO_TEXT = re.compile(r'^\s*前往\s*$')
TOWER_BOOK_TEXT = re.compile(r'逆境深塔')
TOWER_NAME_TEXT = re.compile(r'(残响|深境|回音)之塔')
COUNT_TEXT = re.compile(r'(\d{1,2})\s*/\s*(\d{1,2})')
RETURN_TEXT = re.compile(r'^\s*(返回深塔|确认成绩|確認成績)\s*$')  # 结算页回层列表(重打有成绩的层只有「确认成绩」)
RETRY_TEXT = re.compile(r'重新挑战|重新挑戰|再次挑战|再次挑戰')
EXIT_TEXT = re.compile(r'^\s*(返回深塔|返回|退出挑战|退出挑戰|退出|离开|離開|放弃挑战|放棄挑戰)\s*$')
OVERWRITE_TEXT = re.compile(r'覆盖|覆蓋')
MODE_TITLE_TEXT = re.compile(r'共鸣模态|共鳴模態')
MODE_TRIES = 4  # 切一个人的模态最多看几次(点三次)
BADGE_TEXT = re.compile(r'^\s*([123])\s*$')
CONFIRM_TEXT = re.compile(r'^\s*(确认|確認|确定|確定)\s*$')
LEAVE_DIALOG_TEXT = re.compile(r'离开|離開|返回|退出|结束挑战|結束挑戰|放弃|放棄|重新挑战|重新挑戰|再次挑战|再次挑戰')
CANCEL_TEXT = re.compile(r'^\s*(取消|不覆盖|不覆蓋)\s*$')
TOWER_WORDS = {TOWER_LEFT: '残响', TOWER_MIDDLE: '深境', TOWER_RIGHT: '回音'}

# 角色列表翻页点右边的滚动条(12-08 编队页原图量的, 2560 下): 细线 x 989~994、y 272~1239(灰度 226), 滑块宽一点
# (x 987~996, 灰度 190), 和矩阵的不在一个地方。点在滑块下面, 滑块下沿跳到点的地方(和矩阵一样)。
# 不用滚轮: 后台发的滚轮游戏按真实鼠标在哪找该滚的控件, 鼠标不在列表上就不滚; 认不出滚动条时才退回滚轮
LIST_SCROLLBAR_X = 992  # 点这一列(细线和滑块的中间)
LIST_SCROLLBAR_THUMB_XS = (987, 996)  # 滑块左右沿(含)
LIST_SCROLLBAR_TRACK_XS = (989, 994)  # 细线左右沿(含)
LIST_SCROLLBAR_SPAN = (272, 1239)
LIST_SETTLE = 0.6  # 点了滚动条等列表停稳
LIST_PAGE_NOTCHES = 15  # (退回滚轮时)往下翻一页的格数: 一格约 35 像素(2560 下), 一页 ≈2 行, 每张卡总有一页整张露出来
LIST_TOP_NOTCHES = 30  # (退回滚轮时)回到列表顶一次滚这么多格, 滚到不动为止
LIST_MAX_PAGES = 12
PROBE_MAX = 12  # 认不出的卡最多点几张(找一个人)
PROBE_LEARN_SCORE = 0.70  # 预览认得这么准才把卡面记成他(预览实测 0.79~0.95)
PROBE_LEARN_MARGIN = 0.20
WHEEL_INTERVAL = 0.02  # 滚轮一格一条消息(一条带大 delta 游戏不认), 发得太密会丢
COMBAT_TIME_OUT = 360  # 一层最多打多久(深境区一层限时 4~5 分钟)
CAPTURE_FOLDER = os.path.join('screenshots', 'tower')


def _join(texts):
    return ''.join(text.name for text in sorted(texts or [], key=lambda item: (round(item.y / 20), item.x)))


class TowerTask(StartCheck, FallenWatch, WWOneTimeTask, BaseCombatTask):
    CONFIG_RETRY = '失败重试次数'
    CONFIG_REHEARSAL = '只编队不开打'
    CONFIG_FULL = '满印记的层也打'
    CONFIG_ONLY = '只打这些层'
    CONFIG_SHOTS = '存过程截图'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动深塔'
        self.description = '按「自动打本」页的配队, 自动进深境区逐层编队、开打、结算'
        self.icon = task_icon('nightmare')
        self.visible = False  # 从「自动打本」页启动, 任务页不列
        self.default_config.update({
            self.CONFIG_RETRY: 1,
            self.CONFIG_REHEARSAL: False,
            self.CONFIG_FULL: False,
            self.CONFIG_ONLY: '',
            self.CONFIG_SHOTS: False,
        })
        self.config_description.update({
            self.CONFIG_RETRY: '一层打输了再打几次, 用完跳过这层',
            self.CONFIG_REHEARSAL: '只进塔、编好每层的队就退回, 不点开启挑战(先看编得对不对)',
            self.CONFIG_FULL: '三个印记都拿了的层默认跳过; 勾上照样重打(成绩不如原来时不覆盖)',
            self.CONFIG_ONLY: '空 = 配队里的层都打; 填「深境3, 残响4」只打这几层',
            self.CONFIG_SHOTS: '每层的编队、结算画面存到 screenshots/tower',
        })
        self.add_first_run_alert('自动深塔会真的进深境区一层层开打, 打一层扣一次疲劳(这期内不会恢复, 重置那层才返还)。'
                                 '第一次建议先勾「只编队不开打」, 看每层编得对不对。')
        self.heads = HeadLibrary(learned_folder=LEARNED_FOLDER)
        self.results = []

    # 角色列表和预览的布局: 深塔编队页的; 自动海墟借编队这几个方法时换成海域详情页的
    list_layout = TOWER_LIST
    preview_centers = PREVIEW_CENTERS
    scrollbar_x = LIST_SCROLLBAR_X
    scrollbar_thumb_xs = LIST_SCROLLBAR_THUMB_XS
    scrollbar_track_xs = LIST_SCROLLBAR_TRACK_XS
    scrollbar_span = LIST_SCROLLBAR_SPAN
    list_scroll_point = LIST_SCROLL_POINT
    card_check = staticmethod(card_insufficient)  # 卡上看疲劳够不够
    overwrote = None  # 上一次问覆不覆盖原纪录: True 覆盖了, False 留了原来的, None 没问
    _over_checked = 0.0  # 上一次替宏看结算页的时刻(fight_over)
    list_frames = {}  # 这一趟看到的层列表画面 {塔: 画面}(scan_floors 存, record_teams 认记录队)

    # ---------------- 入口 ----------------

    def run(self):
        WWOneTimeTask.run(self)
        self.results = []
        self.planned = 0  # 这次排了几层(首页记「上次 x/y 层」)
        self.info_set('自动深塔', '准备配队')
        try:
            settings = load_settings()
            self.log_info(f'自动深塔: {style_label(mode_style(settings, MODE_TOWER))}')
            jobs = self.prepare_auto(settings) if is_auto(settings, MODE_TOWER) else self.prepare_jobs(settings)
            if not jobs:
                self.log_info('没有要打的层', notify=True)
                return
            self.planned = len(jobs)
            self.run_jobs(jobs)
        finally:
            self.report()

    def revive_action(self):
        # 深塔里倒人不能传送回血; 交给结算(全倒 = 挑战失败)
        return False

    # ---------------- 配队 ----------------

    def prepare_jobs(self, settings):
        """按配队表: 照页面存的选项重排一遍深塔配队(和页面上看到的一样), 返回要打的层。"""
        roster = load_roster()  # 「自动打本」用人里勾的人(三个本共用)
        jobs = self.planned_jobs(plan_tower(build_catalog(), roster, plan_options(settings, MODE_TOWER)))
        for job in jobs:
            issues = '; '.join(job.pick.issues)
            self.log_info(f'{job.label}: {job.team_label} · {job.pick.entry.title}'
                          + (f'(注意: {issues})' if issues else ''))
        return jobs

    def planned_jobs(self, plan):
        jobs, notes = floor_jobs(plan)
        only = self.only_floors()
        if only:
            jobs = [job for job in jobs if (job.tower, job.floor) in only]
        for note in notes:
            self.log_info(note)
        return jobs

    def prepare_auto(self, settings):
        """全自动分析: 看哪些层没满印记、那几层是什么怪, 读每人剩的疲劳, 要打的层放在一起排队(tower_model)。
        哪样没读到就照没读到的排: 没看印记 = 照复写的选项打, 没读疲劳 = 当每人都是满的, 没读怪 = 那层不看抗性。"""
        roster, effects = load_roster(), load_effects()
        floors = fatigue = form = None
        held = {}
        try:
            floors, effects = self.scan_floors(settings, effects)
            if not floors:
                return []
            fatigue, form = self.scan_fatigue(min(floors, key=lambda floor: floor.cost), roster)
            held = self.record_teams(floors, fatigue)
        except Exception as e:  # noqa: BLE001 读到哪算哪
            logger.warning(f'tower: scan failed: {e}')
            self.log_info(f'开打前没读全({e}), 没读到的照原来的排')
        options = replace(plan_options(settings, MODE_TOWER, tower_effects=effects), rover_form=form)
        if floors is not None:
            options = replace(options, tower_copy=COPY_NONE)  # 打哪几层是照印记看出来的
        jobs = self.planned_jobs(plan_tower(build_catalog(), roster, options, floors=floors, fatigue=fatigue, held=held))
        for job in jobs:
            fit = TeamFit(job.pick.candidate, roster).describe(effects.get(effect_slot(job.tower, job.floor)))
            self.log_info(f'{job.label}: {job.team_label} · {job.pick.entry.title}({fit})')
        return jobs

    def scan_floors(self, settings, effects):
        """进塔看要打哪几层: 没满三个印记的(勾了「满印记的层也打」就都打, 复写的不重打); 那几层是什么怪、什么干扰这期没读过的
        点开看右边(只是选中那层看说明, 不点挑战开始), 存到周期重置。返回 ([TowerFloor], {位置: FloorEffect})。"""
        self.info_set('自动深塔', '看每层的印记和怪')
        self.list_frames = {}
        self.go_to_tower_select()
        refresh = parse_reset(_join(self.ocr(*RESET_BOX, name='tower_reset'))) or EFFECT_REFRESH_FALLBACK
        redo, only, copied = bool(self.config.get(self.CONFIG_FULL)), self.only_floors(), tower_copy(settings)
        effects, todo = dict(effects), []
        for tower in TOWER_ORDER:
            floors = [floor for floor in tower_floors((tower,)) if not only or (tower, floor.floor) in only]
            if not floors or (not redo and self.tower_full(tower)):
                continue
            if not self.enter_tower(tower):
                todo += floors  # 打的时候再进一次
                continue
            marks = self.floor_marks()
            self.list_frames[tower] = self.frame
            full = {floor for floor in floors if marks[floor.floor] >= len(MARK_XS)}
            if redo:
                full = {floor for floor in full if tower in COPY_TOWERS and floor.floor <= copied}
            floors = [floor for floor in floors if floor not in full]
            unread = [floor for floor in floors if effect_slot(tower, floor.floor) not in effects]
            for floor in unread:
                effect = self.read_floor_panel(floor.floor)
                if effect.enemies or effect.text:
                    effects[effect_slot(tower, floor.floor)] = effect
            if unread:
                save_effects(effects, refresh)
            for floor in floors:
                effect = effects.get(effect_slot(tower, floor.floor))
                self.log_info(f'{floor.label} 印记 {marks[floor.floor]}/{len(MARK_XS)}, '
                              + (effect.summary() if effect is not None else '没读到怪和干扰'))
            todo += floors
            self.back_to_select()
        return todo, effects

    def read_floor_panel(self, floor):
        """层列表点一层, 读右边: 怪的属性、深境干扰。一只怪都没读到就再读一次(面板切过去要一会儿)。"""
        self.click_relative(FLOOR_CLICK_X, FLOOR_ROW_YS[floor], after_sleep=1.0)
        for attempt in range(2):
            frame = self.next_frame()
            effect = read_floor(self.ocr(*PANEL_BOX, frame=frame, name='tower_panel'), frame)
            logger.info(f'tower floor {floor}: {effect}')
            if effect.enemies:
                break
            self.sleep(0.8)
        return effect

    def scan_fatigue(self, floor, roster):
        """进 floor(要打的层里扣得最少的: 连它都不够的人哪层也打不了)的编队页读角色列表, 读完退回选塔页。
        返回 ({类名: 剩几点疲劳}, 漂泊者现在的形态); 进不去 (None, None)。"""
        self.info_set('自动深塔', '读角色疲劳')
        reason = '' if self.back_to_select() and self.enter_tower(floor.tower) else '进不了这座塔'
        reason = reason or self.enter_formation(floor.tower, floor.floor)
        try:
            if reason:
                self.log_info(f'没能去{floor.label}的编队页读疲劳({reason}), 当每人都是满的')
                return None, None
            return self.read_list(floor.cost, roster)
        finally:
            self.back_to_select()

    def record_teams(self, floors, fatigue):
        """要打的层现在的记录是谁打的 {TowerFloor: (类名, …)}: 他们重打自己那层不再扣疲劳, 排队的时候要算上。
        只在疲劳不满的人里认: 打过记录的都扣过, 认得快也不容易认错。"""
        used = [name for name, value in (fatigue or {}).items() if value < TOWER_FATIGUE and self.heads.has(name)]
        held = {}
        for floor in floors if used else ():
            frame = self.list_frames.get(floor.tower)
            team = read_record_team(frame, floor.floor, used, self.heads) if frame is not None else ()
            if team:
                held[floor] = team
                self.log_info(f'{floor.label} 现在的记录是 {"/".join(member_zh(name) for name in team)} 打的, 重打不再扣疲劳')
        self.list_frames = {}
        return held

    def read_list(self, cost, roster):
        """编队页的角色列表从头翻到尾: 每人剩几点疲劳(卡上写的是打这层, 扣 cost 点)、练到几级、漂泊者现在的形态。
        没练的记 0(不上场); 翻到了底, 角色库里有、列表上没看到的也记 0(疲劳不够的卡灰着, 认不出来)。"""
        names, k = self.heads.all_names(), self.width / REF_WIDTH
        fatigue, levels, seen, unknown, form, complete = {}, {}, set(), set(), None, False
        self.scroll_list_to_top()
        frame = self.next_frame()
        for _ in range(LIST_MAX_PAGES):
            for card in scan_cards(frame, names, self.heads, self.card_check, self.list_layout):
                if not card.name:
                    if not card.insufficient:
                        unknown.add(card_element(frame, card))
                    continue
                seen.add(card.name)
                column_x, top = card.card_left / k, card.card_top / k
                if card.name == ROVER and form is None:
                    form = card_element(frame, card)
                if card.insufficient:
                    fatigue[card.name] = 0
                elif card.name not in fatigue:
                    value = self.read_fatigue(frame, column_x, top, cost)
                    if value is not None:
                        fatigue[card.name] = value
                if card.name in levels and levels[card.name] >= max(levels.values()) - LOW_LEVEL_GAP:
                    continue  # 前一页读过等级, 是练了的
                level = self.read_level(frame, column_x, top)
                if level is not None:  # 前后两页都看得到的取高的(少读一位数的是读错)
                    levels[card.name] = max(level, levels.get(card.name, 0))
            bar = self.list_bar(frame)
            if bar is not None and scrollbar_page_down(bar, self.scrollbar_span) is None:
                complete = True  # 滑块到底了
                break
            if not self.page_list_down(frame):
                break
            frame = self.next_frame()
        self.scroll_list_to_top()
        line = max(levels.values(), default=0) - LOW_LEVEL_GAP
        low = sorted((name for name, level in levels.items() if level < line), key=lambda name: levels[name])
        if complete:
            settle_unseen(fatigue, roster.owned_classes(), unknown, self.target_element, seen)
        trained = {name: value for name, value in fatigue.items() if name not in low}
        tired = sorted((-value, member_zh(name)) for name, value in trained.items() if value < TOWER_FATIGUE)
        self.log_info('疲劳不满的: ' + (', '.join(f'{name} {-value}' for value, name in tired) or '没有')
                      + f'; 满的 {len(trained) - len(tired)} 人')
        if low:
            self.log_info(f'没练的(低于 {line} 级)不上场: ' + ', '.join(
                f'{member_zh(name)} {levels[name]}' for name in low))
        unread = sorted(seen - set(fatigue), key=member_zh)
        if unread:
            self.log_info('疲劳没读出来, 当是满的: ' + '、'.join(member_zh(name) for name in unread))
        if not complete:
            self.log_info('角色列表没翻到底, 没看到的人当疲劳是满的')
        fatigue.update(dict.fromkeys(low, 0))
        return fatigue, form

    def read_fatigue(self, frame, column_x, top, cost):
        """卡上「⚡10 ❯ ⚡6」左右两个数各用两种办法读一遍, 合起来定。读不出 None。"""
        sides = [[_join(self.ocr(*self.ref_box(box), frame=frame, frame_processor=processor, name='tower_fatigue'))
                  for processor in (fatigue_ocr_image, fatigue_mask_image)]
                 for box in tower_fatigue_boxes(column_x, top)]
        return parse_tower_fatigue(*sides, cost, arrow=tower_fatigue_arrow(frame, column_x, top))

    def read_level(self, frame, column_x, top):
        return parse_level(_join(self.ocr(*self.ref_box(level_box(column_x, top)), frame=frame,
                                          frame_processor=fatigue_ocr_image, name='tower_level')))

    def only_floors(self):
        """「只打这些层」: 「深境3, 残响4」-> {(塔, 层)}; 空 = 不限。"""
        raw = str(self.config.get(self.CONFIG_ONLY) or '')
        wanted = set()
        for word, tower in (('残响', TOWER_LEFT), ('深境', TOWER_MIDDLE), ('回音', TOWER_RIGHT)):
            for match in re.finditer(rf'{word}(?:之塔)?\s*第?\s*([1-4])', raw):
                wanted.add((tower, int(match[1])))
        return wanted

    def code_overrides(self, job):
        """这一层的队伍代码覆盖表: 工坊才有的先下到存档(要联网)。"""
        entry = ensure_local_copy(job.pick.entry)
        return build_overrides([entry])

    # ---------------- 主流程 ----------------

    def run_jobs(self, jobs):
        self.go_to_tower_select()
        for tower in towers_in(jobs):
            tower_jobs = [job for job in jobs if job.tower == tower]
            if not self.config.get(self.CONFIG_FULL) and self.tower_full(tower):
                for job in tower_jobs:
                    self.record(job, '跳过', '这座塔印记已满(12/12)')
                continue
            if not self.enter_tower(tower):
                for job in tower_jobs:
                    self.record(job, '失败', '进不了这座塔')
                continue
            for job in tower_jobs:
                self.run_floor(job)
            self.back_to_select()

    def run_floor(self, job):
        self.info_set('自动深塔', f'{job.label} 编队')
        if not self.open_formation(job):
            return
        ok, reason = self.check_rover_form(job)
        if ok:
            ok, reason = self.set_formation(job.order, job.pick.entry.rover_form)
        if ok:
            ok, reason = self.set_modes(job)
        self.capture(f'{job.tower}{job.floor}_formation')
        if not ok:
            self.record(job, '失败', reason)
            self.back_to_floors(job.tower)
            return
        if self.config.get(self.CONFIG_REHEARSAL):
            self.record(job, '编好了', '只编队不开打')
            self.back_to_floors(job.tower)
            return
        retries = max(0, int(self.config.get(self.CONFIG_RETRY) or 0))
        try:
            overrides = self.code_overrides(job)
        except Exception as e:  # noqa: BLE001 下载失败只跳过这层
            self.record(job, '失败', f'轴下载不下来: {e}')
            self.back_to_floors(job.tower)
            return
        with use_team_code(self, overrides):
            self.fight_job(job, retries)

    def fight_job(self, job, retries):
        self.info_set('自动深塔', f'{job.label} 开打')
        if not self.click_start(FORMATION_START_TEXT, FORMATION_START_FALLBACK, PAGE_FORMATION):
            self.record(job, '失败', '没点到开启挑战')
            return
        attempt = 0
        while True:
            attempt += 1
            result = self.fight_once(job)
            self.capture(f'{job.tower}{job.floor}_result{attempt}')
            if result == RESULT_SUCCESS:
                notes = [f'第 {attempt} 次'] if attempt > 1 else []
                notes.append(f'印记 {self.result_marks()}/{len(RESULT_MARKS)}')
                self.overwrote = None
                self.finish_success(job)
                if self.overwrote is False:
                    notes.append('没覆盖原纪录')
                self.record(job, '成功', ', '.join(notes))
                return
            if result != RESULT_FAILED:
                # 没打成(没进场、走不到开战点、认不出队伍、没认出结算): 不知道打没打, 不重打, 离开这层
                self.leave_after_failure(job)
                self.record(job, '失败', str(result))
                return
            if attempt > retries:
                self.leave_after_failure(job)
                self.record(job, '失败', f'打了 {attempt} 次没过')
                return
            self.log_info(f'{job.label} 没过, 再次挑战(第 {attempt + 1} 次)')
            if not self.click_retry():
                self.leave_after_failure(job)
                self.record(job, '失败', '没找到再次挑战')
                return

    # ---------------- 认页面 ----------------

    def read_page(self):
        self.next_frame()
        if self.in_team_and_world():
            return Page(PAGE_WORLD)
        title = _join(self.ocr(*TITLE_BOX, name='tower_title'))
        page = parse_title(title)
        if page.kind in (PAGE_SELECT, PAGE_UNKNOWN):
            # 选塔页: 左下「离开深境区」; 别的区(稳定/实验/超载)的选塔页标题一样, 靠这行字分
            leave = LEAVE_TEXT.search(_join(self.ocr(*LEAVE_ZONE_BOX, name='tower_leave_zone')))
            if leave is not None:
                page = Page(PAGE_SELECT) if leave[1] == '深境区' else Page(PAGE_OTHER_ZONE, zone=leave[1])
        logger.debug(f'tower page {page} title={title!r}')
        return page

    def wait_page(self, predicate, time_out=8.0, post_action=None):
        """等到 predicate(page) 成立, 返回那个 page; 超时返回 None。"""
        deadline = time.time() + time_out
        while time.time() < deadline:
            page = self.read_page()
            if predicate(page):
                return page
            if post_action is not None:
                post_action()
            self.sleep(0.4)
        return None

    # ---------------- 进深境区 ----------------

    def go_to_tower_select(self):
        """从大世界、索拉指南或深塔里任何一页走到深境区选塔页。"""
        unknown = 0
        for _ in range(12):
            page = self.read_page()
            if page.kind == PAGE_SELECT:
                return
            if page.kind == PAGE_OTHER_ZONE and not page.tower:
                self.leave_other_zone(page.zone)
            elif page.kind in (PAGE_FORMATION, PAGE_FLOORS, PAGE_OTHER_ZONE):
                self.send_key('esc', after_sleep=1.5)
            elif page.kind == PAGE_PERIODIC:
                self.enter_deep_zone_from_book()
            elif page.kind == PAGE_WORLD:
                self.open_book_periodic()
            else:
                unknown += 1
                if unknown >= 3:
                    self.capture('unknown_page')
                    self.ensure_main(esc=True, time_out=30)
                    unknown = 0
                else:
                    self.send_key('esc', after_sleep=1.5)
        raise RuntimeError('走不到深境区选塔页, 请从大世界开始')

    def leave_other_zone(self, zone):
        """在别的区(稳定/实验/超载区)的选塔页: 点左下「离开…区」回大世界。"""
        self.log_info(f'现在在{zone}, 先离开')
        if leave := self.ocr(*LEAVE_ZONE_BOX, match=LEAVE_TEXT, name='tower_leave_zone'):
            self.click_box(leave[0], after_sleep=2)
        self.wait_until(self.in_team_and_world, time_out=60, post_action=self.click_skip_dialog_confirm)

    def open_book_periodic(self):
        self.info_set(self.name, '打开索拉指南')  # 自动矩阵也借这一段
        self.ensure_main(esc=True, time_out=30)
        book_key = self.key_config.get('Guidebook Key', self.key_config.get('索拉指南', 'f2'))
        self.send_key(book_key, after_sleep=2.5)
        if self.in_team_and_world():
            # 和 openF2Book 一样: 按键没开就点右上角菜单里的索拉指南
            self.send_key_down('alt')
            self.sleep(0.05)
            self.click_relative(0.77, 0.05)
            self.sleep(0.02)
            self.send_key_up('alt')
            self.sleep(2.5)
        if self.wait_page(lambda page: page.kind != PAGE_WORLD, time_out=6) is None:
            raise RuntimeError(f'按 {book_key} 没打开索拉指南')
        self.sleep(1)  # 指南打开有一段动画, 动画里点页签不一定算
        # 挨个点页签, 点完看标题; 点一遍没找到再来一遍(12-08 用户第一次启动时第一下没点上, 一圈下来停在漂泊日志)
        for y in BOOK_TAB_YS * 2:
            if self.read_page().kind == PAGE_PERIODIC:
                return
            self.click_relative(BOOK_TAB_X, y, after_sleep=1.5)
        if self.read_page().kind != PAGE_PERIODIC:
            self.capture('book_no_periodic')
            raise RuntimeError('索拉指南里没找到周期挑战')

    def enter_deep_zone_from_book(self):
        self.info_set('自动深塔', '进深境区')
        if entry := self.ocr(*BOOK_LIST_BOX, match=TOWER_BOOK_TEXT, name='tower_book_list'):
            self.click_box(entry[0], after_sleep=1.5)
        go = self.find_deep_zone_go()
        if go is None:
            self.capture('book_no_go')
            raise RuntimeError('周期挑战页没找到深境区的「前往」')
        self.click_box(go, after_sleep=2)
        if self.wait_page(lambda page: page.kind == PAGE_SELECT, time_out=60) is None:
            self.capture('zone_not_loaded')
            raise RuntimeError('点了前往, 60 秒没进深境区')

    def find_deep_zone_go(self):
        """右边各区卡片里深境区那张的「前往」: 每个前往归给它上方最近的区名。"""
        texts = self.ocr(*BOOK_PANEL_BOX, name='tower_book_panel') or []
        titles = [text for text in texts if ZONE_TITLE_TEXT.match(text.name)]
        buttons = [text for text in texts if GO_TEXT.match(text.name)]
        best = None
        for button in buttons:
            above = [title for title in titles if title.y <= button.y + button.height]
            if not above:
                continue
            nearest = max(above, key=lambda title: title.y)
            if DEEP_ZONE_TEXT.match(nearest.name) and (best is None or button.y < best.y):
                best = button
        if best is None and buttons:
            # 区名没读到: 深境区是周期挑战, 排最上面
            best = min(buttons, key=lambda button: button.y)
            logger.info(f'tower: zone titles not read ({[t.name for t in titles]}), use the top 前往')
        return best

    # ---------------- 选塔、选层 ----------------

    def tower_full(self, tower):
        """选塔页这座塔旁边是不是「12/12」。读不到当没满。"""
        if self.read_page().kind != PAGE_SELECT:
            return False
        labels = self.ocr(*TOWER_LABEL_BOX, match=TOWER_NAME_TEXT, name='tower_labels') or []
        counts = [text for text in (self.ocr(*TOWER_COUNT_BOX, name='tower_counts') or [])
                  if COUNT_TEXT.search(text.name)]
        label = next((text for text in labels if TOWER_WORDS[tower] in text.name), None)
        if label is None or not counts:
            return False
        # 数字在塔身右边, 归给左边最近的塔名; 离得太远的是隔壁塔的(本塔的没读出来): 当没满
        center = label.x + label.width / 2

        def off(text):
            return abs((text.x - center) - TOWER_COUNT_OFFSET * self.width)

        count = min(counts, key=off)
        if off(count) > TOWER_COUNT_MAX_OFF * self.width:
            self.log_info(f'{TOWER_LABELS[tower]} 旁边没读到印记数, 当没满')
            return False
        match = COUNT_TEXT.search(count.name)
        got, total = int(match[1]), int(match[2])
        self.log_info(f'{TOWER_LABELS[tower]} 印记 {got}/{total}')
        return total > 0 and got >= total

    def enter_tower(self, tower):
        self.info_set('自动深塔', f'进{TOWER_LABELS[tower]}')
        for _ in range(3):
            labels = self.ocr(*TOWER_LABEL_BOX, match=TOWER_NAME_TEXT, name='tower_labels') or []
            label = next((text for text in labels if TOWER_WORDS[tower] in text.name), None)
            x = (label.x + label.width / 2) / self.width if label is not None else TOWER_FALLBACK_X[tower]
            self.click_relative(x, TOWER_CLICK_Y, after_sleep=1.5)
            if self.wait_page(lambda page: page.kind == PAGE_FLOORS and page.tower == tower, time_out=6):
                return True
            page = self.read_page()
            if page.kind == PAGE_FLOORS:
                self.send_key('esc', after_sleep=1.5)  # 进错塔了
        self.capture(f'enter_{tower}_failed')
        return False

    def floor_marks(self):
        """层列表上四层各亮着几个印记 {层: 0~3}。"""
        frame = self.next_frame()
        height, width = frame.shape[:2]
        lit = {}
        for floor, y in FLOOR_ROW_YS.items():
            lit[floor] = []
            for x in MARK_XS:
                x1, x2 = int((x - MARK_HALF[0]) * width), int((x + MARK_HALF[0]) * width)
                y1, y2 = int((y - MARK_HALF[1]) * height), int((y + MARK_HALF[1]) * height)
                gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
                lit[floor].append(round(float((gray > 200).mean()), 3) if gray.size else 0.0)
        logger.info(f'tower floor marks {lit}')
        return {floor: sum(value >= MARK_LIT for value in values) for floor, values in lit.items()}

    def open_formation(self, job):
        """在层列表点这一层 → 挑战开始 → 等到这一层的编队页。满印记跳过、进不去返回 False(已记结果)。"""
        reason = self.enter_formation(job.tower, job.floor, skip_full=not self.config.get(self.CONFIG_FULL))
        if reason:
            self.record(job, '跳过' if reason == FULL_MARKS else '失败', reason)
        return not reason

    def enter_formation(self, tower, floor, skip_full=False):
        """在层列表点这一层 → 挑战开始 → 等到这一层的编队页。进去了返回 '', 不然返回原因(skip_full 时满印记的不进)。"""
        for attempt in range(3):
            page = self.read_page()
            if page.kind == PAGE_FORMATION and (page.tower, page.floor) == (tower, floor):
                return ''
            if page.kind == PAGE_FORMATION:
                self.send_key('esc', after_sleep=1.5)
                continue
            if page.kind != PAGE_FLOORS or page.tower != tower:
                if not self.back_to_floors(tower):
                    return '回不到层列表'
            self.click_relative(FLOOR_CLICK_X, FLOOR_ROW_YS[floor], after_sleep=1.0)
            if attempt == 0 and skip_full and self.floor_marks()[floor] >= len(MARK_XS):
                return FULL_MARKS
            if not self.click_start(FLOORS_START_TEXT, FLOORS_START_FALLBACK, PAGE_FLOORS):
                continue
            page = self.wait_page(lambda item: item.kind == PAGE_FORMATION, time_out=6)
            if page is not None and (page.tower, page.floor) == (tower, floor):
                return ''
            if page is not None:
                self.log_info(f'点{TOWER_LABELS[tower]} {floor} 层进到了'
                              f'{TOWER_LABELS.get(page.tower)} {page.floor} 层, 退回重点')
        self.capture(f'{tower}{floor}_no_formation')
        return '进不了编队页'

    def back_to_floors(self, tower):
        """从编队页/结算后回到这座塔的层列表。"""
        for _ in range(4):
            page = self.read_page()
            if page.kind == PAGE_FLOORS and page.tower == tower:
                return True
            if page.kind == PAGE_SELECT:
                return self.enter_tower(tower)
            if page.kind == PAGE_WORLD:
                self.go_to_tower_select()
                return self.enter_tower(tower)
            self.send_key('esc', after_sleep=1.5)
        return False

    def back_to_select(self):
        for _ in range(4):
            page = self.read_page()
            if page.kind == PAGE_SELECT:
                return True
            if page.kind == PAGE_WORLD:
                self.go_to_tower_select()
                return True
            self.send_key('esc', after_sleep=1.5)
        return False

    def click_start(self, text, fallback, page_kind):
        """右下「挑战开始」(层列表)/「开启挑战」(编队页)。先确认还在那一页: 层列表的按钮和编队页的
        「开启挑战」在同一个位置, 页面没认对就点, 可能直接开打。"""
        if self.read_page().kind != page_kind:
            return False
        buttons = self.ocr(*START_BOX, match=text, name='tower_start')
        if buttons:
            self.click_box(buttons[0], after_sleep=1.5)
        else:
            self.click_relative(*fallback, after_sleep=1.5)
        return True

    # ---------------- 编队 ----------------

    def set_formation(self, order, rover_form=None, max_clicks=10):
        """把编队改成 order(一二三号位)。每点一下都重读预览, 照实际状态决定下一下, 点错了也能改回来。
        rover_form: 队里有漂泊者时轴要的形态(认不出的卡按元素筛)。返回 (成没成, 没成的原因)。"""
        names = self.heads.all_names()
        missing = [name for name in order if not self.heads.has(name)]
        if missing:
            return False, '没有这些角色的头像素材: ' + '、'.join(missing)
        stuck = {}
        for _ in range(max_clicks):
            current = preview_names(read_preview(self.next_frame(), names, self.heads, self.preview_centers))
            if current == tuple(order):
                self.log_info('编队好了: ' + ' / '.join(member_zh(name) for name in order))
                return True, ''
            remove, add = plan_team_changes(current, order)
            target, want_out = (remove[0], True) if remove else (add[0], False)
            point = self.locate_card(target, want_out, current, names, rover_form)
            if point is None:
                continue  # 认不出的卡点出来就是他, 已经在队里了
            if isinstance(point, str):
                return False, point
            self.click(*point, after_sleep=0.8)
            after = preview_names(read_preview(self.next_frame(), names, self.heads, self.preview_centers))
            if after == current:
                stuck[target] = stuck.get(target, 0) + 1
                if stuck[target] >= 2:
                    return False, f'点{member_zh(target)}的卡没反应'
        return False, '编队没对上(预览认不出或点不动)'

    def locate_card(self, target, want_out, current, names, rover_form=None):
        """编队要点的那张卡: 返回点击点 (x, y); 已经靠「点认不出的卡」编进去了返回 None; 点不了返回原因。"""
        hit, _frame = self.find_card_scrolling(target, names)
        if hit is not None:
            if not want_out and hit.insufficient:
                return f'{member_zh(target)}疲劳不够'
            if want_out != hit.selected:
                # 预览说在队里但卡没金框(或反过来): 认岔了, 点完重读预览会纠正
                logger.info(f'tower formation: {target} selected={hit.selected} but want_out={want_out}')
            logger.info(f'tower formation: {current} -> click {target} ({"out" if want_out else "in"}) '
                        f'at ({hit.x:.0f},{hit.y:.0f}) score {hit.score:.2f}')
            return hit.x, hit.y
        if want_out:
            # 穿着素材里没有的皮肤, 列表卡面认不出(预览里还是默认头像, 认得出): 按号码牌找他那张金框卡
            slot = current.index(target)
            point = self.find_selected_by_slot(slot, current)
            if point is not None:
                logger.info(f'tower formation: {current} -> click badge {slot + 1} to take out {target}')
                return point
            return f'角色列表里没找到{member_zh(target)}'
        if self.probe_unknown_cards(target, current, names, rover_form):
            return None
        return f'角色列表里没找到{member_zh(target)}(没有这个角色, 或者疲劳不够)'

    def target_element(self, target, rover_form=None):
        """找认不出的卡时按元素筛: 漂泊者看轴要的形态, 别人看框架登记的元素; 不知道 None(不筛)。"""
        if target == ROVER:
            return rover_form
        info = char_info(target)
        return info.element if info is not None else None

    def probe_unknown_cards(self, target, current, names, rover_form=None):
        """target 用默认头像和皮肤素材都没找到(穿着素材里没有的新皮肤): 把列表里认不出的、同元素的卡挨个点一下,
        看预览新进来的是谁(预览圆圈里一直是默认头像)。是他就留着; 不是就再点一下拿掉。
        点出来是谁的卡面存成学到的卡面, 下次直接认。返回 target 编进去没有。"""
        if None not in current:
            return False
        slot = current.index(None)  # 点没选的卡填最前面的空位
        element = self.target_element(target, rover_form)
        self.log_info(f'列表里认不出{member_zh(target)}, 挨个点认不出的卡看看(可能穿了新皮肤)')
        self.scroll_list_to_top()
        tried = 0
        for _ in range(LIST_MAX_PAGES):
            frame = self.next_frame()
            for card in unknown_cards(frame, names, self.heads, element, self.card_check, self.list_layout):
                if tried >= PROBE_MAX:
                    return False
                tried += 1
                outcome = self.probe_card(frame, card, slot, current, target, names)
                if outcome == 'hit':
                    return True
                if outcome == 'mess':
                    return False  # 没还原成原来的队: 交给 set_formation 重读预览(这层多半就算失败)
            if not self.page_list_down(self.next_frame()):
                break
        return False

    def probe_card(self, frame, card, slot, current, target, names):
        """点一张认不出的卡: 'hit' 进来的是 target(留着); 'miss' 是别人, 已拿掉; 'none' 点了没反应; 'mess' 没还原。"""
        k = self.width / REF_WIDTH
        column_x, top = card.card_left / k, card.card_top / k
        crop = card_crop(frame, card, self.list_layout)
        self.click(card.x, card.y, after_sleep=0.8)
        after_frame = self.next_frame()
        preview = read_preview(after_frame, names, self.heads, self.preview_centers)
        after = preview_names(preview)
        added = preview[slot]
        if after == tuple(current) and not is_selected_card(after_frame, column_x, top, self.list_layout):
            logger.info(f'tower probe: card at ({card.x:.0f},{card.y:.0f}) did nothing (best {card.name} {card.score:.2f})')
            return 'none'
        if added is not None and added.score >= PROBE_LEARN_SCORE and added.margin >= PROBE_LEARN_MARGIN:
            if self.heads.learn(added.name, crop):
                self.log_info(f'记下了{member_zh(added.name)}现在的卡面(列表里认不出的皮肤)')
        if added is not None and added.name == target:
            logger.info(f'tower probe: card at ({card.x:.0f},{card.y:.0f}) is {target}')
            return 'hit'
        logger.info(f'tower probe: card at ({card.x:.0f},{card.y:.0f}) is {added.name if added else "?"}, take it out')
        self.click(card.x, card.y, after_sleep=0.8)
        back = preview_names(read_preview(self.next_frame(), names, self.heads, self.preview_centers))
        return 'miss' if back == tuple(current) else 'mess'

    def find_selected_by_slot(self, slot, current=None):
        """队里 slot 号位(0~2)那张金框卡的点击点, 看右上角号码牌; 先看这屏, 再回到顶往下翻。找不到 None。
        current = 预览里现在的队(深塔用不着; 海墟的牌子写的是队伍「I」「II」, 按金框卡的先后认号位)。"""
        for page in range(LIST_MAX_PAGES + 1):
            frame = self.next_frame()
            for column_x, top in selected_cards(frame):
                if self.read_badge(frame, column_x, top) == slot + 1:
                    return card_click_point(frame, column_x, top)
            if page == 0:
                self.scroll_list_to_top()
                continue
            if not self.page_list_down(frame):
                break
        return None

    def read_badge(self, frame, column_x, top):
        """金框卡右上角号码牌上的数字(1~3): 那一小块放大三倍单独读(1080p 下整块读常漏掉细的「1」)。读不出 None。"""
        k = self.width / REF_WIDTH
        x1, y1, x2, y2 = (int(round(value * k)) for value in badge_box(column_x, top))
        crop = frame[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        if crop.size == 0:
            return None
        big = cv2.resize(crop, None, fx=3 / k, fy=3 / k, interpolation=cv2.INTER_CUBIC)
        padded = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        digits = self.ocr(frame=padded, match=BADGE_TEXT, name='tower_badge')
        return int(BADGE_TEXT.match(digits[0].name)[1]) if digits else None

    def find_card_scrolling(self, target, names):
        """角色列表里找 target: 先看当前这屏, 没有就回到顶一页页往下翻。返回 (卡 或 None, 找到它的那帧)。"""
        frame = self.next_frame()
        hit = find_card(frame, target, names, self.heads, self.card_check, self.list_layout)
        if hit is not None:
            return hit, frame
        self.scroll_list_to_top()
        frame = self.next_frame()
        for _ in range(LIST_MAX_PAGES):
            hit = find_card(frame, target, names, self.heads, self.card_check, self.list_layout)
            if hit is not None:
                return hit, frame
            if not self.page_list_down(frame):
                break  # 到底了
            frame = self.next_frame()
        return None, frame

    def check_rover_form(self, job):
        """队里有漂泊者: 列表里他那张卡的元素图标就是他现在的形态, 和轴要的不一样就不打这层。
        形态只能在共鸣者界面切(编队页的模态切换面板里漂泊者是「无法切换」)。"""
        form = job.pick.entry.rover_form
        if ROVER not in job.order or form is None:
            return True, ''
        hit, frame = self.find_card_scrolling(ROVER, self.heads.all_names())
        if hit is None:
            return False, '角色列表里没找到漂泊者'
        current = card_element(frame, hit)
        if current is None:
            self.log_info('没认出漂泊者现在的形态, 照编')
            return True, ''
        if current != form:
            now = ROVER_FORM_ZH.get(current) or ELEMENT_ZH.get(current, str(current))
            return False, f'漂泊者现在是{now}, 这层的轴要{ROVER_FORM_ZH.get(form, form)}(先在共鸣者界面切形态)'
        return True, ''

    def set_modes(self, job):
        """双模态角色切到这支队用的模态: 编队页 ✦ 按钮打开「共鸣模态临时切换」(见 switch_modes)。"""
        entry = job.pick.entry
        if not entry.play_modes:
            return True, ''
        self.click_ref(*MODE_BUTTON, after_sleep=1.2)
        opened = self.wait_ocr(*self.ref_box(MODE_TITLE_BOX), match=MODE_TITLE_TEXT, time_out=4,
                               name='tower_mode_title')
        try:
            if not opened:
                return self.modes_not_set(entry, job.order, '没打开共鸣模态切换面板')
            return self.switch_modes(entry, job.order)
        finally:
            if opened:
                self.send_key('esc', after_sleep=1.2)
            if self.read_page().kind != PAGE_FORMATION:  # 没关掉, 或者其实开着、标题没认出来
                self.send_key('esc', after_sleep=1.2)

    def switch_modes(self, entry, order, label=''):
        """「共鸣模态临时切换」面板开着(三个本是同一个面板): 这队双模态的人一个个切到该用的模态。用哪个见
        AxisEntry.play_modes: 轴写明的照写的, 没写的按队友定, 定不下来的不切。返回 (成没成, 原因)。"""
        modes = entry.play_modes
        for slot, name in enumerate(order):
            if name not in modes:
                continue
            if self.switch_mode(slot, name, modes[name]):
                why = '轴里写的' if name in entry.char_modes else mode_by_team(name, order, entry.rover_form)[1]
                self.log_info(f'{label}{member_zh(name)}用{modes[name]}模态({why})')
                continue
            ok, reason = self.modes_not_set(entry, (name,), f'{member_zh(name)}没切到{modes[name]}模态')
            if not ok:
                return ok, reason
        return True, ''

    def modes_not_set(self, entry, names, reason):
        """names 的模态没切成: 轴写明要哪个的不能打(手法是照那个模态写的); 按队友定的提一句, 照游戏里现在的打。"""
        if any(name in entry.char_modes for name in names):
            return False, reason
        self.log_info(f'{reason}, 照游戏里现在的模态打')
        return True, ''

    def switch_mode(self, slot, name, mode):
        """面板上第 slot 张卡切到 mode, 返回切到了没有。点哪边都是翻转: 先看现在是哪个, 看不出来不点、再看一次。"""
        for attempt in range(MODE_TRIES):
            current = self.read_mode(slot, name)
            logger.info(f'mode panel: {name} slot {slot} is {current}, want {mode}')
            if current == mode:
                return True
            if attempt == MODE_TRIES - 1:
                break
            if current is None:
                self.sleep(0.5)
            else:
                self.click_ref(*mode_icon_point(slot, DUAL_MODES[name].index(mode)), after_sleep=1.0)
        return False

    def read_mode(self, slot, name):
        """面板上第 slot 张卡(name)现在是哪个模态: 卡上写的「共鸣模态·X」; 字没读出来按左右哪边发金。认不出 None。"""
        choices = DUAL_MODES[name]
        frame = self.next_frame()
        mode = parse_mode_label(_join(self.ocr(*self.ref_box(mode_label_box(slot)), frame=frame,
                                               name='mode_label')), choices)
        if mode is None:
            side = mode_selected_side(frame, slot)
            mode = choices[side] if side is not None else None
        return mode

    def ref_box(self, box):
        """2560x1440 下量的框 -> 相对坐标(ocr 用)。"""
        x1, y1, x2, y2 = box
        height = REF_WIDTH * 9 / 16
        return x1 / REF_WIDTH, y1 / height, x2 / REF_WIDTH, y2 / height

    def click_ref(self, x, y, after_sleep=0.0):
        self.click_relative(x / REF_WIDTH, y / (REF_WIDTH * 9 / 16), after_sleep=after_sleep)

    def list_bar(self, frame):
        """角色列表滚动条滑块的 (上沿, 下沿)(2560 下); 认不出 None。"""
        return list_scrollbar(frame, self.scrollbar_thumb_xs, self.scrollbar_span, self.scrollbar_track_xs)

    def scroll_list_to_top(self):
        """角色列表回到顶: 点滚动条最上头。认不出滚动条、或者点了滑块没回到顶, 退回滚轮(滚到不动为止)。"""
        frame = self.next_frame()
        bar = self.list_bar(frame)
        span = self.scrollbar_span
        if bar is not None:
            if bar[0] <= span[0] + SCROLLBAR_END_SLACK:
                return
            self.click_ref(self.scrollbar_x, span[0] + 1, after_sleep=LIST_SETTLE)
            frame = self.next_frame()
            bar = self.list_bar(frame)
            if bar is not None and bar[0] <= span[0] + SCROLLBAR_END_SLACK:
                return
            logger.info(f'tower list: scrollbar click did not reach the top ({bar}), use the wheel')
        before = list_signature(frame, self.list_layout)
        for _ in range(6):
            self.wheel_list(LIST_TOP_NOTCHES)
            after = list_signature(self.next_frame(), self.list_layout)
            if same_list(before, after):
                return
            before = after

    def page_list_down(self, frame):
        """角色列表往下翻 0.6 屏: 点滑块下面的滚动条(认不出滚动条退回滚轮)。到底了、点了(滚了)没动返回 False。"""
        bar = self.list_bar(frame)
        if bar is None:
            before = list_signature(frame, self.list_layout)
            self.wheel_list(-LIST_PAGE_NOTCHES)
            return not same_list(before, list_signature(self.next_frame(), self.list_layout))
        target = scrollbar_page_down(bar, self.scrollbar_span)
        if target is None:
            return False  # 滑块到底了
        self.click_ref(self.scrollbar_x, target, after_sleep=LIST_SETTLE)
        after = self.list_bar(self.next_frame())
        return after is not None and after[1] > bar[1] + 1

    def wheel_list(self, notches, settle=0.6):
        """在角色列表上滚轮(正数往上), 认不出滚动条时才用。后台 PostMessage 时 WM_MOUSEWHEEL 要带屏幕坐标、
        一格一条消息, 游戏才滚(框架的 scroll 带的是客户区坐标, 这个列表不认); 游戏按真实鼠标位置找该滚的控件,
        鼠标不在列表上可能滚不动。"""
        self.wheel_at(self.list_scroll_point, notches, settle)

    def wheel_at(self, point, notches, settle=0.6):
        """在 point(2560 下)滚轮 notches 格(正数往上); 后台时一格一条带屏幕坐标的 WM_MOUSEWHEEL。"""
        k = self.width / 2560
        x, y = int(point[0] * k), int(point[1] * k)
        step = 1 if notches > 0 else -1
        interaction = self.executor.interaction
        if isinstance(interaction, PostMessageInteraction) and os.name == 'nt':
            client = interaction.update_mouse_pos(x, y)
            interaction.post(win32con.WM_MOUSEMOVE, 0, client)
            screen_x, screen_y = win32gui.ClientToScreen(interaction.hwnd, interaction.mouse_pos)
            position = win32api.MAKELONG(screen_x & 0xFFFF, screen_y & 0xFFFF)
            delta = win32api.MAKELONG(0, (win32con.WHEEL_DELTA * step) & 0xFFFF)
            for _ in range(abs(notches)):
                interaction.post(win32con.WM_MOUSEWHEEL, delta, position)
                time.sleep(WHEEL_INTERVAL)
        else:
            for _ in range(abs(notches)):
                interaction.scroll(x, y, step)
                time.sleep(WHEEL_INTERVAL)
        self.sleep(settle)

    # ---------------- 场内 ----------------

    def dismiss_arena_details(self):
        """进场后可能弹的角色介绍(战斗特色)和环境特性说明。"""
        if self.dismiss_abyss_character_info():
            return True
        if self.ocr(0.02, 0.25, 0.35, 0.4, match=re.compile(r'^\s*(?:环境特性|環境特性)\s*$'), name='abyss_env'):
            self.send_key('esc', after_sleep=0.8)
            return True
        return False

    def find_start_marker(self):
        self.dismiss_arena_details()
        return self.find_abyss_start_marker(box=self.box_of_screen(*START_MARKER_BOX))

    def fight_once(self, job):
        """从点了开启挑战/重新挑战开始: 等进场 → 走到开战标记 → 按 F → 打 → 认结果。"""
        self.reset_combat_state(f'tower {job.label}')
        self.reset_fallen()
        if not self.wait_until(self.find_start_marker, time_out=60):
            self.capture(f'{job.tower}{job.floor}_no_marker')
            return '没进场或没找到开战标记'
        if not self.walk_to_box(self.find_start_marker, end_condition=self.find_f_with_text, time_out=30):
            return '走不到开战标记'
        if not self.load_chars():
            return '认不出场上的队伍'
        loaded = tuple(char.__class__.__name__ for char in self.chars if char is not None)
        self.log_info(f'{job.label} 开打: ' + ', '.join(loaded))
        put_opener_on_field(self)  # 再次挑战以后站场的是上一把最后在场的人: 先切回 1 号位(轴的起手)
        pressed_at = self.press_start()  # 按了 F 看开起来了没有, 没开起来再按
        if pressed_at is None:
            self.capture(f'{job.tower}{job.floor}_not_started')
            return '按了 F 挑战没开始'
        # 等够「F 之后等待(秒)」再开打(跟手动一样, 从开起来的那一下 F 算), 持宏队伍从启动轴第一格开始
        note_program_f_press(self, now=pressed_at)
        self.force_abyss_combat()
        self.lock_first_target()
        self.combat_loop()
        return self.wait_result()

    def combat_loop(self):
        started = time.time()
        rounds = 0
        while time.time() - started < COMBAT_TIME_OUT and rounds < 20:
            rounds += 1
            try:
                while self.in_combat():
                    char = self.get_current_char()
                    if char is None:
                        break
                    char.perform()
            except TeamChangedException:
                self.chars = [None, None, None]
                self.reset_fallen()
            except CharDeadException as e:
                self.log_info('有角色倒下')
                self.note_fallen(e, dead=True)
            except NotInCombatException as e:
                logger.info(f'tower combat out of combat: {e}')
                self.note_fallen(e)  # 切人 10 秒没切上: 多半倒了, 这一局不再切他
            # 计时还在走(换波、一时没锁到怪、有人倒下)就接着打
            if self.in_team()[0] and (self.get_abyss_remaining_time(force=True) or 0) > 0:
                self.force_abyss_combat()
                continue
            break
        self.combat_end()

    def fight_over(self):
        """宏跑着、队伍 HUD 不在 2 秒以上时来问(BaseCombatTask.stop_after_fight、MacroKit): 结算页出来了没有。
        一秒最多读一次。"""
        now = time.time()
        if now - self._over_checked < 1.0:
            return False
        self._over_checked = now
        return read_result(_join(self.ocr(*RESULT_TITLE_BOX, name='tower_over'))) is not None

    def wait_result(self, time_out=40):
        deadline = time.time() + time_out
        while time.time() < deadline:
            self.next_frame()
            result = read_result(_join(self.ocr(*RESULT_TEXT_BOX, name='tower_result')))
            if result is not None:
                return result
            self.sleep(0.5)
        self.capture('no_result')
        return '没认出结算'

    def finish_success(self, job):
        """挑战成功: 点「返回深塔」回层列表。右边的「继续挑战」(直接去下一层)、「再次挑战」不点:
        下一层要先换成那层的队, 照常从层列表进编队页。"""
        if not self.click_result_return(time_out=10):
            self.capture(f'{job.tower}{job.floor}_no_return')
        self.after_result(job)

    def result_marks(self):
        """结算页上这次拿了几个印记。"""
        self.sleep(1.0)  # 三条条件一条条淡入
        return gold_marks(self.next_frame(), RESULT_MARKS)

    def click_result_button(self, text, time_out):
        """点结算页下面的按钮。没停稳就点不算(12-17 实机: 「再次挑战」早点了一下没点上, 干等了 60 秒), 所以等它停住再点,
        点完还在就再点。time_out 秒里没等到按钮返回 False。"""
        started, last, clicks = time.time(), None, 0
        while clicks < RESULT_BUTTON_CLICKS and time.time() - started < time_out + 4 * clicks:
            self.next_frame()
            button = next(iter(self.ocr(*RESULT_BUTTON_BOX, match=text, name='tower_result_button') or ()), None)
            if button is None and clicks:
                break  # 点上了, 已经离开结算页
            if button is not None and last is not None and abs(button.y - last) <= RESULT_BUTTON_STILL * self.height:
                self.click_box(button, after_sleep=2)
                clicks, last = clicks + 1, None
                continue
            last = button.y if button is not None else None
            self.sleep(0.3)
        return clicks > 0

    def click_result_return(self, time_out=8):
        """结算页左下「返回深塔」(重打有成绩的层是中间的「确认成绩」)。字没认到、但结算标题还在时点它的位置。返回点没点。"""
        if self.click_result_button(RETURN_TEXT, time_out):
            return True
        if read_result(_join(self.ocr(*RESULT_TEXT_BOX, name='tower_result'))) is not None:
            logger.info('tower: result screen but no 返回深塔 text, click its position')
            self.click_relative(*RESULT_RETURN_POINT, after_sleep=2)
            return True
        return False

    def after_result(self, job):
        """点了返回深塔(或离开了场内)以后: 处理可能的确认框, 等回到深塔的页面, 再回这座塔的层列表。"""
        self.handle_overwrite_dialog()
        page = self.wait_page(lambda item: item.kind in (PAGE_FLOORS, PAGE_FORMATION, PAGE_SELECT, PAGE_WORLD),
                              time_out=30, post_action=self.handle_result_dialogs)
        if page is None:
            self.capture(f'{job.tower}{job.floor}_unknown_after_result')
        self.back_to_floors(job.tower)

    def handle_result_dialogs(self):
        """离开结算/场内时可能弹的框: 问覆不覆盖照字判断; 问确不确定离开就确定(本来就要走)。"""
        if self.handle_overwrite_dialog():
            return True
        texts = self.ocr(*DIALOG_BOX, name='tower_dialog') or []
        if not LEAVE_DIALOG_TEXT.search(_join(texts)):
            return False
        button = next((item for item in texts if CONFIRM_TEXT.match(item.name)), None)
        if button is None:
            return False
        self.log_info(f'确认离开: {_join(texts)}')
        self.click_box(button, after_sleep=1.5)
        return True

    def handle_overwrite_dialog(self):
        """问覆不覆盖原来的成绩: 这次不比原来差才点确认, 不然点取消。返回弹没弹这个框。"""
        texts = self.ocr(*DIALOG_BOX, name='tower_dialog') or []
        text = _join(texts)
        if not OVERWRITE_TEXT.search(text):
            return False
        keep_new = self.keep_new_record(text)
        self.capture('overwrite_dialog')
        wanted = CONFIRM_TEXT if keep_new else CANCEL_TEXT
        button = next((item for item in texts if wanted.match(item.name)), None)
        self.overwrote = keep_new and button is not None
        self.log_info(f'结算问是否覆盖: {text} -> {"覆盖" if self.overwrote else "不覆盖"}')
        if button is not None:
            self.click_box(button, after_sleep=1.5)
        else:
            self.send_key('esc', after_sleep=1.5)  # 认不出按钮: 宁可不覆盖
        return True

    def keep_new_record(self, _text):
        """「确认纪录」框(重打有成绩的层才弹, 12-17 实机): 字上看不出好坏, 数左边原纪录、右边新纪录各几个印记(没拿到的不画)。
        这次一个都没有(或者没数出来)留原来的; 深境之塔三条都看剩余时间, 原纪录可能是 0 个。"""
        self.sleep(0.5)  # 等框淡入完
        frame = self.next_frame()
        old, new = gold_marks(frame, OLD_RECORD_MARKS), gold_marks(frame, NEW_RECORD_MARKS)
        self.log_info(f'原纪录 {old} 个印记, 这次 {new} 个')
        return new > 0 and new >= old

    def click_retry(self):
        """打输了: 结算页右下「再次挑战」。旁边「调整阵容」开关关着就是原队直接重开; 开着会先进编队页, 队没变, 直接开打。"""
        if not self.click_result_button(RETRY_TEXT, time_out=8):
            return False
        self.handle_result_dialogs()
        page = self.wait_page(lambda item: item.kind in (PAGE_FORMATION, PAGE_WORLD), time_out=6)
        if page is not None and page.kind == PAGE_FORMATION:
            self.log_info('再次挑战进了编队页(「调整阵容」开着), 原队开打')
            return self.click_start(FORMATION_START_TEXT, FORMATION_START_FALLBACK, PAGE_FORMATION)
        return True

    def leave_after_failure(self, job):
        """这层不打了: 在结算页就点「返回深塔」; 还在场内(没进场就卡住、走不到开战点)就 esc 菜单里点「返回」。"""
        if not self.click_result_return(time_out=3) and self.read_page().kind == PAGE_WORLD:
            self.leave_arena()
        self.after_result(job)

    def leave_arena(self):
        """场内 esc 出菜单, 点「返回」(清掉这次进度、结束挑战), 有确认框就确认。没找到「返回」就关掉菜单, 返回 False。
        按 esc 前先记成脱战: 菜单挡住队伍 HUD, 还记着在打的话, 按键后的等待(sleep_check)会当脱战抛出来、任务直接停
        (12-20 矩阵重开实机撞过, 见 MatrixTask.pause_combat_checks)。"""
        self.reset_to_false(reason='tower pause menu: leave')
        self.send_key('esc', after_sleep=1.5)
        button = self.wait_ocr(*PAUSE_MENU_BOX, match=EXIT_TEXT, time_out=4, name='tower_pause_return')
        if not button:
            self.capture('unknown_pause_menu')
            self.send_key('esc', after_sleep=1.0)
            return False
        self.log_info('离开场内(esc 菜单里点返回)')
        self.click_box(button[0], after_sleep=1.5)
        self.handle_result_dialogs()
        return True

    # ---------------- 记录 ----------------

    def record(self, job, status, reason=''):
        self.results.append((job.label, job.team_label, status, reason))
        line = f'{job.label} {status}' + (f': {reason}' if reason else '')
        self.log_info(line)
        self.info_set(job.label, f'{status} {reason}'.strip())

    def report(self):
        if not self.results:
            return
        done = sum(1 for _label, _team, status, _reason in self.results if status in ('成功', '编好了'))
        summary = f'自动深塔结束: {done}/{len(self.results)} 层'
        self.info_set('自动深塔', summary)
        save_last_run(MODE_TOWER, self.results, self.planned, bool(self.config.get(self.CONFIG_REHEARSAL)))
        self.log_info(summary + '\n' + '\n'.join(
            f'  {label} {team} {status} {reason}'.rstrip() for label, team, status, reason in self.results),
            notify=True)

    def capture(self, tag):
        """存一张当前画面(打开「存过程截图」才存; 认不出的画面总是存)。"""
        always = tag.startswith(('unknown', 'book_', 'zone_', 'no_')) or tag.endswith(('_failed', 'no_marker'))
        if not (self.config.get(self.CONFIG_SHOTS) or always):
            return None
        frame = self.frame
        if frame is None:
            return None
        try:
            os.makedirs(CAPTURE_FOLDER, exist_ok=True)
            stamp = time.strftime('%Y%m%d_%H%M%S')
            path = os.path.join(CAPTURE_FOLDER, f'{stamp}_{tag}.png')
            ok, data = cv2.imencode('.png', frame)
            if ok:
                data.tofile(path)
                logger.info(f'tower capture {path}')
                return path
        except Exception as e:  # noqa: BLE001 截图失败不影响打本
            logger.warning(f'tower capture failed: {e}')
        return None
