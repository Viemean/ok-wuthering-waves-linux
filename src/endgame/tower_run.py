"""自动深塔的纯逻辑: 看左上角标题认在哪一页、配队 -> 要打的层、结算界面的字 -> 结果。
游戏操作在 src/task/TowerTask.py; 这里不碰游戏, 能单测。

页面标题(12-08 实机, 左上角):
  选塔页「逆境深塔」(左下「离开深境区」), 层列表「深境区 · 深境之塔」, 编队页「深境之塔 · 第3层」,
  索拉指南的周期挑战页「周期挑战」。OCR 有时吞掉中间的点, 有时读成「.」「-」, 正则都放宽。

每层右边写着什么怪、什么「深境干扰」(12-14、12-17 实机, 层列表点一层就看得到): 「挑战对象」每只怪名字下面是
属性图标和「等级100」, 怪抗自己的属性(灰图标 = 物理, 什么都不抗); 干扰写哪些属性抗性降低、提升, 哪种伤害提升。
全自动分析开打前读一遍存起来(换期作废), 每层挑哪队见 tower_model。
"""
import datetime
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from ok import Logger

from src.char.BaseChar import Elements
from src.endgame.axis_catalog import MODE_TOWER
from src.endgame.characters import ELEMENT_ZH, team_zh
from src.endgame.damage_profile import ANOMALIES
from src.endgame.formation import ELEMENT_HUE_TOLERANCE, ELEMENT_HUES, REF_WIDTH
from src.endgame.matrix_cards import join_lines
from src.endgame.planner import (
    TOWER_LABELS, TOWER_LEFT, TOWER_MIDDLE, TOWER_ORDER, TOWER_RIGHT, CopiedRow, EmptySlot, TeamPick, slot_id,
)

logger = Logger.get_logger(__name__)

PAGE_WORLD = 'world'  # 大世界(有队伍 HUD)
PAGE_PERIODIC = 'periodic'  # 索拉指南 · 周期挑战
PAGE_SELECT = 'select'  # 深境区选塔页
PAGE_FLOORS = 'floors'  # 某座塔的层列表
PAGE_FORMATION = 'formation'  # 某层的编队页
PAGE_OTHER_ZONE = 'other_zone'  # 稳定区/实验区/超载区的层列表或编队页: 不在这里打
PAGE_UNKNOWN = 'unknown'

TOWER_BY_WORD = {'残响': TOWER_LEFT, '深境': TOWER_MIDDLE, '回音': TOWER_RIGHT}
FLOOR_DIGITS = {'1': 1, '2': 2, '3': 3, '4': 4, '一': 1, '二': 2, '三': 3, '四': 4}
DEEP_ZONE = '深境区'
_SEP = r'[\s·・.\-—_:：•]*'
FORMATION_RE = re.compile(rf'(残响|深境|回音)之塔{_SEP}第{_SEP}([1-4一二三四]){_SEP}层')
FLOORS_RE = re.compile(rf'(深境区|稳定区|实验区|超载区){_SEP}(残响|深境|回音)之塔')
SELECT_RE = re.compile(r'逆境深塔')
PERIODIC_RE = re.compile(r'周期挑战')
LEAVE_ZONE_RE = re.compile(r'离开深境区')

RESULT_SUCCESS = 'success'
RESULT_FAILED = 'failed'
RESULT_SUCCESS_RE = re.compile(r'挑战成功|挑戰成功|通关|通關')
RESULT_FAILED_RE = re.compile(r'挑战失败|挑戰失敗|时间耗尽|時間耗盡|挑战结束|挑戰結束')

# 结算页和「确认纪录」框上的印记: 拿到的是金色三角(2560x1440 下的中心, 12-17 实机)
RESULT_MARKS = ((1064, 662), (1064, 754), (1064, 846))  # 「挑战成功」下面三条条件
OLD_RECORD_MARKS = ((1019, 564), (1089, 564), (1159, 564))  # 重打有成绩的层问覆不覆盖: 左边原纪录
NEW_RECORD_MARKS = ((1797, 564), (1867, 564), (1937, 564))  # 右边新纪录
MARK_GOLD = ((12, 110, 110), (32, 255, 255))  # HSV
MARK_GOLD_HALF = 20  # 中心往四边各量这么多
MARK_GOLD_SHARE = 0.15  # 金色至少占这么多算拿到(实测 0.37~0.40)


@dataclass(frozen=True)
class Page:
    kind: str
    tower: str = ''
    floor: int = 0
    zone: str = ''


def parse_title(text, extra=''):
    """左上角标题(OCR 出来拼成一串) -> Page。extra: 页面别处读到的字(选塔页左下「离开深境区」)。"""
    text = (text or '').replace(' ', '')
    if match := FORMATION_RE.search(text):
        # 编队页标题里没有区名; 从深境区的层列表点进来的才会到这里, 区名交给调用的人判断
        return Page(PAGE_FORMATION, TOWER_BY_WORD[match[1]], FLOOR_DIGITS[match[2]])
    if match := FLOORS_RE.search(text):
        tower = TOWER_BY_WORD[match[2]]
        if match[1] != DEEP_ZONE:
            return Page(PAGE_OTHER_ZONE, tower, zone=match[1])
        return Page(PAGE_FLOORS, tower, zone=match[1])
    if SELECT_RE.search(text) or LEAVE_ZONE_RE.search(extra or ''):
        return Page(PAGE_SELECT)
    if PERIODIC_RE.search(text):
        return Page(PAGE_PERIODIC)
    return Page(PAGE_UNKNOWN)


def read_result(text):
    """结算界面中间那块的字 -> RESULT_SUCCESS / RESULT_FAILED / None(还没出结果)。"""
    text = (text or '').replace(' ', '')
    if RESULT_FAILED_RE.search(text):
        return RESULT_FAILED
    if RESULT_SUCCESS_RE.search(text):
        return RESULT_SUCCESS
    return None


def gold_marks(frame, points):
    """points 这几处有几个印记是金色的(拿到了)。"""
    k, half = frame.shape[1] / REF_WIDTH, MARK_GOLD_HALF
    count = 0
    for x, y in points:
        x1, y1, x2, y2 = (max(0, int(round(value * k))) for value in (x - half, y - half, x + half, y + half))
        crop = frame[y1:y2, x1:x2]
        if crop.size and cv2.inRange(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV), *MARK_GOLD).mean() / 255 >= MARK_GOLD_SHARE:
            count += 1
    return count


@dataclass
class FloorJob:
    tower: str
    floor: int
    pick: TeamPick

    @property
    def order(self):
        """一二三号位的类名。"""
        return tuple(self.pick.order or self.pick.entry.members)

    @property
    def label(self):
        return f'{TOWER_LABELS.get(self.tower, self.tower)} {self.floor} 层'

    @property
    def team_label(self):
        return team_zh(self.order, self.pick.entry.rover_form, self.pick.entry.play_modes)


def floor_jobs(plan, towers=TOWER_ORDER):
    """深塔配队 -> 要打的层(按 残响 1~4、回音 1~4、深境 1~4)和提示(没排上队的层)。复写的层不用打, 不出现。"""
    jobs, notes = [], []
    for row in plan.rows:
        key = getattr(row, 'key', ())
        if len(key) != 3 or key[0] != MODE_TOWER or isinstance(row, CopiedRow):
            continue
        tower, floor = key[1], key[2]
        if tower not in towers:
            continue
        if isinstance(row, EmptySlot):
            notes.append(f'{TOWER_LABELS.get(tower, tower)} {floor} 层没排上队({row.reason}), 跳过')
        elif isinstance(row, TeamPick):
            jobs.append(FloorJob(tower, floor, row))
    jobs.sort(key=lambda job: (towers.index(job.tower), job.floor))
    return jobs, notes


def towers_in(jobs):
    """要进的塔, 按打的顺序, 不重复。"""
    seen = []
    for job in jobs:
        if job.tower not in seen:
            seen.append(job.tower)
    return seen


# ---------------- 每层的怪和深境干扰 ----------------

EFFECT_FILE = Path('cache') / 'endgame' / 'tower_floors.json'
ELEMENT_BY_ZH = {zh: element for element, zh in ELEMENT_ZH.items()}
_ELEMENTS = '|'.join(ELEMENT_BY_ZH)
RES_CHANGE_RE = re.compile(rf'((?:(?:{_ELEMENTS})抗性[和与及、,，]?)+)(降低|提升|减少|增加)')
DAMAGE_UP_RE = re.compile(rf'({_ELEMENTS})伤害(?:加成)?(?:最终)?(?:提升|增加)')
ELEMENT_WORD_RE = re.compile(_ELEMENTS)
# 说明里提到这些字就算偏向这个体系(体系名和自动矩阵一样, 见 matrix_model)
EFFECT_SYSTEMS = (
    ('异常效应', ('异常',) + ANOMALIES),  # 霜渐 聚爆 电磁 风蚀 光噪 虚湮(以前把聚爆写成了焚灼)
    ('谐度破坏', ('谐度', '偏移', '震谐')),
    ('同奏', ('同奏',)),
    ('声骸技能', ('声骸',)),
)
EFFECT_END_RE = re.compile(r'挑战目标|挑戰目標|挑战对象')
EFFECT_HEAD_RE = re.compile(r'挑战记录已复写|挑戰記錄已複寫|深境干扰|深境干擾|推荐属性|推薦屬性')
RESET_RE = re.compile(r'(\d{1,2})\s*天\s*(\d{1,2})\s*小?时')
_SIMPLIFIED = str.maketrans('異諧壞聲應體擊協傷強擴張點熱導電氣動滅飛達無陣礎響輪', '异谐坏声应体击协伤强扩张点热导电气动灭飞达无阵础响轮')


@dataclass(frozen=True)
class Enemy:
    """一只怪: 抗自己的属性; element = None 是物理(什么都不抗), 或者图标没认出来。"""
    name: str = ''
    element: object = None
    level: int = 0


@dataclass(frozen=True)
class FloorEffect:
    """一层的怪和深境干扰: favored = 抗性降低、伤害提升的属性; disfavored = 抗性提升的属性; systems = 偏向的体系;
    enemies = 右边「挑战对象」的怪; text = 干扰原文(tower_buffs 拆开算每队吃多少)。"""
    favored: tuple = ()
    disfavored: tuple = ()
    systems: tuple = ()
    enemies: tuple = ()
    text: str = field(default='', compare=False)

    @property
    def resisted(self):
        """怪抗哪些属性(主C是这些属性的队 = 逆抗性)。"""
        return _unique(enemy.element for enemy in self.enemies if enemy.element is not None)

    def describe_enemies(self):
        """「冷凝x3」「导电x2、物理」; 没读到 ''。"""
        counts = Counter(ELEMENT_ZH.get(enemy.element, '物理') for enemy in self.enemies)
        return '、'.join(f'{word}x{count}' if count > 1 else word for word, count in counts.items())

    def summary(self):
        """「怪: 冷凝x3; 干扰: 利导电、湮灭 抗冷凝、气动 同奏」(日志、配队表悬停)。"""
        return f'怪: {self.describe_enemies() or "没读到"}; 干扰: {self.describe()}'

    def describe(self):
        parts = []
        if self.favored:
            parts.append('利' + '、'.join(ELEMENT_ZH.get(element, str(element)) for element in self.favored))
        if self.disfavored:
            parts.append('抗' + '、'.join(ELEMENT_ZH.get(element, str(element)) for element in self.disfavored))
        if self.systems:
            parts.append('、'.join(self.systems))
        return ' '.join(parts) or '没有属性、体系偏向'


def _unique(items):
    return tuple(dict.fromkeys(items))


def parse_floor_effect(text):
    """层列表右边「深境干扰」那块的字(到「挑战目标」为止) -> FloorEffect。"""
    text = str(text or '').translate(_SIMPLIFIED).replace(' ', '')
    text = EFFECT_HEAD_RE.sub('', EFFECT_END_RE.split(text, 1)[0])
    favored, disfavored = [], []
    for match in RES_CHANGE_RE.finditer(text):
        elements = [ELEMENT_BY_ZH[word] for word in ELEMENT_WORD_RE.findall(match[1])]
        (favored if match[2] in ('降低', '减少') else disfavored).extend(elements)
    favored += [ELEMENT_BY_ZH[word] for word in DAMAGE_UP_RE.findall(text)]
    systems = [system for system, words in EFFECT_SYSTEMS if any(word in text for word in words)]
    favored = _unique(element for element in favored if element not in disfavored)
    return FloorEffect(favored, _unique(disfavored), tuple(systems), text=text)


# 「等级100」左边的属性图标(2560 下, 12-17 实机 12 层 21 个): 50 见方的方框, 框线是这个属性的颜色, 半透明, 后面的画面会
# 透过来, 所以量「框线比框里、框外亮的那点颜色」; 物理的框是灰的(饱和度 0.24~0.35, 有属性的 0.56 以上)。
# 720p 下 OCR 有时把图标一起读进「等级」那块, 位置从字的右边往回算
LEVEL_TEXT_RE = re.compile(r'等[级級]\s*(\d{1,3})$')
LEVEL_TEXT_WIDTHS = {1: 98, 2: 115, 3: 132}
ICON_TO_TEXT = 34  # 图标中心到「等」字左边
ICON_HALF = 24
ICON_SEARCH = (8, 6)  # OCR 的框左右、上下会差几像素: 在这个范围里找方框
ICON_LINE_GAP = 4  # 框线里外各隔这么远量底色
ICON_MIN_SATURATION = 0.45
ICON_TILE = 40  # 中心往外取这么大一块
NAME_OFFSET = (-58, -65)  # 怪的名字: 左边比「等」字左边这么多, 中线比「等级」高这么多
NAME_TOLERANCE = (30, 22)


def icon_element(frame, x, y):
    """(x, y)(2560 下)附近那个属性图标是什么属性; 物理、没找到方框 None。"""
    k = frame.shape[1] / REF_WIDTH
    x1, y1, x2, y2 = (int(round(value * k)) for value in (x - ICON_TILE, y - ICON_TILE, x + ICON_TILE, y + ICON_TILE))
    tile = frame[max(0, y1):y2, max(0, x1):x2]
    if tile.shape[0] < (y2 - y1) * 0.9 or tile.shape[1] < (x2 - x1) * 0.9:
        return None
    size = 2 * ICON_TILE
    tile = cv2.resize(tile[..., :3], (size, size), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    inner = ICON_HALF - 8  # 四个角是切掉的, 量边线中间那段
    rows = {dx: tile[:, ICON_TILE + dx - inner:ICON_TILE + dx + inner].mean(axis=1)
            for dx in range(-ICON_SEARCH[0], ICON_SEARCH[0] + 1)}
    columns = {dy: tile[ICON_TILE + dy - inner:ICON_TILE + dy + inner].mean(axis=0)
               for dy in range(-ICON_SEARCH[1], ICON_SEARCH[1] + 1)}

    def line(profile, at):
        return profile[at] - (profile[at - ICON_LINE_GAP] + profile[at + ICON_LINE_GAP]) / 2

    best, color = 0.0, None
    for dx, row in rows.items():
        for dy, column in columns.items():
            sides = np.stack([line(row, ICON_TILE + dy - ICON_HALF), line(row, ICON_TILE + dy + ICON_HALF),
                              line(column, ICON_TILE + dx - ICON_HALF), line(column, ICON_TILE + dx + ICON_HALF)])
            score = float(np.maximum(sides, 0).sum(axis=1).min())
            if score > best:
                best, color = score, np.maximum(sides.mean(axis=0), 0)
    if color is None or color.max() <= 0 or (color.max() - color.min()) / color.max() < ICON_MIN_SATURATION:
        return None
    hue = int(cv2.cvtColor(np.uint8([[color / color.max() * 255]]), cv2.COLOR_BGR2HSV)[0, 0, 0])

    def distance(center):
        return min(abs(hue - center), 180 - abs(hue - center))

    element, center = min(ELEMENT_HUES.items(), key=lambda item: distance(item[1]))
    return element if distance(center) <= ELEMENT_HUE_TOLERANCE else None


def read_enemies(texts, frame):
    """层列表右边 OCR 出来的字(带位置, 画面像素)+ 那帧画面 -> (Enemy, …), 从上到下、从左到右。"""
    k = frame.shape[1] / REF_WIDTH
    found = []
    for text in texts or ():
        match = LEVEL_TEXT_RE.search(text.name.replace(' ', ''))
        if match is None:
            continue
        left = (text.x + text.width) / k - LEVEL_TEXT_WIDTHS[len(match[1])]
        middle = (text.y + text.height / 2) / k
        name = next((other.name.strip() for other in texts if other is not text
                     and abs(other.x / k - left - NAME_OFFSET[0]) <= NAME_TOLERANCE[0]
                     and abs((other.y + other.height / 2) / k - middle - NAME_OFFSET[1]) <= NAME_TOLERANCE[1]), '')
        found.append((round(middle / 60), left, Enemy(name, icon_element(frame, left - ICON_TO_TEXT, middle),
                                                      int(match[1]))))
    return tuple(enemy for _row, _left, enemy in sorted(found, key=lambda item: item[:2]))


def panel_lines(texts):
    """OCR 出来的字按行拼起来(上到下, 一行里左到右); 一行以「%」「秒」结尾补句号(两条干扰中间常没有标点)。"""
    lines = []
    for text in sorted(texts or (), key=lambda item: item.y + item.height / 2):
        middle = text.y + text.height / 2
        if lines and middle - lines[-1][0] < text.height * 0.6:
            lines[-1][1].append(text)
        else:
            lines.append((middle, [text]))
    return join_lines(''.join(item.name for item in sorted(row, key=lambda item: item.x)) for _middle, row in lines)


def read_floor(texts, frame):
    """层列表点了一层以后右边那块: OCR 出来的字 + 那帧画面 -> FloorEffect(怪和干扰)。"""
    return replace(parse_floor_effect(panel_lines(texts)), enemies=read_enemies(texts, frame))


def parse_reset(text):
    """选塔页左上「距周期重置 21天0小时」-> timedelta; 读不出 None。"""
    match = RESET_RE.search(str(text or '').replace(' ', ''))
    return datetime.timedelta(days=int(match[1]), hours=int(match[2])) if match else None


def effect_slot(tower, floor):
    return slot_id((MODE_TOWER, tower, floor))


def save_effects(effects, refresh=None, path=None, now=None):
    """存读到的每层的怪和深境干扰 {effect_slot: FloorEffect}; refresh = 离周期重置还有多久(到时作废)。"""
    now = now or datetime.datetime.now()
    data = {
        'slots': {slot: {'favored': [element.name for element in effect.favored],
                         'disfavored': [element.name for element in effect.disfavored],
                         'systems': list(effect.systems),
                         'enemies': [{'name': enemy.name, 'level': enemy.level,
                                      'element': enemy.element.name if enemy.element is not None else None}
                                     for enemy in effect.enemies],
                         'text': effect.text}
                  for slot, effect in effects.items()},
        'expires': (now + refresh).isoformat(timespec='minutes') if refresh is not None else None,
    }
    path = Path(path or EFFECT_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    temp.replace(path)


def load_effects(path=None, now=None):
    """{effect_slot: FloorEffect}: 读过、还没到周期重置的; 不然 {}。12-17 以前存的没读怪, 当没读过。"""
    try:
        raw = json.loads(Path(path or EFFECT_FILE).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read tower effects failed: {e}')
        return {}
    if not isinstance(raw, dict):
        return {}
    expires = raw.get('expires')
    try:
        if not expires or (now or datetime.datetime.now()) >= datetime.datetime.fromisoformat(expires):
            return {}
    except (TypeError, ValueError):
        return {}

    def element(name):
        return Elements.__members__.get(name) if isinstance(name, str) else None

    def elements(names):
        return tuple(found for found in map(element, names or ()) if found is not None)

    effects = {}
    for slot, item in (raw.get('slots') or {}).items():
        if isinstance(slot, str) and isinstance(item, dict) and isinstance(item.get('enemies'), list):
            enemies = tuple(Enemy(str(enemy.get('name') or ''), element(enemy.get('element')),
                                  enemy['level'] if isinstance(enemy.get('level'), int) else 0)
                            for enemy in item['enemies'] if isinstance(enemy, dict))
            effects[slot] = FloorEffect(elements(item.get('favored')), elements(item.get('disfavored')),
                                        tuple(str(system) for system in item.get('systems') or ()), enemies,
                                        str(item.get('text') or ''))
    return effects
