"""自动海墟(冥歌海墟)的纯逻辑: 认页面, 读地图 / 海域详情 / 信物一览的字, 这一层用谁、带什么信物。
游戏操作在 src/task/WastesTask.py; 这里不碰游戏, 能单测。读字的函数都吃 [Text(x, y, 字)](2560x1440 下的中心点)。

界面(12-09 实机):
  索拉指南 · 周期挑战 左边「冥歌海墟」→ 右边 再生海域(7~11 层, 每期刷新)/ 禁忌海域(常驻, 1~6 层)两张卡各有「前往」
  → 地图: 一整张往下滚的图, 上面禁忌海域 1~6 层(副标题「禁忌海域」), 往下接再生海域 7~11 层(「再生海域-海隙」);
    无尽湍渊单独一段(「再生海域-湍渊」, 有时副标题没跟着变, 认船上「无尽湍渊」那几个字)。
    右边箭头 上(2335,532)/下(2335,948) 在三处跳: 禁忌海域顶上(1~3 层) ⇄ 再生海域 7、8 层 ⇄ 无尽湍渊;
    左下「信物一览」「无尽记录」「再生海域奖励(8/8)」「刷新时间」。
    每层: 层号大数字(压在锚的图上, 整屏读字常漏掉), 下面 85 像素是名字, 名字右边「积分：4440」(没打过没有);
    点船身 = 数字往右 295、往上 27(点名字没反应)。后台滚轮一格挪多少不固定(10~35 像素), 每次读完字再决定。
  → 海域详情(禁忌海域、再生海域一个样): 标题「海域详情」; 右边「急潮-上半 2220」「怪物特性 导电抗性」
    「关卡特性 … 协奏能量回复至100%」、「队伍一」一行(三个圆头像 + 右边信物格), 下半同样(共鸣能量); 左边 名字、积分、
    海域特性、通关目标、挑战目标(积分达到 1500 B / 2500 A / 3500 S); 右下「开启挑战」(打过是「再次挑战」)和
    「重置」(清成绩, 不点; 没成绩时没有); 队里有双模态角色时「重置」左边多一个 ✦。
    「怪物特性」有抗性标签时那行比写「无」的高一截, 下面整页往下挪(9 层: 队伍一 +13、队伍二 +29 像素),
    两队的坐标照「队伍一」「队伍二」字的位置挪(row_shift / team_spots)。
    「怪物特性」那行右头有个放大镜 → 怪物详情(12-21 实机无尽湍渊, 见 read_monsters): 写「无」的半场怪各是各的属性。
    点队伍那一行, 左边出来角色列表(formation.WASTES_LIST), 这时「重置」那个位置变成「角色详情」。
    点信物格 → 信物一览(parse_picker): 打开时停在现在带的那个上(停在下面时金色那排被标题挡掉一半); 选一个点「携带」
    回海域详情(带着的那个按钮也是「携带」; 次数用完「数量不足」, 眷属没解锁「未解锁」), esc 不换;
    次数整个冥歌海墟一期共用(禁忌海域、再生海域里看到的一样)。✦ → 共鸣模态临时切换(页签 队伍一/队伍二)。
    右上 X 回地图(esc 在这页没用)。换队、换信物不清成绩(实机看过)。
"""
import datetime
import json
import re
from collections import Counter, namedtuple
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from ok import Logger
from src.endgame.axis_catalog import MODE_WASTES
from src.endgame.characters import ELEMENT_ZH
from src.endgame.formation import ELEMENT_HUE_TOLERANCE, ELEMENT_HUES, REF_WIDTH
from src.endgame.matrix_cards import join_lines
from src.endgame.planner import WASTES_ENDLESS, WASTES_HALVES, WASTES_LOWER, WASTES_UPPER, slot_id, wastes_level_label
from src.endgame.wastes_tokens import BLUE, GOLD, GREEN, GREEN_TOKENS, PURPLE, TIER_ROWS, find_token, normalize

logger = Logger.get_logger(__name__)

Text = namedtuple('Text', 'x y text')

PAGE_MAP = 'map'  # 地图(海隙 / 湍渊)
PAGE_DETAIL = 'detail'  # 海域详情
PAGE_PICKER = 'picker'  # 信物一览
PAGE_MODES = 'modes'  # 共鸣模态临时切换
PAGE_MONSTERS = 'monsters'  # 怪物详情(海域详情上点放大镜开的框)
VIEW_FORBIDDEN, VIEW_GAP, VIEW_ABYSS = 'forbidden', 'gap', 'abyss'  # 地图的三段

WASTES_BOOK_RE = re.compile(r'冥歌海墟')
MAP_TITLE_RE = re.compile(r'冥歌海墟')
DETAIL_TITLE_RE = re.compile(r'海域详情|海域詳情')
PICKER_TITLE_RE = re.compile(r'信物.?览|信物.?覽')
MODES_TITLE_RE = re.compile(r'共鸣模态|共鳴模態')
MONSTERS_TITLE_RE = re.compile(r'怪物详情|怪物詳情')
GAP_RE = re.compile(r'海隙')
FORBIDDEN_RE = re.compile(r'禁忌海域')
ABYSS_RE = re.compile(r'湍渊|湍淵')
REGEN_RE = re.compile(r'再生海域')
HALF_RE = re.compile(r'^(.{1,8}?)\s*[-—一~～_]\s*(上半|下半)\s*$')
SCORE_RE = re.compile(r'^\s*(\d{1,6})\s*$')
RESIST_RE = re.compile(r'(热熔|冷凝|导电|气动|衍射|湮灭)抗性')
TOTAL_RE = re.compile(r'积分\s*[:：]?\s*(\d{1,6})')
TARGET_ROW_RE = re.compile(r'积分达到|積分達到')
FEATURE_RE = re.compile(r'^海域特性')
FEATURE_END_RE = re.compile(r'通关目标|通關目標|挑战目标|挑戰目標')
TARGET_SCORE_RE = re.compile(r'^\s*(\d{3,6})\s*$')
RETRY_RE = re.compile(r'再次挑战|再次挑戰')
REFRESH_RE = re.compile(r'刷新时间\s*[:：]?\s*(?:(\d+)\s*天)?\s*(?:(\d+)\s*小时)?')
LEVEL_RE = re.compile(r'^\s*(1[01]|[1-9])\s*$')
NAME_RE = re.compile(r'^[\u4e00-\u9fff]{2,5}$')  # 地图上每层的名字(禁忌海域四个字, 再生海域两个字)
MAP_SKIP_RE = re.compile(r'信物|一览|一覽|无尽|無盡|记录|記錄|再生|禁忌|海域|冥歌|积分|積分|特征|刷新|奖励|獎勵|湍渊|海隙|周期')
ENDLESS_RE = re.compile(r'无尽湍渊|無盡湍淵')
COUNT_RE = re.compile(r'^\s*([0-2]|8|∞|oo|OO|co)\s*$')
UNLIMITED_RE = re.compile(r'不限制使用次数|无限次')
UNUSABLE_RE = re.compile(r'数量不足|數量不足|未解锁|未解鎖')
ELEMENT_BY_ZH = {zh: element for element, zh in ELEMENT_ZH.items()}

# ---- 地图(2560 下) ----
MAP_UP = (2335, 532)  # 右边箭头: 湍渊 → 海隙
MAP_DOWN = (2335, 948)  # 海隙 → 湍渊
HULL_OFFSET = (295, -27)  # 船身 = 层号数字 + 这个
NAME_BELOW = (60, 125)  # 名字在数字下面这么多
ENDLESS_HULL_OFFSET = (251, -185)  # 湍渊那段: 船身 = 「无尽湍渊」字 + 这个
ENDLESS_HULL = (1357, 605)  # 字没认到时
MAP_SAFE = (260, 200, 2200, 1240)  # 点船身的安全范围(右边箭头、左下按钮、底边都躲开)
MAP_LEFT_PANEL = (0, 840, 780, 1440)  # 左下「信物一览」「无尽记录」「奖励」
MAP_BUTTON_LABELS = ('信物一览', '无尽记录', '奖励')  # 左下按钮的字(1080p 下会认错一个字: 「信物一览」认成「言物」)
REFRESH_DAYS_MAX = 60  # 离刷新最多这么多天, 读出更多是认错了(1080p 下「11天」认成过「111天」)
MAP_CENTER_Y = 720
MAP_SEARCH_NOTCHES = 30  # 没看到要的层: 一次滚这么多格(一格 10~35 像素, 最多挪 1000 来像素, 不会跳过一层)
MAP_NUDGE = 10  # 看到了但船身太靠边: 往中间挪这么多格
MAP_NAME_AREA = (300, 150, 2250, 1435)  # 每层名字在这里面(上面是标题, 右边是箭头)
MAP_SUBTITLE = (0, 140, 1075, 230)  # 左上副标题: 禁忌海域 / 再生海域-海隙 / 再生海域-湍渊
DIGIT_ABOVE = 85  # 层号中心在名字上面这么多
DIGIT_PER_CHAR = 15.5  # 层号对着名字左边: 名字每多一个字, 层号比名字中心往左这么多
DIGIT_BOX = (38, 125, 45)  # 单独读层号的小块: 层号 x 左右 38, 名字上面 125~45
FORBIDDEN_LAST = 6  # 1~6 层是禁忌海域, 7~11 再生海域
FORBIDDEN_NAMES = ('海妖葬地', '无光祸墟', '湮雾深巢', '哀潮雾廊', '陨星流海', '沉骨回湾')  # 禁忌海域 1~6 层(常驻挑战)
VIEW_LEVELS = {VIEW_FORBIDDEN: (1, 8), VIEW_GAP: (6, 11)}  # 这段地图上看得到的层号(交界的一两层两边都能露出来)

# ---- 周期挑战页(2560 下) ----
BOOK_PANEL_X = 921  # 右边各区的卡片在这往右(左边是逆境深塔 / 冥歌海墟 / 终焉矩阵的列表, 冥歌海墟下面也写着「再生海域」)
GO_RE = re.compile(r'^\s*前往\s*$')
ZONE_TITLES = {VIEW_FORBIDDEN: FORBIDDEN_RE, VIEW_GAP: re.compile(r'再生海域')}

# ---- 海域详情(2560 下) ----
# 两队那一行的坐标是「怪物特性 无」的版式量的(7 层、1 层、无尽湍渊); 有抗性标签时整页往下挪(12-09 9 层导电抗性:
# 队伍一 +13、队伍二 +29), 用的时候按 row_shift 算的偏移挪(team_spots)。圆头像偏 29 像素就出了认头像的框。
TEAM_ROWS = {WASTES_UPPER: (1150, 560), WASTES_LOWER: (1150, 1018)}  # 点队伍那一行(打开 / 换到这队的角色列表)
TOKEN_SLOTS = {WASTES_UPPER: (2180, 560), WASTES_LOWER: (2183, 1020)}
TEAM_CIRCLES = {  # 一二三号位的圆头像(头像 136~148, 认准 0.84~0.96, 和第二像差 0.3 以上)
    WASTES_UPPER: ((1510, 560), (1655, 560), (1805, 560)),
    WASTES_LOWER: ((1505, 1018), (1655, 1018), (1803, 1018)),
}
TEAM_LABEL_RE = re.compile(r'^[队隊]伍([一二—=-])$')
TEAM_LABEL_Y = {WASTES_UPPER: 535, WASTES_LOWER: 990}  # 「队伍一」「队伍二」字的 y(同一个版式)
HALF_TITLE_Y = {WASTES_UPPER: 270, WASTES_LOWER: 732}  # 半场标题的 y(同上)
TEAM_BELOW_TITLE = (200, 340)  # 「队伍X」字在半场标题下面这么多才算(实机 258~279)
RESIST_ROW_EXTRA = 14  # 有抗性标签的「怪物特性」那行比写「无」的高这么多(没读到「队伍X」字时估偏移用)
ROW_SHIFT_MAX = 120  # 算出来挪得比这还多当读岔了, 不挪
MODE_BUTTON = (1527, 1320)  # ✦ 共鸣模态临时切换
MODE_TABS = {WASTES_UPPER: (608, 317), WASTES_LOWER: (1237, 317)}
START_POINT = (2100, 1320)  # 开始挑战 / 再次挑战
CLOSE_POINT = (2410, 85)  # 右上 X
RESET_POINT = (1703, 1320)  # 「重置」/「角色详情」: 绝不点
HALF_SCORE_X = 2000  # 半场分数在这往右
RESIST_BAND = (40, 115)  # 「怪物特性」那行在半场标题下面这么多
LEFT_PANEL_X = 800  # 左边一栏在这往左
MONSTER_ROW_RE = re.compile(r'^怪物特性')

# ---- 怪物详情(2560 下, 12-21 实机无尽湍渊) ----
# 「怪物特性」那行右头的放大镜(y 同那行字; 无尽湍渊 上半 336、下半 788)打开, 左上标题「怪物详情」(和共鸣模态面板的
# 标题一块, formation.MODE_TITLE_BOX), 页签「上半场」「下半场」(选中的土黄底, 没选中的黑底; 点哪半的放大镜开哪半),
# 下面「怪物特性」「关卡特性」「怪物列表」: 每只怪一张小卡, 一排三张, 名字下面是属性图标和「Lv.100」。
# 属性图标 50 见方: 框线是这个属性的颜色(和角色卡、深塔怪的属性色一个色相: 冷凝 102、湮灭 163), 里面深色底白图案。
# 怪抗自己的属性。esc 关掉回海域详情。
MAGNIFIER_X = 2366
MAGNIFIER_BELOW_TITLE = 62  # 没读到「怪物特性」字时: 放大镜在半场标题下面这么多
MONSTER_TABS = {WASTES_UPPER: (474, 276), WASTES_LOWER: (822, 276)}
MONSTER_TAB_PROBE = {WASTES_UPPER: (340, 262), WASTES_LOWER: (690, 262)}  # 页签字左边一小块底色: 选中的亮
MONSTER_TAB_BRIGHT = 100  # 底色亮度(HSV 的 V)比这高是选中的(实机 163 / 没选中 0)
MONSTER_LIST_TOP = 720  # 「怪物列表」(682)下面才是怪(上面是怪物特性、关卡特性)
MONSTER_LEVEL_RE = re.compile(r'^[Ll][Vv]\s*[.,·。]?\s*(\d{1,3})$')
# 「Lv.100」中心往左: 图标在字左边 11~60(字宽 120, 中心 x 比左边多 60); 等级数字少一位字窄一截, 在这一段里找框线
MONSTER_ICON_SPAN = (150, 52)
MONSTER_ICON_HALF = 30  # 图标上下(中心和字同高)
MONSTER_ICON_MIN_PIXELS = 0.03  # 框线(高饱和)至少占这一块这么多(实机 0.08; 灰框 = 物理, 不抗)
MONSTER_LINE_GAP = 40  # 一排怪的「Lv.」y 差不到这么多(两排差 174)
MONSTER_NAME_ABOVE = (40, 90)  # 名字在「Lv.」上面这么多(实机 64)
MONSTER_NAME_LEFT = (-130, 40)  # 名字中心 x 减「Lv.」中心 x 在这中间(名字居左, 实机 -50)

# ---- 结算页(2560 下, 12-09 实打 7 层) ----
# 「挑战结束」; 上半场 1410(清剿积分 710 / 轮次积分 700)、下半场 1490; 「新纪录」、评级、总分 2900;
# 左下「返回海墟」, 右下「继续挑战」(下面写「即将前往无尽湍渊-第12层」, 无尽湍渊算第 12 层)。esc 没用。
RESULT_TITLE_RE = re.compile(r'挑战结束|挑戰結束|挑战成功|挑戰成功|挑战失败|挑戰失敗')
RESULT_HALF_RE = re.compile(r'^(上|下)半[场場]$')
RESULT_BACK_RE = re.compile(r'^返回海[墟域]$')
RESULT_RECORD_RE = re.compile(r'新纪录|新紀錄')
RESULT_BACK = (911, 1258)  # 「返回海墟」(字没认到时点这)
RESULT_SCORE_X = 1400  # 半场总分在这往右(和「上半场」同一行)
RESULT_TOTAL = (1280, 200, 1000, 1220)  # 总分大字: 屏幕正中 x ± 200, y 在这两个数中间

# ---- 信物一览(2560 下) ----
PICKER_COLUMNS = tuple(232 + 238 * index for index in range(6))  # 每排 6 个, 图标中心 x
PICKER_ROW_PITCH = 328  # 金/紫/蓝/绿 四排「X信物」字之间
PICKER_COIN_DY = 145  # 图标中心在排名字下面这么多
PICKER_COUNT = (61, 188)  # 次数在图标中心右边 61、排名字下面 188
PICKER_NAME_DY = 237  # 名字在排名字下面这么多
PICKER_ROW_TOLERANCE = 28
PICKER_VISIBLE_Y = (230, 1290)  # 图标中心在这中间才点(上面是标题, 被它挡了一半的不算; 下面是「携带」那一条)
PICKER_TRACK = (1697, 1200)  # 往下翻: 点滚动条下面(绿色那排就露出来了)
PICKER_TRACK_TOP = (1697, 300)
CARRY_POINT = (2110, 1313)
PICKER_BUTTON_Y = (1250, 1380)  # 右下「携带」那一条(下面是特征码)
PICKER_TITLE_X = 1750  # 右边说明栏在这往右
# 说明栏: 标题(220)、「信物」(282)、效果说明(612 起, 一两行)、「该信物在冥歌海墟中最多使用2次」(728~784)、故事(823 起)
PICKER_DESC_Y = (400, 800)  # 效果说明在这中间(没读到次数那行时到 800 为止)
PICKER_USES_RE = re.compile(r'该信物在冥歌海墟中|該信物在冥歌海墟中')
TIER_ORDER = (GOLD, PURPLE, BLUE, GREEN)

RESIST_FILE = Path('cache') / 'endgame' / 'wastes_levels.json'


def _clean(text):
    return str(text or '').replace(' ', '')


def texts_in(rows, x1=0, y1=0, x2=10000, y2=10000):
    return [row for row in rows if x1 <= row.x <= x2 and y1 <= row.y <= y2]


def join(rows):
    return ' '.join(row.text for row in sorted(rows, key=lambda row: (round(row.y / 20), row.x)))


# ---------------- 认页面 ----------------

def parse_page(title):
    """左上角标题那块的字 -> PAGE_*; 认不出 ''(交给深塔那套认大世界 / 周期挑战)。"""
    title = _clean(title)
    if PICKER_TITLE_RE.search(title):
        return PAGE_PICKER
    if MODES_TITLE_RE.search(title):
        return PAGE_MODES
    if MONSTERS_TITLE_RE.search(title):
        return PAGE_MONSTERS
    if DETAIL_TITLE_RE.search(title):
        return PAGE_DETAIL
    if MAP_TITLE_RE.search(title):
        return PAGE_MAP
    return ''


# ---------------- 地图 ----------------

@dataclass
class MapView:
    view: str = ''  # VIEW_FORBIDDEN / VIEW_GAP / VIEW_ABYSS / ''(没认出)
    levels: dict = field(default_factory=dict)  # {层号: (数字 x, 数字 y)}
    names: dict = field(default_factory=dict)  # {层号: 地图上的名字}(进了海域详情核对是不是这层)
    endless: tuple = None  # 「无尽湍渊」字的位置
    refresh: object = None  # 离再生海域刷新还有多久(timedelta)


def parse_refresh(text):
    match = REFRESH_RE.search(_clean(text))
    if match is None or not (match[1] or match[2]) or int(match[1] or 0) > REFRESH_DAYS_MAX:
        return None
    return datetime.timedelta(days=int(match[1] or 0), hours=int(match[2] or 0))


def map_names(rows):
    """地图上每层的名字(两到五个汉字; 标题、左下按钮那些字按字排除, 不按位置: 层的名字会滚到左下按钮旁边,
    12-09 打完 7 层回地图时 8 层「涡流」在 (632, 1084)), 从上到下。"""
    x1, y1, x2, y2 = MAP_NAME_AREA
    names = [row for row in rows if NAME_RE.match(_clean(row.text)) and not MAP_SKIP_RE.search(row.text)
             and x1 <= row.x <= x2 and y1 <= row.y <= y2 and not _button_text(row)]
    return sorted(names, key=lambda row: row.y)


def _button_text(row):
    """左下按钮的字认错了一半以内(1080p 下「信物一览」认成「言物」, 混进层的名字里就把下面的层号全排错了)。
    在按钮那块、又和按钮的字差不多才算: 层的名字滚到按钮旁边照样认。"""
    x1, y1, x2, y2 = MAP_LEFT_PANEL
    text = _clean(row.text)
    if not (x1 <= row.x <= x2 and y1 <= row.y <= y2) or not text:
        return False
    for label in MAP_BUTTON_LABELS:
        for start in range(len(label) - len(text) + 1):
            if sum(a != b for a, b in zip(label[start:start + len(text)], text)) <= len(text) // 2:
                return True
    return False


def same_level_name(map_name, detail_name, others=()):
    """地图上这层的名字和海域详情里的是不是同一层。一样的算; 一样长、只差一个字(1080p 下「涡流」常认成「呙流」),
    详情里的名字又不正好是地图上别的层(others)的, 也算。"""
    a, b = normalize(map_name), normalize(detail_name)
    if a == b:
        return True
    if len(a) != len(b) or len(a) < 2 or sum(x != y for x, y in zip(a, b)) > 1:
        return False
    return all(normalize(other) != b for other in others)


def digit_point(name):
    """名字上面那个层号大数字的中心(估的): 层号对着名字左边, 在名字上面 85。"""
    return name.x - DIGIT_PER_CHAR * (len(_clean(name.text)) - 2), name.y - DIGIT_ABOVE


def digit_box(name):
    """单独放大读层号的那一小块(2560 下): (x1, y1, x2, y2)。"""
    x, _y = digit_point(name)
    half, top, bottom = DIGIT_BOX
    return x - half, name.y - top, x + half, name.y - bottom


def map_view_kind(rows):
    """地图是哪一段: 船上「无尽湍渊」那几个字在 = 湍渊(副标题有时没跟着变); 不然看左上副标题。"""
    if any(ENDLESS_RE.search(row.text) and row.x > LEFT_PANEL_X for row in rows):
        return VIEW_ABYSS
    subtitle = join(texts_in(rows, *MAP_SUBTITLE))
    if GAP_RE.search(subtitle):
        return VIEW_GAP
    if ABYSS_RE.search(subtitle):
        return VIEW_ABYSS
    if FORBIDDEN_RE.search(subtitle):
        return VIEW_FORBIDDEN
    return ''


def parse_map(rows):
    """地图上的字 -> MapView。层号压在锚的图上, 整屏读字常漏掉(任务会在名字上面单独放大再读, 读到的也塞进 rows):
    名字从上到下排就是连着的层号, 认出来的层号(在名字上面 60~125)各投一票「第几个名字是几层」, 票多的算数;
    投出来的层号得在这段地图看得到的范围里(禁忌海域 1~8、海隙 6~11), 把认错的(「1」认成「7」)筛掉;
    一个层号都没读出来时, 禁忌海域 1~6 层的名字也能投。"""
    view = map_view_kind(rows)
    names = map_names(rows)
    seen = {}
    for index, name in enumerate(names):
        for row in rows:
            match = LEVEL_RE.match(row.text)
            if match and NAME_BELOW[0] <= name.y - row.y <= NAME_BELOW[1] and abs(name.x - row.x) <= 90:
                seen[index] = (int(match[1]), (row.x, row.y))
                break
    low, high = VIEW_LEVELS.get(view, (1, 11))
    votes = Counter(level - index for index, (level, _point) in seen.items()
                    if low <= level - index and level - index + len(names) - 1 <= high)
    if not votes:  # 一个层号都没读出来: 禁忌海域那几层的名字是固定的, 拿名字认
        votes = Counter(FORBIDDEN_NAMES.index(_clean(name.text)) + 1 - index for index, name in enumerate(names)
                        if _clean(name.text) in FORBIDDEN_NAMES)
    levels, level_names = {}, {}
    if votes and view != VIEW_ABYSS:
        offset = max(votes, key=lambda key: votes[key])
        for index, name in enumerate(names):
            level = offset + index
            hit = seen.get(index)
            levels[level] = hit[1] if hit is not None and hit[0] == level else digit_point(name)
            level_names[level] = _clean(name.text)
    endless = next(((row.x, row.y) for row in rows if ENDLESS_RE.search(row.text) and row.x > LEFT_PANEL_X), None)
    return MapView(view=view, levels=levels, names=level_names, endless=endless, refresh=parse_refresh(join(rows)))


def hull_point(digit):
    return digit[0] + HULL_OFFSET[0], digit[1] + HULL_OFFSET[1]


def safe_to_click(point):
    x, y = point
    x1, y1, x2, y2 = MAP_SAFE
    if not (x1 <= x <= x2 and y1 <= y <= y2):
        return False
    lx1, ly1, lx2, ly2 = MAP_LEFT_PANEL
    return not (lx1 <= x <= lx2 and ly1 <= y <= ly2)


def level_zone(level):
    """这一层在地图哪一段。"""
    if level == WASTES_ENDLESS:
        return VIEW_ABYSS
    return VIEW_FORBIDDEN if level <= FORBIDDEN_LAST else VIEW_GAP


def map_move(view, level):
    """要点 level 那层: ('click', (x, y)) 点船身 / ('wheel', 格数, 正数往上) / ('up' 或 'down', '') 点右边箭头
    (跳到 禁忌海域顶上 ⇄ 再生海域 7、8 层 ⇄ 无尽湍渊) / ('lost', '') 这段里一层都没认出。"""
    if level == WASTES_ENDLESS:
        return ('click', endless_point(view)) if view.view == VIEW_ABYSS else ('down', '')
    if view.view == VIEW_ABYSS:
        return 'up', ''
    if level in view.levels:
        point = hull_point(view.levels[level])
        if safe_to_click(point):
            return 'click', point
        return 'wheel', -MAP_NUDGE if point[1] > MAP_CENTER_Y else MAP_NUDGE
    zone = level_zone(level)
    here = {level_zone(seen) for seen in view.levels} | ({view.view} if view.view else set())
    if here and zone not in here:  # 在另一段: 用箭头跳到这层那段的开头, 再往下滚
        return ('up', '') if zone == VIEW_FORBIDDEN else ('down', '')
    if view.levels:  # 同一段(副标题没跟着变也算: 打完 7 层回来副标题是禁忌海域, 画面上是 7、8 层)
        return 'wheel', -MAP_SEARCH_NOTCHES if max(view.levels) < level else MAP_SEARCH_NOTCHES
    return 'lost', ''


def endless_point(view):
    if view.endless is None:
        return ENDLESS_HULL
    return view.endless[0] + ENDLESS_HULL_OFFSET[0], view.endless[1] + ENDLESS_HULL_OFFSET[1]


def zone_go(rows, zone):
    """周期挑战页: 这段(禁忌海域 / 再生海域)那张卡的「前往」; 每个「前往」归给它上面最近的那个标题。没有 None。"""
    panel = [row for row in rows if row.x >= BOOK_PANEL_X]
    titles = [row for row in panel if any(regex.search(row.text) for regex in ZONE_TITLES.values())]
    for button in sorted((row for row in panel if GO_RE.match(row.text)), key=lambda row: row.y):
        above = [row for row in titles if row.y < button.y + 30]
        if above and ZONE_TITLES[zone].search(max(above, key=lambda row: row.y).text):
            return button
    return None


# ---------------- 海域详情 ----------------

@dataclass
class Half:
    name: str = ''  # 「急潮」
    score: int = None  # 这半场记录的分(没打过可能没有)
    resisted: tuple = ()  # 这半场的怪抗的属性
    y: float = 0.0  # 半场标题的位置(2560 下)
    team_y: float = None  # 「队伍一」/「队伍二」字的位置(没读到 None)
    monster_y: float = None  # 「怪物特性」那行字的位置(右头是放大镜; 没读到 None)


@dataclass
class Detail:
    halves: dict = field(default_factory=dict)  # {WASTES_UPPER/LOWER: Half}
    total: int = None  # 左边「积分：4440」
    targets: tuple = ()  # 挑战目标的分(从低到高, 最高的是 S)
    started: bool = False  # 右下是「再次挑战」(打过)
    endless: bool = False
    feature: str = ''  # 左边「海域特性」那段原文(没读到 '')

    @property
    def name(self):
        return next((half.name for half in self.halves.values() if half.name), '')

    @property
    def top_target(self):
        return max(self.targets, default=None)

    @property
    def maxed(self):
        """总分到了最高那档(S)。"""
        return self.total is not None and self.top_target is not None and self.total >= self.top_target


def parse_resistances(text):
    return tuple(ELEMENT_BY_ZH[word] for word in dict.fromkeys(RESIST_RE.findall(_clean(text))))


def parse_feature(left):
    """左边一栏的字 -> 「海域特性」那段(到「通关目标」/「挑战目标」为止, 一行行接起来); 没读到 ''。"""
    head = next((row.y for row in left if FEATURE_RE.search(_clean(row.text))), None)
    if head is None:
        return ''
    end = min((row.y for row in left if row.y > head and FEATURE_END_RE.search(_clean(row.text))), default=10000)
    return join_lines(row.text for row in sorted(left, key=lambda row: (round(row.y / 20), row.x))
                      if head + 20 < row.y < end)


def parse_detail(rows):
    """海域详情页的字 -> Detail。列表打开着时左边一栏是角色列表, 总分和挑战目标读不到(None / ())。"""
    detail = Detail()
    for row in rows:
        match = HALF_RE.match(_clean(row.text))
        if match is None or row.x < LEFT_PANEL_X:
            continue
        half = WASTES_UPPER if match[2] == '上半' else WASTES_LOWER
        score = next((int(SCORE_RE.match(other.text)[1]) for other in rows
                      if other.x >= HALF_SCORE_X and abs(other.y - row.y) <= 25 and SCORE_RE.match(other.text)), None)
        band = [other for other in rows if other.x >= LEFT_PANEL_X
                and RESIST_BAND[0] <= other.y - row.y <= RESIST_BAND[1]]
        monster_y = next((other.y for other in band if MONSTER_ROW_RE.match(_clean(other.text))), None)
        detail.halves[half] = Half(name=match[1], score=score, resisted=parse_resistances(join(band)), y=row.y,
                                   monster_y=monster_y)
    for row in rows:
        match = TEAM_LABEL_RE.match(_clean(row.text))
        if match is None or row.x < LEFT_PANEL_X:
            continue
        info = detail.halves.get(WASTES_LOWER if match[1] in '二=' else WASTES_UPPER)
        if info is not None and TEAM_BELOW_TITLE[0] <= row.y - info.y <= TEAM_BELOW_TITLE[1]:
            info.team_y = row.y
    left = [row for row in rows if row.x < LEFT_PANEL_X]
    totals = [TOTAL_RE.search(_clean(row.text)) for row in left]
    totals = [int(match[1]) for match in totals if match is not None]
    detail.total = totals[0] if totals else None
    detail.feature = parse_feature(left)
    goal = next((row.y for row in left if '挑战目标' in _clean(row.text) or '挑戰目標' in _clean(row.text)), None)
    if goal is not None:
        target_rows = [row for row in left if row.y > goal and TARGET_ROW_RE.search(row.text)]
        scores = []
        for target in target_rows:
            numbers = [int(TARGET_SCORE_RE.match(other.text)[1]) for other in left
                       if abs(other.y - target.y) <= 20 and other.x > target.x and TARGET_SCORE_RE.match(other.text)]
            if numbers:
                scores.append(numbers[0])
        detail.targets = tuple(sorted(scores))
    bottom = join(texts_in(rows, 1800, 1250, 2560, 1400))
    detail.started = bool(RETRY_RE.search(bottom))
    detail.endless = ENDLESS_RE.search(detail.name or '') is not None
    return detail


def row_shift(detail):
    """两队那一行比量坐标的版式往下挪了多少(2560 下): {WASTES_UPPER / WASTES_LOWER: 像素}。
    看「队伍一」「队伍二」字; 没读到按半场标题的位置估(有抗性标签的「怪物特性」那行高 RESIST_ROW_EXTRA)。"""
    shift = {}
    for half in WASTES_HALVES:
        info = detail.halves.get(half)
        value = 0
        if info is not None and info.team_y is not None:
            value = info.team_y - TEAM_LABEL_Y[half]
        elif info is not None and info.y:
            value = info.y - HALF_TITLE_Y[half] + (RESIST_ROW_EXTRA if info.resisted else 0)
        shift[half] = int(round(value)) if abs(value) <= ROW_SHIFT_MAX else 0
    return shift


@dataclass(frozen=True)
class TeamSpots:
    row: tuple  # 点这一行打开 / 换到这队的角色列表
    token: tuple  # 信物格
    circles: tuple  # 一二三号位圆头像的中心


def team_spots(half, dy=0):
    """这队在海域详情上要点、要认的地方(2560 下), 整行往下挪 dy(row_shift 算的)。"""
    def move(point):
        return point[0], point[1] + dy
    return TeamSpots(move(TEAM_ROWS[half]), move(TOKEN_SLOTS[half]),
                     tuple(move(point) for point in TEAM_CIRCLES[half]))


# ---------------- 怪物详情(放大镜) ----------------

Monster = namedtuple('Monster', 'name element')  # element: Elements; 物理 / 没认出 None(不抗什么)


def monster_halves(detail):
    """「怪物特性」写「无」的半场(无尽湍渊): 怪各是各的属性, 要点放大镜看。「怪物特性」写了抗性的不用看。"""
    return [half for half in WASTES_HALVES if half in detail.halves and not detail.halves[half].resisted]


def magnifier_point(info):
    """这半场「怪物特性」那行右头的放大镜(2560 下)。"""
    y = info.monster_y if info.monster_y is not None else info.y + MAGNIFIER_BELOW_TITLE
    return MAGNIFIER_X, y


def _region(frame, x1, y1, x2, y2):
    """2560 下的一块 -> 画面里那块(按画面宽度缩放)。"""
    k = frame.shape[1] / REF_WIDTH
    return frame[max(0, int(y1 * k)):max(0, int(y2 * k)), max(0, int(x1 * k)):max(0, int(x2 * k))]


def monster_tab(frame):
    """怪物详情现在是哪个页签(WASTES_UPPER / WASTES_LOWER): 选中的那个底色亮; 看不出 None。"""
    bright = []
    for half, (x, y) in MONSTER_TAB_PROBE.items():
        block = _region(frame, x - 20, y - 6, x + 20, y + 6)
        if block.size == 0:
            return None
        value = float(np.median(cv2.cvtColor(block[..., :3], cv2.COLOR_BGR2HSV)[..., 2]))
        if value > MONSTER_TAB_BRIGHT:
            bright.append(half)
    return bright[0] if len(bright) == 1 else None


def monster_element(frame, x, y):
    """「Lv.100」(中心 x, y, 2560 下)左边的属性图标是什么属性: 框线(高饱和的那圈)的色相对属性色; 灰框(物理)、
    没找到 None。"""
    block = _region(frame, x - MONSTER_ICON_SPAN[0], y - MONSTER_ICON_HALF, x - MONSTER_ICON_SPAN[1],
                    y + MONSTER_ICON_HALF)
    if block.size == 0:
        return None
    hsv = cv2.cvtColor(block[..., :3], cv2.COLOR_BGR2HSV)
    colored = (hsv[..., 1] > 60) & (hsv[..., 2] > 60)
    if colored.mean() < MONSTER_ICON_MIN_PIXELS:
        return None
    hue = float(np.median(hsv[..., 0][colored]))

    def distance(center):
        gap = abs(hue - center) % 180
        return min(gap, 180 - gap)

    element, center = min(ELEMENT_HUES.items(), key=lambda item: distance(item[1]))
    return element if distance(center) <= ELEMENT_HUE_TOLERANCE else None


def read_monsters(rows, frame):
    """怪物详情的字 + 那帧画面 -> (Monster, …), 一排排从左到右。每只怪认「Lv.100」, 名字在它上面, 属性看它左边的图标。"""
    found = []
    for row in rows:
        if row.y < MONSTER_LIST_TOP or not MONSTER_LEVEL_RE.match(_clean(row.text)):
            continue
        name = next((other.text.strip() for other in rows if other is not row
                     and MONSTER_NAME_ABOVE[0] <= row.y - other.y <= MONSTER_NAME_ABOVE[1]
                     and MONSTER_NAME_LEFT[0] <= other.x - row.x <= MONSTER_NAME_LEFT[1]), '')
        found.append((row.y, row.x, Monster(name, monster_element(frame, row.x, row.y))))
    lines = []  # 一排排(y 差不到 MONSTER_LINE_GAP 的算一排)
    for y, x, monster in sorted(found, key=lambda item: item[0]):
        if not lines or y - lines[-1][0] > MONSTER_LINE_GAP:
            lines.append((y, []))
        lines[-1][1].append((x, monster))
    return tuple(monster for _y, line in lines for _x, monster in sorted(line, key=lambda item: item[0]))


def monster_shares(monsters):
    """[(属性, 几只), …](多的在前; 物理 / 没认出的不算, 但算在总数里)。"""
    counts = Counter(monster.element for monster in monsters if monster.element is not None)
    return counts.most_common()


def monsters_text(monsters):
    """「冷凝 3/4、湮灭 1/4」; 没读到 '没读到'。"""
    if not monsters:
        return '没读到'
    shares = monster_shares(monsters)
    if not shares:
        return f'{len(monsters)} 只都不抗'
    return '、'.join(f'{ELEMENT_ZH.get(element, str(element))} {count}/{len(monsters)}' for element, count in shares)


def monster_slots(level, monsters):
    """{半场: (Monster, …)} -> {slot_id: (Monster, …)}(没读到的半场不放)。"""
    return {slot_id((MODE_WASTES, level, half)): tuple(found) for half, found in monsters.items() if found}


# ---------------- 结算页 ----------------

@dataclass
class Result:
    total: object = None  # 这层总分(没读到 None)
    halves: dict = field(default_factory=dict)  # {WASTES_UPPER / WASTES_LOWER: 半场分}
    record: bool = False  # 「新纪录」
    back: tuple = RESULT_BACK  # 「返回海墟」的中心


def parse_result(rows):
    """结算页的字 -> Result; 不是结算页(没有「挑战结束」那几个字) None。"""
    if not any(RESULT_TITLE_RE.search(_clean(row.text)) for row in rows):
        return None
    result = Result()
    for row in rows:
        match = RESULT_HALF_RE.match(_clean(row.text))
        if match is None:
            continue
        half = WASTES_UPPER if match[1] == '上' else WASTES_LOWER
        result.halves[half] = next((int(SCORE_RE.match(other.text)[1]) for other in rows if other.x >= RESULT_SCORE_X
                                    and abs(other.y - row.y) <= 25 and SCORE_RE.match(other.text)), None)
    x, spread, y1, y2 = RESULT_TOTAL
    totals = [int(SCORE_RE.match(row.text)[1]) for row in rows
              if SCORE_RE.match(row.text) and abs(row.x - x) <= spread and y1 <= row.y <= y2]
    result.total = totals[0] if totals else None
    result.record = any(RESULT_RECORD_RE.search(_clean(row.text)) for row in rows)
    back = next((row for row in rows if RESULT_BACK_RE.match(_clean(row.text))), None)
    if back is not None:
        result.back = (back.x, back.y)
    return result


def result_text(result):
    """「2900 分(上半 1410 / 下半 1490), 新纪录」; 没读到 ''。"""
    if result is None or result.total is None:
        return ''
    halves = ' / '.join(f'{"上半" if half == WASTES_UPPER else "下半"} {score}'
                        for half, score in result.halves.items() if score is not None)
    return f'{result.total} 分' + (f'({halves})' if halves else '') + (', 新纪录' if result.record else '')


def merge_result(current, previous):
    """结算页这次读的, 没读到的项用上次的补(半场分、总分、新纪录)。"""
    if previous is None or current is None:
        return current if current is not None else previous
    halves = {**previous.halves, **{half: score for half, score in current.halves.items() if score is not None}}
    return Result(total=current.total if current.total is not None else previous.total, halves=halves,
                  record=current.record or previous.record, back=current.back)


def result_settled(previous, current):
    """结算页的分有往上滚的动画: 隔一会儿读的两次(补过的)总分、半场分都一样才算停了。"""
    return (previous is not None and current is not None and current.total is not None
            and (current.total, current.halves) == (previous.total, previous.halves))


# ---------------- 信物一览 ----------------

UNLIMITED = 99  # 次数是 ∞


@dataclass
class Cell:
    tier: str
    column: int
    name: str = ''  # 图标下面的名字(长的被截成「那倒映彼...」)
    count: object = None  # 还能用几次: 0~2, ∞ = UNLIMITED; 没读到 None(整屏读字常漏掉细的「1」, 任务放大了单读)
    point: tuple = (0, 0)  # 图标中心(2560 下)

    @property
    def count_box(self):
        """次数那一小块(2560 下): 图标中心往右 61、往下 43。"""
        x, y = self.point[0] + PICKER_COUNT[0], self.point[1] + PICKER_COUNT[1] - PICKER_COIN_DY
        return x - 30, y - 24, x + 30, y + 24


@dataclass
class Picker:
    cells: list = field(default_factory=list)
    title: str = ''  # 右边说明栏的标题(选中的那个的全名)
    unlimited: bool = False  # 选中的那个不限次数(无尽湍渊里全都是)
    button: str = ''  # 右下按钮的字: 「携带」; 用不了的是「数量不足」「未解锁」

    @property
    def usable(self):
        """选中的这个能带(按钮不是「数量不足」「未解锁」)。"""
        return not UNUSABLE_RE.search(self.button)

    def cell(self, tier, column):
        return next((cell for cell in self.cells if cell.tier == tier and cell.column == column), None)


def parse_count(text):
    """次数那块的字 -> 0~2 / UNLIMITED(∞, 常被认成 8); 认不出 None。"""
    match = COUNT_RE.match(str(text or ''))
    if match is None:
        return None
    value = match[1]
    return int(value) if value in ('0', '1', '2') else UNLIMITED


def picker_rows(rows):
    """四排(金紫蓝绿)「X信物」那行字的 y; 没露出来的按排距推。"""
    found = {}
    for tier, label in TIER_ROWS.items():
        hit = next((row for row in rows if row.x < 500 and label in _clean(row.text)), None)
        if hit is not None:
            found[tier] = hit.y
    if not found:
        return {}
    anchor_tier, anchor_y = next(iter(found.items()))
    anchor_index = TIER_ORDER.index(anchor_tier)
    return {tier: found.get(tier, anchor_y + (index - anchor_index) * PICKER_ROW_PITCH)
            for index, tier in enumerate(TIER_ORDER)}


def _column(x, first):
    column = round((x - first) / 238)
    return column if 0 <= column < len(PICKER_COLUMNS) and abs(x - first - 238 * column) <= 70 else None


def parse_picker(rows):
    """信物一览的字 -> Picker: 每格的名字、次数、图标中心; 右边选中的那个的全名。"""
    picker = Picker()
    right = [row for row in rows if row.x >= PICKER_TITLE_X]
    title = min((row for row in right if 170 <= row.y <= 260), key=lambda row: row.y, default=None)
    picker.title = title.text if title is not None else ''
    picker.unlimited = bool(UNLIMITED_RE.search(join(right)))
    picker.button = join(texts_in(right, y1=PICKER_BUTTON_Y[0], y2=PICKER_BUTTON_Y[1]))
    left_rows = [row for row in rows if row.x < PICKER_TITLE_X - 150]
    for tier, row_y in picker_rows(left_rows).items():
        names, counts = {}, {}
        for row in sorted(left_rows, key=lambda item: item.x):
            if abs(row.y - (row_y + PICKER_NAME_DY)) <= PICKER_ROW_TOLERANCE:
                column = _column(row.x, PICKER_COLUMNS[0])
                if column is not None:
                    names[column] = names.get(column, '') + row.text  # 名字常被认成两段(「镌刻者」「-.」)
            if abs(row.y - (row_y + PICKER_COUNT[1])) <= PICKER_ROW_TOLERANCE:
                count = parse_count(row.text)
                column = _column(row.x, PICKER_COLUMNS[0] + PICKER_COUNT[0])
                if count is not None and column is not None:
                    counts[column] = count
        coin_y = row_y + PICKER_COIN_DY
        if not PICKER_VISIBLE_Y[0] <= coin_y <= PICKER_VISIBLE_Y[1]:
            continue
        for column in sorted(set(names) | set(counts)):
            picker.cells.append(Cell(tier=tier, column=column, name=names.get(column, ''),
                                     count=counts.get(column), point=(PICKER_COLUMNS[column], coin_y)))
    return picker


def cell_token(cell, tokens):
    """这一格是哪个信物: 金色、绿色按位置(金色表里就叫「黄金信物1~3」), 别的按名字(被截短的认前半截)。认不出 None。"""
    if cell.tier in (GOLD, GREEN):
        row = [token for token in tokens if token.tier == cell.tier] if cell.tier == GOLD else GREEN_TOKENS
        return row[cell.column] if cell.column < len(row) else None
    return find_token(cell.name, [token for token in tokens if token.tier == cell.tier])


def picker_desc(rows):
    """右边说明栏选中的那个的效果说明: 标题、「信物」两个字下面, 到「该信物在冥歌海墟中…」那行上面(再往下是故事)。"""
    right = sorted((row for row in rows if row.x >= PICKER_TITLE_X), key=lambda row: (row.y, row.x))
    stop = next((row.y for row in right if PICKER_USES_RE.search(_clean(row.text))), PICKER_DESC_Y[1])
    return join_lines(row.text for row in right if PICKER_DESC_Y[0] <= row.y < stop)


def gold_stale(picker, tokens):
    """信物一览上的金色和记着的这期金色对不上(换期了, 或者还没读过名字): 要挨个点开重读。"""
    golds = [token for token in tokens if token.tier == GOLD]
    for cell in picker.cells:
        if cell.tier != GOLD or not normalize(cell.name):
            continue
        token = golds[cell.column] if cell.column < len(golds) else None
        if token is None or not token.title:
            return True
        if not normalize(token.title).startswith(normalize(cell.name)[:4]):
            return True
    return False


def find_cell(picker, token, tokens):
    """信物一览里 token 那一格; 这屏没露出来 None。"""
    for cell in picker.cells:
        if cell.tier == token.tier and cell_token(cell, tokens) == token:
            return cell
    return None


# ---------------- 这一层用谁 ----------------

@dataclass
class LevelJob:
    level: object  # 9 / 10 / 11 / WASTES_ENDLESS
    picks: dict  # {WASTES_UPPER/LOWER: TeamPick}

    @property
    def label(self):
        return wastes_level_label(self.level)

    @property
    def endless(self):
        return self.level == WASTES_ENDLESS

    @property
    def zone(self):
        return level_zone(self.level)


def level_jobs(plan):
    """配队表 -> 要打的层(打的顺序: 1 → 11 → 无尽湍渊; 页面上勾了哪几层配队表就排哪几层); 两半都排上队的才打。"""
    jobs, notes = [], []
    picks = {pick.key: pick for pick in plan.picks}
    levels = []
    for row in plan.rows:
        level = row.key[1]
        if level not in levels:
            levels.append(level)
    for level in levels:
        halves = {half: picks.get((MODE_WASTES, level, half)) for half in WASTES_HALVES}
        if any(pick is None for pick in halves.values()):
            notes.append(f'{wastes_level_label(level)}: 上下半没都排上队, 不打')
            continue
        jobs.append(LevelJob(level=level, picks=halves))
    return jobs, notes


# ---------------- 读到的怪物抗性(给配队表用) ----------------

def resist_slots(level, detail):
    """这一层读到的抗性 -> {slot_id: (属性, …)}。"""
    return {slot_id((MODE_WASTES, level, half)): detail.halves[half].resisted
            for half in WASTES_HALVES if half in detail.halves}


def feature_slots(level, detail):
    """这一层读到的海域特性(上下半一样) -> {slot_id: 原文}; 没读到 {}。"""
    if not detail.feature:
        return {}
    return {slot_id((MODE_WASTES, level, half)): detail.feature for half in WASTES_HALVES}


def save_resist(resist, refresh=None, path=None, now=None, features=None, monsters=None):
    """存打本时读到的每格抗性(和海域特性 features {slot_id: 原文}、放大镜里的怪 monsters {slot_id: (Monster, …)});
    refresh = 离刷新还有多久(读到了就记过期时间, 换期以后不用)。和存的合并。"""
    now = now or datetime.datetime.now()
    path = path or RESIST_FILE
    stored = _fresh_levels(path, now)  # 上一期存的不合并进来(不然没重读的层会顶着新的过期时间)
    levels = stored.get('slots') if isinstance(stored.get('slots'), dict) else {}
    levels.update({slot: [element.name for element in elements] for slot, elements in resist.items()})
    texts = stored.get('features') if isinstance(stored.get('features'), dict) else {}
    texts.update({slot: text for slot, text in (features or {}).items() if text})
    found = stored.get('monsters') if isinstance(stored.get('monsters'), dict) else {}
    found.update({slot: [[monster.name, monster.element.name if monster.element is not None else None]
                         for monster in group] for slot, group in (monsters or {}).items() if group})
    data = {'slots': levels, 'expires': stored.get('expires')}
    if texts:
        data['features'] = texts
    if found:
        data['monsters'] = found
    if refresh is not None:
        data['expires'] = (now + refresh).isoformat(timespec='minutes')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=1)


def _read_resist_file(path):
    try:
        with open(path, encoding='utf-8') as file:
            raw = json.load(file)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read {path} failed: {e}')
        return {}
    return raw if isinstance(raw, dict) else {}


def _fresh_levels(path, now):
    """存的每格抗性、海域特性那个文件(过了刷新时间 / 没读过 {})。"""
    raw = _read_resist_file(path or RESIST_FILE)
    expires = raw.get('expires')
    if isinstance(expires, str):
        try:
            if (now or datetime.datetime.now()) >= datetime.datetime.fromisoformat(expires):
                return {}
        except ValueError:
            return {}
    return raw


def load_features(path=None, now=None):
    """{slot_id: 海域特性原文}: 打本时读到的; 换期了或没读过 {}。"""
    texts = _fresh_levels(path, now).get('features')
    if not isinstance(texts, dict):
        return {}
    return {slot: text for slot, text in texts.items() if isinstance(slot, str) and isinstance(text, str) and text}


def load_resist(path=None, now=None):
    """{slot_id: (属性, …)}: 打本时读到的; 过了刷新时间(换期了)或没读过返回 {}。"""
    from src.char.BaseChar import Elements
    raw = _fresh_levels(path, now)
    slots = raw.get('slots') if isinstance(raw.get('slots'), dict) else {}
    result = {}
    for slot, names in slots.items():
        if isinstance(slot, str) and isinstance(names, list):
            elements = tuple(Elements.__members__[name] for name in names
                             if isinstance(name, str) and name in Elements.__members__)
            result[slot] = elements
    return result


def load_monsters(path=None, now=None):
    """{slot_id: (Monster, …)}: 打本时在放大镜里读到的(「怪物特性」写「无」的格); 换期了或没读过 {}。"""
    from src.char.BaseChar import Elements
    raw = _fresh_levels(path, now).get('monsters')
    if not isinstance(raw, dict):
        return {}
    result = {}
    for slot, group in raw.items():
        if not isinstance(slot, str) or not isinstance(group, list):
            continue
        monsters = tuple(Monster(str(item[0]), Elements.__members__.get(item[1]) if isinstance(item[1], str) else None)
                         for item in group if isinstance(item, list) and len(item) == 2)
        if monsters:
            result[slot] = monsters
    return result


def resist_text(resisted):
    return '、'.join(ELEMENT_ZH.get(element, str(element)) for element in resisted) + '抗性' if resisted else '无'

