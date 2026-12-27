"""「自动打本」页的选项(configs/EndgameTab.json) -> 配队参数。

页面和自动打本任务共用这一份换算: 任务开打前自己读存档重排一遍, 打的就是页面上看到的配队
(页面每改一处马上存盘)。这里只读不写: 任务那边不能把用户的选项文件写坏。
深塔、矩阵、海墟的选项各存各的(mode_options); 12-09 以前三个玩法共用的那两项留在顶层, 哪个玩法还没单独改过就照它。
每个本还各有一个「打法」(mode_style): 按配队表 = 原来的, 照配队表(手选的照用)排好的打; 全自动分析 = 不看手选,
打的时候读怪的属性、抗性、BUFF 现挑队(矩阵用出分模型、打差了重打或换队; 深塔先读每层的怪和干扰、各人剩的疲劳)。
矩阵两种打法都读怪、每局记下来给出分模型学(按配队表只记, 挑队不用模型; 见 MatrixTask.reads_model)。
"""
import json
from dataclasses import replace
from pathlib import Path

from ok import Logger
from src.endgame.axis_catalog import MODE_TOWER, MODE_WASTES
from src.endgame.planner import (
    COPY_NONE, COPY_TO_2, COPY_TO_3, COPY_TOWERS, WASTES_ALL_LEVELS, WASTES_DEFAULT_LEVELS, PlanOptions,
    matrix_team_counts, parse_team_value,
)
from src.endgame.tower_run import load_effects
from src.endgame.wastes_run import load_features, load_monsters, load_resist
from src.endgame.wastes_tokens import load_gold

logger = Logger.get_logger(__name__)

SETTINGS_FILE = Path('configs') / 'EndgameTab.json'
COPY_CHOICES = (COPY_TO_3, COPY_TO_2, COPY_NONE)
COPY_FLOORS = (1, 2, 3)  # 复写最多到第 3 层
MODE_OPTION_KEYS = ('allow_advanced', 'allow_generic')  # 每个玩法单独存的开关
STYLE_PLAN = '按配队表'
STYLE_AUTO = '全自动分析'
STYLES = (STYLE_PLAN, STYLE_AUTO)
# 界面、日志上显示的打法名(存盘的还是 STYLES 里的值, 以后去掉「测试」不影响存过的选项)
STYLE_LABELS = {STYLE_PLAN: STYLE_PLAN, STYLE_AUTO: '全自动分析(测试)'}
OPTIONS_DEFAULT = {
    'mode': MODE_TOWER,  # 页面停在哪个玩法的页签
    'mode_options': {},  # {玩法: {'allow_advanced': bool, 'allow_generic': bool}}
    'allow_advanced': False,  # 老的三个玩法共用值: 玩法没单独存过时照它
    'allow_generic': True,
    'tower_copy': COPY_TO_3,
    'copy_per_floor': False,
    'copy_teams': {},  # {塔: {'1': [类名, …], '2': …}}
    'manual_picks': {},  # 用户自己挑的 {位置 slot_id: 轴 axis_id 或 native}, 三个玩法共用(位置带玩法前缀)
    'manual_teams': {},  # 用户自己挑的人 {位置 slot_id: planner.team_value}
    'matrix_teams': {},  # 矩阵加过、删过队的子模式排几队 {子模式: 队数}; 没有 = 稳态 3 队、奇点能凑几队凑几队
    'matrix_stable': False,  # 打不打稳态协议: 稳态是低难度的、会复写, 默认不打(不排稳态的队, 自动矩阵只打奇点)
    'matrix_buffs': {},  # 矩阵每队选哪张增幅回路 {matrix_buffs.team_key: 卡名或位置}
    'wastes_levels': list(WASTES_DEFAULT_LEVELS),  # 海墟排哪几层 [1~11, 'endless']
    'wastes_tokens': {},  # 海墟每格带哪个信物 {位置 slot_id: 信物全名}; 没有 = 自动挑
}


def load_settings(path=SETTINGS_FILE):
    """读页面存的选项(缺的项用默认值); 文件没有或坏了就全用默认值。不写文件。"""
    options = dict(OPTIONS_DEFAULT)
    try:
        with open(path, encoding='utf-8') as file:
            stored = json.load(file)
    except FileNotFoundError:
        return options
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read {path} failed, use defaults: {e}')
        return options
    if isinstance(stored, dict):
        options.update(stored)
    return options


def slot_members(slots):
    """按位置存的三个框 -> 填了的人(去重)。"""
    result = []
    for name in slots or ():
        if isinstance(name, str) and name and name not in result:
            result.append(name)
    return tuple(result)


def stored_copy_teams(options):
    """{塔: {'1': [类名或 None ×3], …}}(按框的位置存); 返回新的字典, 改完整个赋回选项才会存盘。"""
    raw = options.get('copy_teams')
    raw = raw if isinstance(raw, dict) else {}
    teams = {}
    for tower in COPY_TOWERS:
        floors = raw.get(tower) if isinstance(raw.get(tower), dict) else {}
        teams[tower] = {}
        for floor in COPY_FLOORS:
            slots = floors.get(str(floor)) if isinstance(floors.get(str(floor)), list) else []
            teams[tower][str(floor)] = [name if isinstance(name, str) and name else None for name in slots[:3]]
    return teams


def tower_slots(teams, tower):
    """不分层填时这座塔的队: 第一个填了人的层。"""
    for floor in COPY_FLOORS:
        if slot_members(teams[tower][str(floor)]):
            return tuple(teams[tower][str(floor)])
    return ()


def copy_teams_for_plan(options, per_floor=None):
    """复写的层上期是谁打的 {塔: {层号: (类名, …)}}; per_floor 不给就按选项里存的。"""
    teams = stored_copy_teams(options)
    if per_floor is None:
        per_floor = bool(options.get('copy_per_floor', False))
    result = {}
    for tower in COPY_TOWERS:
        if per_floor:
            result[tower] = {floor: slot_members(teams[tower][str(floor)]) for floor in COPY_FLOORS
                             if slot_members(teams[tower][str(floor)])}
        else:
            team = slot_members(tower_slots(teams, tower))
            result[tower] = {floor: team for floor in COPY_FLOORS} if team else {}
    return result


def tower_copy(options):
    value = options.get('tower_copy', COPY_TO_3)
    return value if value in COPY_CHOICES else COPY_NONE


def manual_picks(options):
    """自己挑的 {位置: 轴}; 返回新的字典, 改完整个赋回选项才会存盘(Config 只认换了值)。"""
    raw = options.get('manual_picks')
    if not isinstance(raw, dict):
        return {}
    return {slot: axis for slot, axis in raw.items() if isinstance(slot, str) and isinstance(axis, str) and axis}


def manual_teams(options):
    """自己挑的人 {位置: team_value}(认不出的不要); 返回新的字典, 改完整个赋回选项才会存盘。"""
    raw = options.get('manual_teams')
    if not isinstance(raw, dict):
        return {}
    return {slot: team for slot, team in raw.items()
            if isinstance(slot, str) and parse_team_value(team) is not None}


def matrix_stable(options):
    """打不打稳态协议(没存过、存坏了的照默认: 不打)。"""
    value = options.get('matrix_stable')
    return value if isinstance(value, bool) else OPTIONS_DEFAULT['matrix_stable']


def mode_option(options, mode, key):
    """这个玩法的开关(MODE_OPTION_KEYS 里的); 没单独存过就照老的共用值。"""
    stored = options.get('mode_options')
    value = stored.get(mode, {}).get(key) if isinstance(stored, dict) and isinstance(stored.get(mode), dict) else None
    if isinstance(value, bool):
        return value
    return bool(options.get(key, OPTIONS_DEFAULT[key]))


def with_mode_option(options, mode, key, value):
    """改完这个玩法开关的 mode_options(新的字典, 整个赋回选项才会存盘)。"""
    stored = options.get('mode_options')
    result = {name: dict(values) for name, values in stored.items() if isinstance(values, dict)} \
        if isinstance(stored, dict) else {}
    result.setdefault(mode, {})[key] = bool(value)
    return result


def mode_style(options, mode):
    """这个本的打法(STYLES 里的, 存在 mode_options[玩法]['style']); 没存过 = 按配队表。"""
    stored = options.get('mode_options')
    values = stored.get(mode) if isinstance(stored, dict) else None
    value = values.get('style') if isinstance(values, dict) else None
    return value if value in STYLES else STYLE_PLAN


def style_label(style):
    """打法 -> 界面上显示的名字(全自动分析带「测试」)。"""
    return STYLE_LABELS.get(style, style)


def style_from_label(label):
    """界面上显示的名字 -> 打法; 认不出 None。"""
    return next((style for style, shown in STYLE_LABELS.items() if shown == label), None)


def is_auto(options, mode):
    return mode_style(options, mode) == STYLE_AUTO


def with_mode_style(options, mode, style):
    """改完这个本打法的 mode_options(新的字典, 整个赋回选项才会存盘)。"""
    stored = options.get('mode_options')
    result = {name: dict(values) for name, values in stored.items() if isinstance(values, dict)} \
        if isinstance(stored, dict) else {}
    result.setdefault(mode, {})['style'] = style if style in STYLES else STYLE_PLAN
    return result


def for_style(plan_options, auto):
    """按打法改排配队的选项(PlanOptions): 全自动分析不看配队表上手改的(挑的人、指定的轴、矩阵加删的队、
    海墟挑的信物), 都交给程序挑, 深塔按怪的抗性、主C命座、疲劳排, 海墟照同样的规矩挑(tower_auto); 按配队表不看深塔的
    怪和干扰(原来的排法, 悬停照样能看)。"""
    if auto:
        return replace(plan_options, manual={}, teams={}, matrix_teams={}, wastes_tokens={}, tower_auto=True)
    return replace(plan_options, tower_auto=False, tower_effects={})


def wastes_token_picks(options):
    """海墟每格自己挑的信物 {位置: 全名}; 返回新的字典, 改完整个赋回选项才会存盘。"""
    raw = options.get('wastes_tokens')
    if not isinstance(raw, dict):
        return {}
    return {slot: name for slot, name in raw.items() if isinstance(slot, str) and isinstance(name, str) and name}


def wastes_level_picks(options):
    """海墟勾了哪几层(按打的顺序: 1 → 11 → 无尽湍渊)。"""
    raw = options.get('wastes_levels')
    if not isinstance(raw, list):
        return WASTES_DEFAULT_LEVELS
    chosen = {value for value in raw if isinstance(value, (int, str)) and not isinstance(value, bool)}
    return tuple(level for level in WASTES_ALL_LEVELS if level in chosen)


def plan_options(options, mode, wastes_gold=None, wastes_resist=None, tower_effects=None, wastes_features=None,
                 wastes_monsters=None):
    """存的选项 -> 这个玩法的 PlanOptions(和页面上排配队用的一样, 按这个本的打法改过, 见 for_style)。
    wastes_gold / wastes_resist / wastes_features / wastes_monsters: 打本时读到的本期金色信物、每格的怪物抗性、海域特性、
    放大镜里每只怪的属性;
    tower_effects: 深塔每层的怪和深境干扰(没给就读缓存)。"""
    if mode == MODE_WASTES:
        wastes_gold = load_gold() if wastes_gold is None else wastes_gold
        wastes_resist = load_resist() if wastes_resist is None else wastes_resist
        wastes_features = load_features() if wastes_features is None else wastes_features
        wastes_monsters = load_monsters() if wastes_monsters is None else wastes_monsters
    auto = is_auto(options, mode)
    if mode == MODE_TOWER and auto:
        tower_effects = load_effects() if tower_effects is None else tower_effects
    plan = PlanOptions(allow_advanced=mode_option(options, mode, 'allow_advanced'),
                       allow_generic=mode_option(options, mode, 'allow_generic'),
                       tower_copy=tower_copy(options),
                       copy_teams=copy_teams_for_plan(options),
                       manual=manual_picks(options),
                       teams=manual_teams(options),
                       matrix_teams=matrix_team_counts(options.get('matrix_teams')),
                       matrix_stable=matrix_stable(options),
                       wastes_levels=wastes_level_picks(options),
                       wastes_tokens=wastes_token_picks(options),
                       wastes_gold=tuple(wastes_gold or ()),
                       wastes_resist=wastes_resist or {},
                       wastes_features=wastes_features or {},
                       wastes_monsters=wastes_monsters or {},
                       tower_effects=tower_effects or {})
    return for_style(plan, auto)
