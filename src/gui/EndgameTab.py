"""「自动打本」页: 深塔 / 矩阵 / 海墟三个页签; 用人三个本共用, 推荐配队(含下载要用的轮椅轴)、自动打跟着页签换成那个本的。

用谁、命座三个本共用(用户 12-09 定的: 用人这块只是角色和链度, 不必每个本重新选; 每个本具体上哪队在配队表里挑);
选项(允许进阶轴、按定位凑)各本各存, 每个本的规矩不一样。开打的设置在各自任务的配置里(TowerTask.json / MatrixTask.json / WastesTask.json)。
打法(推荐配队最前面的下拉, 各本各存 mode_options[玩法]['style'], 用户 12-14 定的分支): 按配队表 = 原来的, 照配队表打
(矩阵也读怪、每局记分给出分模型学, 挑队不用它);
全自动分析 = 不看手选的(手选的留着, 换回来还在), 配队表显示程序要怎么排, 点格子不开面板; 打的时候读怪现挑, 见 settings.for_style。
页面上只放操作要用的字: 规则出处、核对日期、怎么实现的这些记在代码里, 不写到页面上(用户嫌说明太多)。
配队逻辑都在 src/endgame/ 里, 这里只管显示和存:
- 角色库存 configs/endgame_roster.json: 点头像切换用不用, 下拉填命座, 改了马上存。漂泊者四种形态分四格
- 玩法和选项(含深塔残响、回音之塔复写到第几层、复写的层上期是谁打的)存 configs/EndgameTab.json
- 配队表(用户 12-09 定的): 「建议」那列是程序自己排的(不算手选的); 「队伍」那格点开是选人面板(TeamPicker),
  点头像挑三个人, 或者点下面现成的队整队换上; 「用哪份轴」点开是这队的几份轴(AxisPicker), 加「自动」(这队分最高的)、
  「原代码」(这队不用轴, 内置代码打)。挑的人存 EndgameTab.json 的 manual_teams({位置: 三个人}),
  指定的轴存 manual_picks({位置: 轴 或 native}); 没挑的位置照旧自动排, 避开挑走的人和疲劳。
  矩阵稳态、奇点的队数都能改(高链队一队就能打通稳态): 「稳态加一队」「奇点加一队」在最后一队后面加一队,
  选人面板里「删掉这队」删一队(后面的队往前挪); 定了的队数存 EndgameTab.json 的 matrix_teams({子模式: 队数})
- 矩阵「打稳态协议」(存 matrix_stable)默认不勾: 稳态是低难度的、会复写(用户 12-09 说的), 不勾就不排稳态的队,
  藏掉「稳态加一队」和自动矩阵的「打哪个」; 稳态那几格挑的人、队数留着(「全部改回自动」也不清), 再勾上还在
- 海墟: 「打哪几层」勾了的层(默认 9、10、11 层和无尽湍渊, 存 wastes_levels)每层上半、下半各一行;
  「信物」那格挑这队带哪个(游戏里的全名, 金色每期不一样, 按位置叫「黄金信物1~3」), 存 wastes_tokens({位置: 名字}),
  「自动」= 配队时难的层先挑。本期金色信物、每格怪的抗性是自动海墟打本时读到存在 cache/endgame 的, 这页照着排
- 轴目录第一次打开这页时在后台读; 工坊索引用 cache/endgame 里上次拉的, 点「刷新工坊索引」才联网;
  角色代码页打开工坊时也会更新这份缓存, 回到这页时缓存比目录新就重读一次
- 「用哪份轴」的悬停: 带配置(新版导出窗口填的)的轴显示跟工坊列表一样的卡片, 下面是自动打本自己的几行; 旧包照旧纯文字
- 头像按屏幕缩放倍率画: 125%/150% 缩放下按 1 倍画会被放大, 发糊
"""
import html
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit,
    QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate, QStyleOptionComboBox, QStyleOptionViewItem,
    QStylePainter, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from ok import Logger, og
from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.feedback import show_toast
from ok.ui.qt.kit.icons import icon
from ok.ui.qt.kit.inputs import ComboBox, NumberBox
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.kit.popover import Popover
from ok.ui.qt.kit.tabs import TabStrip
from ok.ui.qt.kit.theme import rgba, theme
from ok.ui.qt.widget.CustomTab import CustomTab
from ok.util.config import Config
from src.char.BaseChar import Elements
from src.endgame.axis_catalog import (
    KIND_ADVANCED, KIND_FILL, KIND_GENERIC, KIND_LABELS, KIND_NATIVE, KIND_NORMAL, KIND_WHEELCHAIR, MODE_MATRIX,
    MODE_TOWER, MODE_WASTES, build_catalog, load_cached_workshop_codes, refresh_workshop_codes, workshop_cache_stamp,
)
from src.endgame.characters import (
    ELEMENT_ZH, ROVER, ROVER_FORM_ZH, ROVER_FORMS, all_characters, matrix_stamina, member_zh, short_names, team_zh,
    zh_name,
)
from src.endgame.planner import (
    COPY_LABELS, COPY_NONE, COPY_TO_3, COPY_TOWERS, MATRIX_LABELS, MATRIX_MAX_TEAMS, MATRIX_SINGULARITY,
    MATRIX_STABLE, NATIVE_PICK, TOWER_LABELS, WASTES_ALL_LEVELS, WASTES_ENDLESS, WASTES_UPPER, CopiedRow,
    PlanOptions, TeamPick, axis_fits_team,
    axis_id, current_axis_value, matrix_team_counts, parse_team_value, plan_mode, release_rank, same_team, slot_id,
    suggested_picks,
    team_value,
)
from src.endgame.roster import load_book, save_book
from src.endgame.settings import (
    COPY_CHOICES, COPY_FLOORS, OPTIONS_DEFAULT, STYLE_AUTO, STYLE_PLAN, STYLES, copy_teams_for_plan, for_style, is_auto,
    manual_picks, manual_teams, matrix_stable, mode_option, mode_style, stored_copy_teams, style_from_label,
    style_label, tower_slots, wastes_level_picks, wastes_token_picks, with_mode_option, with_mode_style,
)
from src.endgame.team_code import (
    CODE_DOWNLOAD, CODE_LIVE, CODE_VARIANT, code_status, code_status_label, ensure_local_copy,
)
from src.endgame.matrix_buffs import BUFF_COUNT, load_titles, stored_choices, team_key, with_choice
from src.endgame.matrix_run import FULL_LEVEL, LOW_CHOICES, LOW_TEMPLATE
from src.endgame.tower_run import load_effects
from src.endgame.wastes_run import load_features, load_monsters, load_resist
from src.endgame.wastes_tokens import (
    AUTO as TOKEN_AUTO, GOLD as TOKEN_GOLD, catalog as token_catalog, find_token, load_gold, pick_label, token_tip,
)
from src.task.MatrixTask import SUB_CHOICES as MATRIX_SUB_CHOICES, MatrixTask
from src.task.TowerTask import TowerTask
from src.task.WastesTask import WastesTask

logger = Logger.get_logger(__name__)

MODES = (MODE_TOWER, MODE_MATRIX, MODE_WASTES)
MODE_TABS = {MODE_TOWER: '深塔', MODE_MATRIX: '矩阵', MODE_WASTES: '海墟'}
PLAN_COLUMNS = ('位置', '建议', '队伍(一二三号位)', '用哪份轴', '增幅', '提示')
SLOT_COLUMN = 0  # 这行有问题(疲劳不够、重人)时右边带橙色图标, 悬停看是什么问题
SUGGEST_COLUMN = 1  # 这格实际要上的队(和「队伍」那格一致), 只画头像
TEAM_COLUMN = 2  # 点开挑人
AXIS_COLUMN = 3  # 点开挑这队的轴; 右边小字是类别、要不要下载、这队一共几份
BUFF_COLUMN = 4  # 矩阵: 每队选哪张增幅回路; 海墟: 每队带哪个信物; 深塔藏起来
# 打法(每个本各选各的, 见 settings.mode_style): 下拉的悬停说明、自动打那张卡上的一行说明跟着换
STYLE_TIP = ('按配队表: 照下面的配队打, 手选的队、轴、信物照用\n'
             '全自动分析(测试): 不看手选, 打的时候读怪的属性、抗性和这期的 BUFF 现挑队; '
             '矩阵还会打差了重打或换队; 深塔先看每层的怪和各人剩的疲劳, 主C不逆抗性、命座高的先上\n'
             '矩阵两种打法都读怪、每局的分记下来给出分模型学')
RUN_CAPTIONS = {
    MODE_TOWER: {
        STYLE_PLAN: '按上面深塔的配队一层层自动打, 大世界或深塔里都能开始。漂泊者的形态编队时切不了, 先切成轴要的',
        STYLE_AUTO: '先看每层的怪和各人剩的疲劳, 挑主C不逆抗性、命座高的队一层层自动打, 大世界或深塔里都能开始',
    },
    MODE_MATRIX: {
        STYLE_PLAN: '按上面矩阵的配队打分和剩余疲劳一队队挑人打, 打完点下一队伍接着打; 从大世界或下一队的编队页开始',
        STYLE_AUTO: '每队开打前读怪和剩余血量, 用出分模型现挑队、打差了重打或换队; 从大世界或下一队的编队页开始',
    },
    MODE_WASTES: {
        STYLE_PLAN: '按上面海墟的配队一层层编队、换信物、开打, 大世界或冥歌海墟里都能开始。漂泊者的形态编队时切不了, '
                    '先切成轴要的',
        STYLE_AUTO: '队和信物都由程序挑, 一层层编队、开打, 大世界或冥歌海墟里都能开始。漂泊者的形态编队时切不了, '
                    '先切成轴要的',
    },
}
BUFF_HEADERS = {MODE_MATRIX: '增幅', MODE_WASTES: '信物'}
WASTES_LEVEL_TIPS = {**{level: '禁忌海域' for level in range(1, 7)}, 7: '再生海域(复写到第 8 层)',
                     8: '再生海域(复写到第 8 层)', WASTES_ENDLESS: '按分算, 信物不限次数'}  # 9~11: 再生海域
HINT_COLUMN = 5
HEAD_FOLDER = Path('assets') / 'char_heads'
HEAD_SIZE = 56
TILE_WIDTH = 92
TEAM_HEAD_SIZE = 32
TEAM_HEAD_GAP = 2
MEMBER_ICON_SIZE = 20
CHAIN_ITEMS = ['?'] + [f'{chain}链' for chain in range(7)]
AXIS_TITLE_CHARS = 26
TEAM_CELL_HEAD = 26  # 「队伍」那格的头像
PICK_COMBO_CHARS = 30  # 「用哪份轴」那格的宽度(字数); 全名看选轴面板和悬停提示
# 漂泊者形态角标: 元素色圆点 + 一个字
ELEMENT_COLORS = {
    Elements.SPECTRO: '#D9A520', Elements.WIND: '#2FA67A', Elements.HAVOC: '#B4306A', Elements.ELECTRIC: '#8457E0',
}
ROVER_BADGES = {Elements.SPECTRO: '光', Elements.WIND: '风', Elements.HAVOC: '暗', Elements.ELECTRIC: '雷'}
MUTED = QColor(140, 140, 140)
WARN = QColor('#D9822B')  # 手选的队有问题(疲劳不够、重人): 位置那格的图标和提示列标橙


class FlowLayout(QLayout):
    """从左到右排, 排满一行换行(角色头像格子用); 隐藏的格子不占位。"""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height, space = area.x(), area.y(), 0, self.spacing()
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line_height > 0:
                x, y, line_height = area.x(), y + line_height + space, 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + space
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


# ---------------- 头像 ----------------

_pixmap_cache = {}
_icon_cache = {}


def screen_ratio(widget=None):
    """头像按这个倍率画: 所有屏幕里最大的缩放倍率(拖到别的屏也清楚), 至少 1。"""
    ratio = 1.0
    app = QGuiApplication.instance()
    if app is not None:
        ratio = max(ratio, float(app.devicePixelRatio()))
    if widget is not None:
        ratio = max(ratio, float(widget.devicePixelRatioF()))
    return ratio


def head_pixmap(class_name, size=HEAD_SIZE, ratio=1.0, rover_form=None):
    """size 是逻辑像素: 按 ratio 倍的物理像素从 128x128 原图缩下来再标上倍率, 高缩放屏上不会被放大发糊。"""
    key = (class_name, size, round(ratio, 3), rover_form)
    cached = _pixmap_cache.get(key)
    if cached is not None:
        return cached
    physical = max(1, round(size * ratio))
    source = QPixmap(str(HEAD_FOLDER / f'{class_name}.png'))
    if source.isNull():
        pixmap = QPixmap(physical, physical)
        pixmap.fill(Qt.GlobalColor.gray)
    else:
        pixmap = source.scaled(physical, physical, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(ratio)
    if rover_form in ROVER_BADGES:
        _draw_rover_badge(pixmap, size, rover_form)
    _pixmap_cache[key] = pixmap
    return pixmap


def _draw_rover_badge(pixmap, size, form):
    """漂泊者形态: 右下角一个元素色圆点写「光/风/暗/雷」(坐标是逻辑像素, 画在带倍率的图上)。"""
    diameter = max(12.0, size * 0.42)
    rect = QRectF(size - diameter, size - diameter, diameter, diameter).adjusted(0.5, 0.5, -0.5, -0.5)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setPen(QPen(QColor('white'), max(1.0, size / 40)))
    painter.setBrush(QColor(ELEMENT_COLORS[form]))
    painter.drawEllipse(rect)
    font = painter.font()
    font.setPixelSize(max(8, round(diameter * 0.6)))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, ROVER_BADGES[form])
    painter.end()


def dimmed(pixmap, opacity=0.3):
    result = QPixmap(pixmap.size())
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setOpacity(opacity)
    painter.drawPixmap(QPointF(0, 0), pixmap)
    painter.end()
    return result


def team_strip(members, rover_form=None, ratio=1.0, size=TEAM_HEAD_SIZE):
    """三个头像按号位排成一条(带倍率的图)。"""
    width = size * 3 + TEAM_HEAD_GAP * 2
    strip = QPixmap(max(1, round(width * ratio)), max(1, round(size * ratio)))
    strip.setDevicePixelRatio(ratio)
    strip.fill(Qt.GlobalColor.transparent)
    painter = QPainter(strip)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for index, name in enumerate(members):
        head = head_pixmap(name, size, ratio, rover_form if name == ROVER else None)
        painter.drawPixmap(QPointF(index * (size + TEAM_HEAD_GAP), 0), head)
    painter.end()
    return strip


def team_icon(members, rover_form=None, ratio=1.0, size=TEAM_HEAD_SIZE):
    """配队表队伍格、选轴下拉里的图标; 画过的记下来(下拉里一份轴一行, 每次重排都要用)。"""
    key = (tuple(members), rover_form, round(ratio, 3), size)
    cached = _icon_cache.get(key)
    if cached is None:
        cached = _icon_cache[key] = QIcon(team_strip(members, rover_form, ratio, size))
    return cached


def issue_icon(ratio):
    """位置那格的橙色感叹号。先画成小图: 表格的图标尺寸是按三个头像定的, 矢量图标会被撑大。"""
    return QIcon(icon('alert', WARN, 2).pixmap(QSize(ISSUE_ICON_SIZE, ISSUE_ICON_SIZE), ratio))


def axis_text(entry):
    """一份轴的短名: 标题(太长截断) + 作者 版本; 内置代码写明是内置。"""
    if not entry.runs_custom_code:
        return {KIND_GENERIC: '按定位凑的(内置代码)', KIND_FILL: '凑数(内置代码)'}.get(entry.kind, '内置代码')
    title = entry.title if len(entry.title) <= AXIS_TITLE_CHARS else entry.title[:AXIS_TITLE_CHARS] + '…'
    byline = ' '.join(part for part in (entry.author, entry.version) if part)
    return f'{title}  ({byline})' if byline else title


def kind_text(entry):
    """类别 · 来源; 两个一样时(内置)只写一个。"""
    if entry.kind_label == entry.source_label:
        return entry.kind_label
    return f'{entry.kind_label} · {entry.source_label}'


def axis_tag(entry, count=0):
    """「用哪份轴」那格右边的小字: 类别(内置代码的轴名里已经写了, 不重复)、代码不在本地的写上、这队不止一份轴的写几份。
    来源看悬停。"""
    parts = []
    if entry.runs_custom_code:
        parts.append(entry.kind_label)
        if code_status(entry) not in (CODE_LIVE, CODE_VARIANT):
            parts.append(code_status_label(entry))
    if count > 1:
        parts.append(f'共 {count} 份')
    return ' · '.join(parts)


class CharTile(QFrame):
    """一个角色(或漂泊者的一种形态): 头像(点一下切换用不用) + 名字 + 命座下拉(不用时灰着, 命座照样记着)。"""

    def __init__(self, key, title, tooltip, pixmap, on_owned, on_chain, parent=None):
        super().__init__(parent)
        self.key = key
        self.setFixedWidth(TILE_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        head = QIcon()
        head.addPixmap(pixmap, QIcon.Mode.Normal, QIcon.State.On)
        head.addPixmap(dimmed(pixmap), QIcon.Mode.Normal, QIcon.State.Off)
        self.button = QToolButton(self)
        self.button.setCheckable(True)
        self.button.setAutoRaise(True)
        self.button.setIcon(head)
        self.button.setIconSize(QSize(HEAD_SIZE, HEAD_SIZE))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setToolTip(tooltip)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.name_label = QLabel(title, self)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.name_label)
        self.chain_combo = ComboBox(CHAIN_ITEMS, parent=self)
        self.chain_combo.setToolTip('共鸣链(命座)。? = 不知道: 配队时不排除, 只提示')
        layout.addWidget(self.chain_combo)
        self.button.toggled.connect(lambda checked: on_owned(key, checked))
        self.chain_combo.currentIndexChanged.connect(
            lambda index: on_chain(key, None if index <= 0 else index - 1))

    def set_state(self, owned, chain):
        for widget in (self.button, self.chain_combo):
            widget.blockSignals(True)
        self.button.setChecked(owned)
        self.chain_combo.setCurrentIndex(0 if chain is None else chain + 1)
        self.chain_combo.setEnabled(owned)
        self.name_label.setEnabled(owned)
        for widget in (self.button, self.chain_combo):
            widget.blockSignals(False)


class MemberPicker(QWidget):
    """一行: 标签 + 三个选人下拉(深塔复写的层上期是谁打的)。"""
    changed = Signal()

    def __init__(self, label, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label, self)
        self.label.setMinimumWidth(150)
        layout.addWidget(self.label)
        self.combos = []
        for _ in range(3):
            combo = ComboBox(parent=self)
            combo.setIconSize(QSize(MEMBER_ICON_SIZE, MEMBER_ICON_SIZE))
            combo.setMinimumWidth(120)
            combo.setToolTip('上期这几层用的人; 「—」= 没填')
            combo.currentIndexChanged.connect(lambda _index: self.changed.emit())
            layout.addWidget(combo)
            self.combos.append(combo)
        layout.addStretch(1)

    def set_choices(self, choices, slots):
        """choices = [(类名, 显示名, 图标)]; slots = 三个框各选谁(None = 没填; 角色库里没有的当没填)。"""
        for index, combo in enumerate(self.combos):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem('—', None)
            for name, title, item_icon in choices:
                combo.addItem(item_icon, title, name)
            wanted = slots[index] if index < len(slots) else None
            found = combo.findData(wanted) if wanted else -1
            combo.setCurrentIndex(found if found >= 0 else 0)
            combo.blockSignals(False)

    def slots(self):
        """三个框各选了谁, 按位置(没填是 None), 存盘用。"""
        return tuple(combo.currentData() or None for combo in self.combos)


# ---------------- 选轴面板 ----------------

PICK_AUTO = ''  # 「自动」那行的值: 存的时候删掉这格的指定
PICK_PANEL_WIDTH = 780
PICK_LIST_HEIGHT = 420
PICK_LIST_MIN_HEIGHT = 180
PICK_ROW_HEIGHT = 50
PICK_ROW_HEAD = 26  # 面板里每行的小头像
PICK_FILTER_HEAD = 28  # 按角色筛那排头像
PICK_MAX_ROWS = 150  # 筛完还多于这么多行只列前面的(海墟按定位凑的组合上千个)
PICK_KIND_ORDER = (KIND_WHEELCHAIR, KIND_NORMAL, KIND_ADVANCED, KIND_NATIVE, KIND_GENERIC)
VALUE_ROLE = Qt.ItemDataRole.UserRole
DETAIL_ROLE = Qt.ItemDataRole.UserRole + 1
TAG_ROLE = Qt.ItemDataRole.UserRole + 2
GROUP_ROLE = Qt.ItemDataRole.UserRole + 3
PICK_QSS = '''
QToolButton#pickHead {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 1px; }}
QToolButton#pickHead:hover {{ background: {hover}; }}
QToolButton#pickHead:checked {{ background: {soft}; border-color: {accent}; }}
QToolButton#pickChip {{ background: {control}; border: 1px solid {border}; border-radius: 12px; padding: 3px 12px; }}
QToolButton#pickChip:hover {{ background: {hover}; }}
QToolButton#pickChip:checked {{ background: {soft}; border-color: {accent}; }}
QListWidget#axisPickList {{ background: transparent; border: 0; outline: 0; }}
QListWidget#axisPickList::item {{ border-radius: 8px; }}
QListWidget#axisPickList::item:hover {{ background: {hover}; }}
QListWidget#axisPickList::item:selected {{ background: {strong}; }}
QToolButton#teamSlot {{ background: {control}; border: 1px dashed {border}; border-radius: 10px; padding: 4px; }}
QToolButton#teamSlot:hover {{ background: {hover}; }}
'''
TEAM_PANEL_WIDTH = 720
TEAM_HEAD = 36  # 选人面板里每个人的头像
TEAM_SLOT_HEAD = 44  # 上面三格挑了的人
TEAM_LIST_HEIGHT = 200  # 「现成的队」列表
TEAM_LIST_MIN_HEIGHT = 96
TEAM_MAX_ROWS = 80


@dataclass
class PickChoice:
    """选轴面板里的一份轴。"""
    value: str  # 存进 manual_picks 的轴 id
    title: str  # 第一行: 轴名 (作者 版本)
    detail: str  # 第二行: 队伍、命座、要注意的
    tag: str  # 右上角: 类别 · 本地有没有
    tip: str  # 悬停: 轴的说明
    order: tuple  # 按号位的三个人(画头像)
    rover_form: object
    team: tuple  # 同一支队(漂泊者同一形态)的几份排在一起
    units: frozenset  # 按头像筛用的人, 见 member_unit
    kind: str
    local: bool  # 本地有代码(不用下载)
    search: str  # 搜索用(已转小写)


def member_unit(name, rover_form=None):
    """按头像筛时的一个人: 漂泊者分形态(雷主、风主各算一个), 别人只看类名。"""
    return name, rover_form if name == ROVER else None


def fit_popover(panel, anchor, list_widget, list_height, panel_width, min_height=PICK_LIST_MIN_HEIGHT):
    """面板宽高跟着窗口; 下面放得下放下面, 不然放空间大的那边、列表缩短。返回放不放上面。"""
    window = anchor.window()
    width = min(panel_width, max(360, window.width() - 16))
    panel.setFixedWidth(width)
    list_widget.setFixedHeight(list_height)
    layout = panel.layout()
    layout.activate()
    total = layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
    others = total - list_height
    top = anchor.mapTo(window, QPoint(0, 0)).y()
    below = window.height() - (top + anchor.height()) - 12
    above_space = top - 12
    if below >= total:
        return False
    if above_space >= total:
        return True
    room = max(below, above_space)
    list_widget.setFixedHeight(max(min_height, room - others))
    return above_space > below


def list_fit(list_widget, cap):
    """列表的行加起来多高, 最多 cap: 这队只有一两份轴时面板别留一大片空(打开后搜、筛的时候高度不变)。"""
    height = 2 * list_widget.frameWidth()
    for row in range(list_widget.count()):
        height += list_widget.sizeHintForRow(row)
        if height >= cap:
            return cap
    return height


def special_icon(name, ratio=1.0):
    """「自动」「原代码」两行的图标: 和头像条一样宽, 中间一个线条图标。"""
    key = ('special', name, round(ratio, 3))
    cached = _icon_cache.get(key)
    if cached is None:
        width, height, glyph = PICK_ROW_HEAD * 3 + TEAM_HEAD_GAP * 2, PICK_ROW_HEAD, 20
        pixmap = QPixmap(max(1, round(width * ratio)), max(1, round(height * ratio)))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.drawPixmap(QPointF((width - glyph) / 2, (height - glyph) / 2),
                           icon(name, 'text_secondary').pixmap(QSize(glyph, glyph), ratio))
        painter.end()
        cached = _icon_cache[key] = QIcon(pixmap)
    return cached


CELL_WIDGET_INSET = 4  # 配队表里下拉离格子左右边
CHECK_GAP = 16  # 并排的勾选框隔多远: 要比框和自己的字(8)远, 不然看成勾的是前一个
ISSUE_ICON_SIZE = 16


class CellWidgetDelegate(QStyledItemDelegate):
    """配队表放下拉的格子(setCellWidget): 下拉占满格子宽, 左右各留 CELL_WIDGET_INSET, 列宽按下拉要的宽算。
    默认的会照表格 item 左右各 12px 的 padding 把下拉挤窄, 按内容定列宽时又不算这 24px, 队名就截掉了。"""

    def updateEditorGeometry(self, editor, option, index):
        super().updateEditorGeometry(editor, option, index)
        top, height = editor.geometry().top(), editor.geometry().height()
        editor.setGeometry(option.rect.left() + CELL_WIDGET_INSET, top,
                           max(0, option.rect.width() - 2 * CELL_WIDGET_INSET), height)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        view = self.parent()
        widget = view.indexWidget(index) if isinstance(view, QAbstractItemView) else None
        if widget is not None:
            widget.ensurePolished()  # 套上页面的样式(字号)再量
            size.setWidth(max(size.width(), widget.sizeHint().width() + 2 * CELL_WIDGET_INSET))
        return size

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.column() == SLOT_COLUMN:  # 图标放字后面, 有没有图标的行字都对齐
            option.decorationPosition = QStyleOptionViewItem.Position.Right
            option.decorationSize = QSize(ISSUE_ICON_SIZE, ISSUE_ICON_SIZE)


class PickDelegate(QStyledItemDelegate):
    """选轴面板的一行: 左边按号位三个头像; 右边两行字(轴名; 队伍、命座), 右上角类别和本地有没有。
    同一支队的第一行上面画一条分隔线。背景(悬停、选中)照 QSS 画。"""

    def sizeHint(self, option, index):
        return QSize(max(option.rect.width(), 200), PICK_ROW_HEIGHT)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        title = opt.text
        item_icon = index.data(Qt.ItemDataRole.DecorationRole)  # 别拿 opt.icon: 下面清掉它时会一起变空
        item_icon = item_icon if isinstance(item_icon, QIcon) else QIcon()
        opt.text, opt.icon = '', QIcon()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        rect = opt.rect.adjusted(10, 0, -10, 0)
        painter.save()
        if index.data(GROUP_ROLE):
            painter.setPen(QPen(theme.color('border_strong'), 1))
            painter.drawLine(rect.left(), opt.rect.top(), rect.right(), opt.rect.top())
        icon_width = PICK_ROW_HEAD * 3 + TEAM_HEAD_GAP * 2
        if not item_icon.isNull():
            top = rect.top() + (rect.height() - PICK_ROW_HEAD) // 2
            item_icon.paint(painter, QRect(rect.left(), top, icon_width, PICK_ROW_HEAD),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        enabled = bool(opt.state & QStyle.StateFlag.State_Enabled) and bool(index.flags() & Qt.ItemFlag.ItemIsEnabled)
        main_color = theme.color('text' if enabled else 'text_tertiary')
        minor_color = theme.color('text_secondary' if enabled else 'text_tertiary')
        small = QFont(opt.font)
        small.setPixelSize(12)
        small_metrics, metrics = QFontMetrics(small), QFontMetrics(opt.font)
        tag = index.data(TAG_ROLE) or ''
        detail = index.data(DETAIL_ROLE) or ''
        x = rect.left() + (icon_width + 12 if not item_icon.isNull() else 0)
        tag_width = small_metrics.horizontalAdvance(tag) + 12 if tag else 0
        if detail:
            title_rect = QRect(x, rect.top() + 6, rect.right() - x - tag_width, 20)
        else:
            title_rect = QRect(x, rect.top(), rect.right() - x - tag_width, rect.height())
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(opt.font)
        painter.setPen(main_color)
        painter.drawText(title_rect, align, metrics.elidedText(title, Qt.TextElideMode.ElideRight, title_rect.width()))
        painter.setFont(small)
        painter.setPen(minor_color)
        if tag:
            painter.drawText(QRect(rect.right() - tag_width, title_rect.top(), tag_width, title_rect.height()),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, tag)
        if detail:
            detail_rect = QRect(x, rect.top() + 27, rect.right() - x, 18)
            painter.drawText(detail_rect, align,
                             small_metrics.elidedText(detail, Qt.TextElideMode.ElideRight, detail_rect.width()))
        painter.restore()


class AxisPicker(Popover):
    """「用哪份轴」点开的面板: 配队表里列这一格这队的几份轴; 搜轴名、作者(空格隔开几个词都要有), 按类别、本地有没有筛;
    列的轴不止一支队时(测试、以后别处用)还能点头像只看带这些人的队, 同一支队的几份排在一起。
    最上面两行固定: 「自动」= 这队分最高的那份(海墟上半默认是内置代码); 「原代码」= 这队不用轴、内置角色逻辑打。"""
    chosen = Signal(object, str)  # (位置键, 存的值: '' 自动 / NATIVE_PICK / 轴 id)

    def __init__(self, parent):
        super().__init__(parent)
        self.key = None
        self.choices = []
        self.current = PICK_AUTO
        self.specials = []
        self.head_buttons = {}
        self.kind_chips = {}
        self.local_chip = None
        self.ratio = 1.0
        self.setFixedWidth(PICK_PANEL_WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.body = QWidget(self)  # 面板自己的样式挂在这层: 换主题时 Popover 重设的是外层
        outer.addWidget(self.body)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)
        header = QHBoxLayout()
        self.title_label = Label('', role='strong')
        header.addWidget(self.title_label)
        header.addStretch(1)
        self.count_label = Label('', role='caption')
        header.addWidget(self.count_label)
        layout.addLayout(header)
        self.search = QLineEdit(self.body)
        self.search.setPlaceholderText('搜角色、轴名、作者(空格隔开多个词)')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search', 'text_tertiary'), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._refill)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.heads_box = QWidget(self.body)
        self.heads_layout = FlowLayout(self.heads_box, spacing=2)
        layout.addWidget(self.heads_box)
        self.chips_box = QWidget(self.body)
        self.chips_layout = QHBoxLayout(self.chips_box)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        layout.addWidget(self.chips_box)
        self.list = QListWidget(self.body)
        self.list.setObjectName('axisPickList')
        self.list.setItemDelegate(PickDelegate(self.list))
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setMouseTracking(True)
        self.list.setFixedHeight(PICK_LIST_HEIGHT)
        self.list.itemClicked.connect(self._choose)
        self.list.itemActivated.connect(self._choose)
        layout.addWidget(self.list)
        layout.addWidget(Label('↑↓ 挑 · Enter 选中 · Esc 关闭 · 悬停看轴的说明', role='caption'))

    def open_for(self, anchor, key, slot_label, choices, current, auto_detail, native_detail=None, ratio=1.0):
        """在 anchor 下面(放不下就上面)打开。current = 这格现在存的值; native_detail 为 None 时不列「原代码」。"""
        self.key = key
        self.choices = list(choices)
        self.current = current or PICK_AUTO
        self.ratio = ratio
        self.title_label.setText(f'{slot_label} 用哪份轴')
        self.specials = [(PICK_AUTO, '自动', auto_detail, 'reset')]
        if native_detail is not None:
            self.specials.append((NATIVE_PICK, '原代码(不用轴)', native_detail, 'code'))
        self._apply_style()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._build_filters()
        self._refill()
        above = fit_popover(self, anchor, self.list, list_fit(self.list, PICK_LIST_HEIGHT), PICK_PANEL_WIDTH)
        self.popup(anchor, above=above, gap=4)
        self.search.setFocus()

    def choose_value(self, value):
        """选值为 value 的那行(和点它一样); 列表里没有返回 False。"""
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(VALUE_ROLE) == value:
                return self._choose(item)
        return False

    def visible_values(self):
        """现在列出来的值(按显示顺序, 不含提示行)。"""
        values = (self.list.item(row).data(VALUE_ROLE) for row in range(self.list.count()))
        return [value for value in values if value is not None]

    # ---- 内部 ----

    def _apply_style(self):
        self.body.setStyleSheet(_pick_qss())

    def _clear_layout(self, layout):
        while (item := layout.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _build_filters(self):
        self._clear_layout(self.heads_layout)
        self.head_buttons = {}
        counts = Counter(unit for choice in self.choices for unit in choice.units)
        for unit, count in sorted(counts.items(), key=lambda item: (-item[1], member_zh(*item[0]))):
            name, form = unit
            button = QToolButton(self.heads_box)
            button.setObjectName('pickHead')
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(QIcon(head_pixmap(name, PICK_FILTER_HEAD, self.ratio, form)))
            button.setIconSize(QSize(PICK_FILTER_HEAD, PICK_FILTER_HEAD))
            button.setToolTip(f'{member_zh(name, form)} · {count} 份: 点一下只看带{member_zh(name, form)}的')
            button.toggled.connect(self._refill)
            self.heads_layout.addWidget(button)
            self.head_buttons[unit] = button
        teams = {choice.team for choice in self.choices}
        self.heads_box.setVisible(len(teams) > 1 and len(self.head_buttons) > 1)  # 只有一支队时点头像没用
        self._clear_layout(self.chips_layout)
        self.kind_chips, self.local_chip = {}, None
        kinds = Counter(choice.kind for choice in self.choices)
        chips = []
        if len(kinds) > 1:
            for kind in PICK_KIND_ORDER:
                if kinds[kind]:
                    self.kind_chips[kind] = self._chip(f'{KIND_LABELS.get(kind, kind)} {kinds[kind]}')
                    chips.append(self.kind_chips[kind])
        local = sum(1 for choice in self.choices if choice.local)
        if 0 < local < len(self.choices):
            self.local_chip = self._chip(f'本地有 {local}')
            self.local_chip.setToolTip('只看本地已经有代码的(不用下载)')
            chips.append(self.local_chip)
        for chip in chips:
            self.chips_layout.addWidget(chip)
        self.chips_layout.addStretch(1)
        self.chips_box.setVisible(bool(chips))

    def _chip(self, text):
        chip = QToolButton(self.chips_box)
        chip.setObjectName('pickChip')
        chip.setText(text)
        chip.setCheckable(True)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.toggled.connect(self._refill)
        return chip

    @staticmethod
    def _matches(choice, tokens, heads, kinds, local_only):
        if heads and not heads <= choice.units:
            return False
        if kinds and choice.kind not in kinds:
            return False
        if local_only and not choice.local:
            return False
        return all(token in choice.search for token in tokens)

    def _refill(self, *_args):
        tokens = self.search.text().casefold().split()
        heads = {unit for unit, button in self.head_buttons.items() if button.isChecked()}
        kinds = {kind for kind, chip in self.kind_chips.items() if chip.isChecked()}
        local_only = self.local_chip is not None and self.local_chip.isChecked()
        filtering = bool(tokens or heads or kinds or local_only)
        matched = [choice for choice in self.choices if self._matches(choice, tokens, heads, kinds, local_only)]
        self.list.clear()
        for value, title, detail, icon_name in self.specials:
            item = QListWidgetItem(special_icon(icon_name, self.ratio), title)
            item.setData(VALUE_ROLE, value)
            item.setData(DETAIL_ROLE, detail)
            item.setToolTip(detail)
            self.list.addItem(item)
        previous = None
        for number, choice in enumerate(matched[:PICK_MAX_ROWS]):
            item = QListWidgetItem(team_icon(choice.order, choice.rover_form, self.ratio, PICK_ROW_HEAD), choice.title)
            item.setData(VALUE_ROLE, choice.value)
            item.setData(DETAIL_ROLE, choice.detail)
            item.setData(TAG_ROLE, choice.tag)
            item.setData(GROUP_ROLE, number == 0 or choice.team != previous)
            item.setToolTip(choice.tip)
            self.list.addItem(item)
            previous = choice.team
        hidden = len(matched) - PICK_MAX_ROWS
        if hidden > 0:
            self._add_note(f'还有 {hidden} 个没列出来: 点上面的头像或打字缩小范围')
        elif not matched:
            self._add_note('没有对得上的: 换个词, 或少点几个头像' if filtering else '这个位置没有能用的轴')
        self.count_label.setText(f'{len(matched)} / {len(self.choices)} 份' if filtering
                                 else f'共 {len(self.choices)} 份')
        reachable = {unit for choice in matched for unit in choice.units}
        for unit, button in self.head_buttons.items():
            button.setEnabled(button.isChecked() or unit in reachable)
        # 筛的时候先选中第一个对得上的(直接 Enter 就是它), 不筛的时候选中现在用的
        target = len(self.specials) if filtering and matched else None
        if target is None:
            target = next((row for row in range(self.list.count())
                           if self.list.item(row).data(VALUE_ROLE) == self.current), None)
        if target is not None:
            self.list.setCurrentRow(target)
            self.list.scrollToItem(self.list.item(target), QAbstractItemView.ScrollHint.EnsureVisible)

    def _add_note(self, text):
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.list.addItem(item)

    def _move(self, step):
        rows = [row for row in range(self.list.count())
                if self.list.item(row).flags() & Qt.ItemFlag.ItemIsSelectable]
        if not rows:
            return
        current = self.list.currentRow()
        if current in rows:
            target = rows[max(0, min(len(rows) - 1, rows.index(current) + step))]
        else:
            target = rows[0] if step > 0 else rows[-1]
        self.list.setCurrentRow(target)
        self.list.scrollToItem(self.list.item(target))

    def _choose(self, item):
        if item is None or self.key is None or not item.flags() & Qt.ItemFlag.ItemIsSelectable:
            return False
        value = item.data(VALUE_ROLE)
        if value is None:
            return False
        key, self.key = self.key, None  # 单击和双击会各来一次, 只认第一次
        self.close_popover()
        self.chosen.emit(key, value)
        return True

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            steps = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}
            if event.key() in steps:
                self._move(steps[event.key()])
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._choose(self.list.currentItem())
                return True
        return super().eventFilter(watched, event)


class PickCombo(ComboBox):
    """「队伍」「用哪份轴」那格: 看着和下拉一样(显示这格现在用的), 点开是选人 / 选轴面板。"""

    def __init__(self, on_open, parent=None):
        super().__init__(parent=parent)
        self._on_open = on_open
        self._tag = ''

    def showPopup(self):
        self._on_open(self)

    def tag(self):
        return self._tag

    def set_tag(self, text):
        """箭头左边的小字; 名字太长时截名字, 小字总看得全。"""
        self._tag = text
        self.update()

    def paintEvent(self, event):
        if not self._tag:
            super().paintEvent(event)
            return
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        field = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                            QStyle.SubControl.SC_ComboBoxEditField, self)
        field.setRight(self.width() - 34)  # 样式算的文字区离箭头还空着一截, 小字贴着箭头放
        small = QFont(self.font())
        small.setPixelSize(12)
        tag_width = QFontMetrics(small).horizontalAdvance(self._tag)
        option.currentText = self.fontMetrics().elidedText(option.currentText, Qt.TextElideMode.ElideRight,
                                                           max(0, field.width() - tag_width - 16))
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)
        painter.setFont(small)
        painter.setPen(theme.color('text_secondary'))
        painter.drawText(field, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._tag)


@dataclass
class TeamChoice:
    """选人面板下面「现成的队」的一行: 一支有轴的队(或内置标准队), 点一下整队换上。"""
    value: str  # planner.team_value
    order: tuple  # 按号位的三个人(画头像)
    rover_form: object
    units: frozenset  # member_unit
    title: str  # 队伍 + 命座
    detail: str  # 分最高的那份轴, 一共几份
    tag: str  # 类别
    tip: str


class TeamPicker(Popover):
    """「队伍」那格点开的面板: 点头像挑三个人(再点一下拿掉, 点上面挑好的也是拿掉), 挑满三个点「确定」;
    下面列带着已经挑的人的现成的队(有轴的、内置标准队, 分高的在前), 点一行整队换上。
    搜名字按 Enter 加搜到的第一个。同一批位置里别的格子用了的人头像淡一点、悬停写在哪队(照样能挑, 重人会标在提示里)。
    「交回自动」清掉这格挑的人和指定的轴; 矩阵的格子还有「删掉这队」。"""
    chosen = Signal(object, str)  # (位置键, 存的值: '' 交回自动 / planner.team_value)
    removed = Signal(object)  # (位置键): 矩阵删掉这一队

    def __init__(self, parent):
        super().__init__(parent)
        self.key = None
        self.units = []  # 能挑的人 [(类名, 漂泊者形态)]
        self.selected = []  # 挑了的, 最多三个
        self.teams = []  # [TeamChoice]
        self.used_by = {}  # {类名: 别的哪一格在用}
        self.unit_tip = None
        self.tiles = {}
        self.ratio = 1.0
        self.setFixedWidth(TEAM_PANEL_WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.body = QWidget(self)  # 面板自己的样式挂在这层(同选轴面板)
        outer.addWidget(self.body)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)
        self.title_label = Label('', role='strong')
        layout.addWidget(self.title_label)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.slot_buttons = []
        for index in range(3):
            button = QToolButton(self.body)
            button.setObjectName('teamSlot')
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(TEAM_SLOT_HEAD, TEAM_SLOT_HEAD))
            button.setFixedWidth(TEAM_SLOT_HEAD + 40)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, index=index: self._remove(index))
            top.addWidget(button)
            self.slot_buttons.append(button)
        top.addStretch(1)
        self.delete_button = Button('删掉这队', icon='trash')
        self.delete_button.setToolTip('后面的队往前挪一格')
        self.delete_button.clicked.connect(self._remove_team)
        top.addWidget(self.delete_button)
        self.reset_button = Button('交回自动', icon='reset')
        self.reset_button.setToolTip('这格不自己挑了, 按自动排(连指定的轴一起清掉)')
        self.reset_button.clicked.connect(lambda: self._emit(''))
        top.addWidget(self.reset_button)
        self.confirm_button = Button('确定', icon='check', variant='primary')
        self.confirm_button.clicked.connect(self._confirm)
        top.addWidget(self.confirm_button)
        layout.addLayout(top)
        self.search = QLineEdit(self.body)
        self.search.setPlaceholderText('搜角色')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search', 'text_tertiary'), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter_tiles)
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.heads_box = QWidget(self.body)
        self.heads_layout = FlowLayout(self.heads_box, spacing=2)
        layout.addWidget(self.heads_box)
        self.list_label = Label('', role='caption')
        layout.addWidget(self.list_label)
        self.list = QListWidget(self.body)
        self.list.setObjectName('axisPickList')
        self.list.setItemDelegate(PickDelegate(self.list))
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setMouseTracking(True)
        self.list.setFixedHeight(TEAM_LIST_HEIGHT)
        self.list.itemClicked.connect(self._choose_team)
        self.list.itemActivated.connect(self._choose_team)
        layout.addWidget(self.list)
        layout.addWidget(Label('点头像加人、再点拿掉 · 搜名字按 Enter 加 · Esc 关闭', role='caption'))

    def open_for(self, anchor, key, slot_label, units, current, teams, used_by=None, unit_tip=None,
                 can_reset=False, can_delete=False, ratio=1.0):
        """在 anchor 下面(放不下就上面)打开。current = 这格现在的三个人(先选上, 改一两个人方便);
        can_reset: 这格挑过人或指定过轴(才有「交回自动」); can_delete: 矩阵的格子、这个子模式不止一队(才有「删掉这队」)。"""
        self.key = key
        self.units = list(units)
        self.selected = [unit for unit in current if unit in self.units][:3]
        self.teams = list(teams)
        self.used_by = dict(used_by or {})
        self.unit_tip = unit_tip
        self.ratio = ratio
        self.title_label.setText(f'{slot_label} 用谁')
        self.reset_button.setVisible(bool(can_reset))
        self.delete_button.setVisible(bool(can_delete))
        self.body.setStyleSheet(_pick_qss())
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._build_tiles()
        self._sync()
        above = fit_popover(self, anchor, self.list, TEAM_LIST_HEIGHT, TEAM_PANEL_WIDTH, TEAM_LIST_MIN_HEIGHT)
        self.popup(anchor, above=above, gap=4)
        self.search.setFocus()

    def toggle(self, unit):
        """点了一个人的头像: 挑了的拿掉, 没挑的加进来(挑满三个、或已经有漂泊者时加不进)。"""
        if unit in self.selected:
            self.selected.remove(unit)
        elif self._addable(unit):
            self.selected.append(unit)
        self._sync()

    def visible_teams(self):
        """「现成的队」现在列出来的(按显示顺序, 不含提示行)。"""
        values = (self.list.item(row).data(VALUE_ROLE) for row in range(self.list.count()))
        return [value for value in values if value is not None]

    def choose_team(self, value):
        """点「现成的队」里值为 value 的那行; 列表里没有返回 False。"""
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(VALUE_ROLE) == value:
                return self._choose_team(item)
        return False

    # ---- 内部 ----

    def _addable(self, unit):
        if len(self.selected) >= 3:
            return False
        return unit[0] != ROVER or all(name != ROVER for name, _form in self.selected)  # 漂泊者只能上一个形态

    def _build_tiles(self):
        while (item := self.heads_layout.takeAt(0)) is not None:
            if item.widget() is not None:
                item.widget().deleteLater()
        self.tiles = {}
        small = QFont(self.font())
        small.setPixelSize(12)
        for unit in self.units:
            name, form = unit
            pixmap = head_pixmap(name, TEAM_HEAD, self.ratio, form)
            where = self.used_by.get(name)
            button = QToolButton(self.heads_box)
            button.setObjectName('pickHead')
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFont(small)
            button.setIcon(QIcon(dimmed(pixmap, 0.4) if where else pixmap))
            button.setIconSize(QSize(TEAM_HEAD, TEAM_HEAD))
            button.setText(member_zh(name, form))
            tip = self.unit_tip(unit) if self.unit_tip is not None else member_zh(name, form)
            button.setToolTip(tip + (f'\n{where}在用' if where else ''))
            button.clicked.connect(lambda _checked=False, unit=unit: self.toggle(unit))
            self.heads_layout.addWidget(button)
            self.tiles[unit] = button

    def _sync(self):
        """头像勾没勾、能不能点, 上面三格, 「确定」, 下面的现成的队: 都照 self.selected 摆。"""
        for unit, button in self.tiles.items():
            chosen = unit in self.selected
            button.setChecked(chosen)
            button.setEnabled(chosen or self._addable(unit))
        for index, button in enumerate(self.slot_buttons):
            if index < len(self.selected):
                name, form = self.selected[index]
                button.setIcon(QIcon(head_pixmap(name, TEAM_SLOT_HEAD, self.ratio, form)))
                button.setText(member_zh(name, form))
                button.setToolTip('点一下拿掉')
            else:
                button.setIcon(icon('users', 'text_tertiary'))
                button.setText('—')
                button.setToolTip('在下面点头像加人')
        self.confirm_button.setEnabled(len(self.selected) == 3)
        self._refill()

    def _refill(self):
        """没挑满: 只列带着挑了的人的队; 挑满三个(刚打开时是这格现在的三个人): 全列出来, 和这三个人重合多的在前,
        整队换或换一两个人都不用先点掉。"""
        chosen = set(self.selected)
        full = len(chosen) == 3
        if full:
            matched = sorted(self.teams, key=lambda team: -len(chosen & team.units))  # 同样多的照分数
        else:
            matched = [team for team in self.teams if chosen <= team.units]
        self.list.clear()
        exact = next((team for team in matched if team.units == chosen), None) if full else None
        if full and exact is None:
            self._note('这三个人没有现成的轴, 点「确定」用内置代码打')
        for team in matched[:TEAM_MAX_ROWS]:
            item = QListWidgetItem(team_icon(team.order, team.rover_form, self.ratio, PICK_ROW_HEAD), team.title)
            item.setData(VALUE_ROLE, team.value)
            item.setData(DETAIL_ROLE, team.detail)
            item.setData(TAG_ROLE, team.tag)
            item.setToolTip(team.tip)
            self.list.addItem(item)
            if team is exact:
                self.list.setCurrentItem(item)  # 挑的这三个人就是这队: 标出来
        if not matched and not full:
            self._note('没有带这几个人的现成的队' if chosen else '没有现成的队, 点头像挑三个人')
        self.list_label.setText(f'现成的队 {len(matched)}')

    def _note(self, text):
        note = QListWidgetItem(text)
        note.setFlags(Qt.ItemFlag.NoItemFlags)
        self.list.addItem(note)

    def _filter_tiles(self, text):
        tokens = text.casefold().split()
        for (name, form), button in self.tiles.items():
            words = ' '.join([member_zh(name, form), zh_name(name), name] + list(short_names(name))).casefold()
            button.setHidden(not all(token in words for token in tokens))
        self.heads_layout.invalidate()

    def _remove(self, index):
        if index < len(self.selected):
            self.selected.pop(index)
            self._sync()

    def _confirm(self):
        if len(self.selected) != 3:
            return False
        form = next((form for name, form in self.selected if name == ROVER), None)
        return self._emit(team_value([name for name, _form in self.selected], form))

    def _choose_team(self, item):
        if item is None or not item.flags() & Qt.ItemFlag.ItemIsSelectable:
            return False
        value = item.data(VALUE_ROLE)
        return bool(value) and self._emit(value)

    def _emit(self, value):
        key, self.key = self.key, None  # 单击和双击会各来一次, 只认第一次
        if key is None:
            return False
        self.close_popover()
        self.chosen.emit(key, value)
        return True

    def _remove_team(self):
        key, self.key = self.key, None
        if key is None:
            return False
        self.close_popover()
        self.removed.emit(key)
        return True

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.Type.KeyPress \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            found = [unit for unit, button in self.tiles.items()
                     if not button.isHidden() and unit not in self.selected and self._addable(unit)]
            if self.search.text().strip() and found:
                self.toggle(found[0])
                self.search.clear()
            else:
                self._confirm()
            return True
        return super().eventFilter(watched, event)


def _pick_qss():
    accent = theme.accent()
    tokens = theme.tokens()
    return PICK_QSS.format(hover=tokens['control_hover'], control=tokens['control'], border=tokens['border_strong'],
                           accent=accent.name(), soft=rgba(accent, 0.16), strong=rgba(accent, 0.30))


class EndgameTab(CustomTab):
    # 后台线程干完活, 把(回调, 结果, 异常)交回界面线程
    background_done = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.background_done.connect(lambda done, result, error: done(result, error))
        self.options = Config('EndgameTab', dict(OPTIONS_DEFAULT))
        self.book = load_book()  # 用谁、命座三个本共用
        self.catalog = None
        self.catalog_stamp = None  # 建目录时工坊索引缓存的修改时间; 别的页更新了缓存, 回到这页时重读
        self.catalog_loading = False
        self.busy = False
        self.plan = None
        self.tiles = {}
        self.copy_pickers = {}
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(300)
        self.save_timer.timeout.connect(self._save_and_replan)
        self.tower_timer = QTimer(self)
        self.tower_timer.setInterval(500)
        self.tower_timer.timeout.connect(self._refresh_tower_state)
        self.tower_timer.timeout.connect(self._refresh_matrix_state)
        self.tower_timer.timeout.connect(self._refresh_wastes_state)
        self.wastes_cache = None  # (本期金色信物, 每格怪的抗性, 海域特性, 放大镜里的怪): 自动海墟打本时存的, 用到时读, 打完/再打开这页重读
        self.tower_cache = None  # 深塔每层的怪和深境干扰: 自动深塔开打前读到存的, 同上
        self._tower_active = False
        self._wastes_active = False
        self.axis_picker = AxisPicker(self)
        self.axis_picker.chosen.connect(self._on_pick_chosen)
        self.team_picker = TeamPicker(self)
        self.team_picker.chosen.connect(self._on_team_chosen)
        self.team_picker.removed.connect(self._on_team_removed)
        self.suggested = {}  # {位置键: TeamPick}: 不算手选的、程序自己排的(提示「跟着换了」、建议那格悬停用)
        self._axis_groups = (None, {})  # (哪次配队, {(三个人, 漂泊者形态): 这队能用的轴}): 同一次配队的几格共用
        self._team_rows = (None, [])  # (哪次配队, 选人面板「现成的队」)
        self._buff_titles = {}  # 子模式 -> 增幅回路卡名(_show_plan 每次重读)

        # 三个本各一个页签; 用人三个本共用, 下面的配队、自动打跟着页签换成那个本的
        self.mode_tabs = TabStrip('underline')
        for mode in MODES:
            self.mode_tabs.add_tab(mode, MODE_TABS[mode])
        stored_mode = self.options.get('mode', MODE_TOWER)
        self.mode_tabs.set_current(stored_mode if stored_mode in MODES else MODE_TOWER)
        self.add_widget(self.mode_tabs)
        self.add_card('用人', self._build_roster_card())
        self.add_card('推荐配队', self._build_plan_card())
        self.tower_card = self.add_card('自动深塔', self._build_tower_run_card())
        self.matrix_card = self.add_card('自动矩阵', self._build_matrix_run_card())
        self.wastes_card = self.add_card('自动海墟', self._build_wastes_run_card())
        self._sync_mode_options()
        self._refresh_roster_view()
        self._update_mode_view()
        self.mode_tabs.current_changed.connect(self._on_mode_changed)

    @property
    def name(self):
        return '自动打本'

    @property
    def icon(self):
        return icon('gamepad')

    # ---------------- 用人(用谁、几链, 三个本共用) ----------------

    def _build_roster_card(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.roster_summary = Label('', role='secondary')
        top.addWidget(self.roster_summary, 1)
        self.only_owned_check = QCheckBox('只看用的')
        self.only_owned_check.toggled.connect(self._apply_tile_filter)
        top.addWidget(self.only_owned_check)
        all_button = Button('全都用', icon='check')
        all_button.setToolTip('列表里的角色全都用(再把不用的点掉)')
        all_button.clicked.connect(lambda: self._set_all_owned(True))
        top.addWidget(all_button)
        clear_button = Button('清空', icon='x')
        clear_button.setToolTip('全不用(漂泊者除外); 命座不清')
        clear_button.clicked.connect(lambda: self._set_all_owned(False))
        top.addWidget(clear_button)
        layout.addLayout(top)
        layout.addWidget(Label('点头像切换用不用, 下拉填共鸣链; 深塔、矩阵、海墟共用', role='caption'))
        grid = QWidget()
        self.tile_grid = grid
        self.tile_layout = FlowLayout(grid, spacing=6)
        ratio = screen_ratio(self)
        for form in ROVER_FORMS:
            title = ROVER_FORM_ZH[form]
            tooltip = f'漂泊者·{ELEMENT_ZH[form]}({title})\n点一下切换用不用; 四种形态的共鸣链分开记'
            self._add_tile((ROVER, form), title, tooltip, head_pixmap(ROVER, HEAD_SIZE, ratio, form), grid)
        rank = release_rank()
        # 新角色排前面
        for info in sorted(all_characters().values(), key=lambda item: -rank.get(item.class_name, 0)):
            if info.class_name == ROVER:
                continue
            kind = f'{info.element_zh}{info.role_zh}'
            tooltip = f'{info.zh_name}({kind})\n点一下切换用不用' if kind else info.zh_name
            self._add_tile(info.class_name, info.zh_name, tooltip, head_pixmap(info.class_name, HEAD_SIZE, ratio),
                           grid)
        layout.addWidget(grid)
        return box

    def _add_tile(self, key, title, tooltip, pixmap, parent):
        tile = CharTile(key, title, tooltip, pixmap, self._on_owned, self._on_chain, parent)
        self.tiles[key] = tile
        self.tile_layout.addWidget(tile)

    def _roster(self):
        """用的人(三个本配队用的都是它); 是拷贝, 要改用谁去改 self.book。"""
        return self.book.roster()

    def _tile_state(self, key):
        if isinstance(key, tuple):
            return self.book.uses(ROVER, key[1]), self.book.chain(ROVER, key[1])
        return self.book.uses(key), self.book.chain(key)

    def _refresh_roster_view(self):
        for key, tile in self.tiles.items():
            tile.set_state(*self._tile_state(key))
        roster = self._roster()
        owned = [name for name in roster.owned_classes() if name != ROVER]
        forms = roster.owned_rover_forms()
        blank = (sum(1 for name in owned if roster.chain(name) is None)
                 + sum(1 for form in forms if roster.chain(ROVER, form) is None))
        chains = f'还有 {blank} 个没填命座' if blank else '命座都填了'
        self.roster_summary.setText(f'用 {len(owned)} 个角色 + 漂泊者 {len(forms)} 种形态, {chains}')
        self._apply_tile_filter()
        self._refresh_copy_pickers()

    def _apply_tile_filter(self):
        only_owned = self.only_owned_check.isChecked()
        for key, tile in self.tiles.items():
            tile.setVisible(not only_owned or self._tile_state(key)[0])
        # 格子少了卡片要跟着变矮: 让外面的布局重新问一次高度
        self.tile_layout.invalidate()
        self.tile_grid.updateGeometry()

    def _on_owned(self, key, owned):
        """点头像: 切换用不用(三个本共用)。"""
        if isinstance(key, tuple):
            self.book.set_rover_used(key[1], owned)
        else:
            self.book.set_used(key, owned)
        self._roster_changed()

    def _on_chain(self, key, chain):
        """填命座(三个本共用)。"""
        if isinstance(key, tuple):
            self.book.set_chain(ROVER, chain, key[1])
        else:
            self.book.set_chain(key, chain)
        self._roster_changed()

    def _set_all_owned(self, owned):
        """全都用 / 全不用; 清空不动漂泊者(剧情都会给), 也不动命座(没勾的人命座也记着)。"""
        for key in self.tiles:
            if isinstance(key, tuple):
                if owned:
                    self.book.set_rover_used(key[1], True)
            else:
                self.book.set_used(key, owned)
        self._roster_changed()

    def _roster_changed(self):
        self._refresh_roster_view()
        self.save_timer.start()

    def _save_and_replan(self):
        try:
            save_book(self.book)
        except OSError as e:
            show_toast(self.window(), f'角色库存不了: {e}', title='出错了', tone='danger')
        self._replan()

    # ---------------- 配队 ----------------

    def _build_plan_card(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        # 打法和这两个开关每个本各存各的(_sync_mode_options 照当前页签摆好)
        self.style_combo = ComboBox([style_label(style) for style in STYLES])
        self.style_combo.setToolTip(STYLE_TIP)
        self.style_combo.currentTextChanged.connect(self._on_style_changed)
        row.addWidget(self.style_combo)
        checks = self._check_row(row)
        self.advanced_check = QCheckBox('允许进阶/椰果轴')
        self.advanced_check.setToolTip('默认只用轮椅轴和普通轴; 进阶/椰果轴吃操作和练度, 打开后也参与配队')
        self.advanced_check.toggled.connect(self._on_options_changed)
        checks.addWidget(self.advanced_check)
        self.generic_check = QCheckBox('没有现成的队时按定位凑')
        self.generic_check.setToolTip('主C + 副C + 辅助凑一队; 凑不齐一套的, 剩下的人三个一队凑数, 尽量多出队。\n'
                                      '用内置代码打, 分数最低, 只在没别的队可用时上')
        self.generic_check.toggled.connect(self._on_options_changed)
        checks.addWidget(self.generic_check)
        self.stable_check = QCheckBox('打稳态协议')  # 只有矩阵有; 低难度、会复写, 默认不打
        self.stable_check.setToolTip('稳态协议会复写, 一般不用打; 勾上才排稳态的队, 自动矩阵才能选它')
        self.stable_check.setChecked(matrix_stable(self.options))
        self.stable_check.toggled.connect(self._on_stable_changed)
        checks.addWidget(self.stable_check)
        row.addStretch(1)
        self.refresh_button = Button('刷新工坊索引', icon='refresh')
        self.refresh_button.setToolTip('联网拉一次工坊里所有队伍代码的列表(只拉列表, 不下载代码)')
        self.refresh_button.clicked.connect(self._refresh_workshop)
        row.addWidget(self.refresh_button)
        self.download_button = Button('下载要用的轴', icon='download')
        self.download_button.setToolTip('把下面配队要用、本地还没有的工坊轴下到存档库。\n'
                                        '只进 configs/custom_team_variants, 不动正在生效的队伍代码; 打本时临时用它, 打完照旧')
        self.download_button.clicked.connect(self._download_needed)
        row.addWidget(self.download_button)
        layout.addLayout(row)
        self.tower_box = self._build_tower_box()
        layout.addWidget(self.tower_box)
        self.wastes_box = self._build_wastes_box()
        layout.addWidget(self.wastes_box)
        self.catalog_label = Label('', role='caption', word_wrap=True)  # 平时藏着, 见 _set_status
        self.catalog_label.setVisible(False)
        layout.addWidget(self.catalog_label)
        self.plan_table = QTableWidget(0, len(PLAN_COLUMNS))
        self.plan_table.setHorizontalHeaderLabels(list(PLAN_COLUMNS))
        self.plan_table.verticalHeader().setVisible(False)
        self.plan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.plan_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.plan_table.setIconSize(QSize(TEAM_HEAD_SIZE * 3 + TEAM_HEAD_GAP * 2, TEAM_HEAD_SIZE))
        self.plan_table.setWordWrap(False)
        self.plan_table.setItemDelegate(CellWidgetDelegate(self.plan_table))
        header = self.plan_table.horizontalHeader()
        for column in range(HINT_COLUMN):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(HINT_COLUMN, QHeaderView.ResizeMode.Stretch)
        self.plan_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.plan_table.horizontalScrollBar().rangeChanged.connect(self._fit_plan_table)
        layout.addWidget(self.plan_table)
        bottom = QHBoxLayout()
        self.add_team_buttons = {}  # 只有矩阵有: 稳态、奇点各一个
        for sub, text in ((MATRIX_STABLE, '稳态加一队'), (MATRIX_SINGULARITY, '奇点加一队')):
            button = Button(text, icon='plus')
            button.setToolTip(f'{MATRIX_LABELS[sub]}最后一队后面加一队; 删队在「队伍」那格点开')
            button.clicked.connect(lambda _checked=False, sub=sub: self._add_matrix_team(sub))
            bottom.addWidget(button)
            self.add_team_buttons[sub] = button
        self.excluded_button = Button('看不能用的轴', icon='chevron-down')
        self.excluded_button.clicked.connect(self._toggle_excluded)
        bottom.addWidget(self.excluded_button)
        self.auto_button = Button('全部改回自动', icon='reset')
        self.auto_button.setToolTip('清掉这个玩法里自己挑的人、轴(矩阵加的队、海墟挑的信物也去掉), 全部交回自动排')
        self.auto_button.clicked.connect(self._clear_manual)
        bottom.addWidget(self.auto_button)
        bottom.addStretch(1)
        layout.addLayout(bottom)
        self.excluded_table = QTableWidget(0, 4)
        self.excluded_table.setHorizontalHeaderLabels(['队伍', '轴', '作者', '为什么不用'])
        self.excluded_table.verticalHeader().setVisible(False)
        self.excluded_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.excluded_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        excluded_header = self.excluded_table.horizontalHeader()
        for column in range(3):
            excluded_header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        excluded_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.excluded_table.setMinimumHeight(220)
        self.excluded_table.setVisible(False)
        layout.addWidget(self.excluded_table)
        return box

    @staticmethod
    def _check_row(row):
        """在一行控件后面接一组并排的勾选框, 往返回的布局里加。"""
        checks = QHBoxLayout()
        checks.setSpacing(CHECK_GAP)
        row.addSpacing(8)
        row.addLayout(checks)
        return checks

    def _build_tower_box(self):
        """深塔才有: 残响、回音之塔复写到第几层, 复写的层上期是谁打的(那些人这期照样扣疲劳)。"""
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.addWidget(QLabel('复写'))
        self.copy_combo = ComboBox([COPY_LABELS[choice] for choice in COPY_CHOICES])
        copy_value = self.options.get('tower_copy', COPY_TO_3)
        self.copy_combo.setCurrentIndex(COPY_CHOICES.index(copy_value) if copy_value in COPY_CHOICES else 0)
        self.copy_combo.setToolTip('上期结算时印记够 30、残响和回音之塔 1~3 层都满印记的话, 新一期这两座塔的 1~3 层自动复写'
                                   '(只够 24 印记时复写 1~2 层)。\n没打过或者想全部重打选最后一项')
        self.copy_combo.currentIndexChanged.connect(self._on_copy_changed)
        row.addWidget(self.copy_combo)
        self.per_floor_check = QCheckBox('每层的队不一样')
        self.per_floor_check.setToolTip('复写的几层上期用的不是同一支队时勾上, 每层分别填')
        self.per_floor_check.setChecked(bool(self.options.get('copy_per_floor', False)))
        self.per_floor_check.toggled.connect(self._on_copy_changed)
        row.addWidget(self.per_floor_check)
        row.addStretch(1)
        layout.addLayout(row)
        for tower in COPY_TOWERS:
            self._add_copy_picker(layout, box, tower, None, '')
            for floor in COPY_FLOORS:
                self._add_copy_picker(layout, box, tower, floor, f'{TOWER_LABELS[tower]} {floor} 层复写的队')
        return box

    def _build_wastes_box(self):
        """海墟才有: 打哪几层(禁忌海域 1~6、再生海域 7~11、无尽湍渊), 勾了的才排队、才打。"""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CHECK_GAP)
        row.addWidget(QLabel('打哪几层'))
        self.level_checks = {}
        for level in WASTES_ALL_LEVELS:
            if level in (7, WASTES_ENDLESS):
                row.addSpacing(12)
            check = QCheckBox('无尽湍渊' if level == WASTES_ENDLESS else str(level))
            check.setToolTip(WASTES_LEVEL_TIPS.get(level, '再生海域'))
            check.toggled.connect(self._on_levels_changed)
            row.addWidget(check)
            self.level_checks[level] = check
        row.addStretch(1)
        return box

    def _on_stable_changed(self, checked):
        self.options['matrix_stable'] = bool(checked)
        self._update_mode_view()
        self._replan()

    def _visible_slot(self, slot):
        """这格在配队表里有没有: 不打稳态协议时稳态那几格没有(挑的人留着, 「全部改回自动」不数也不清)。"""
        return matrix_stable(self.options) or not slot.startswith(slot_id((MODE_MATRIX, MATRIX_STABLE, '')))

    def _add_copy_picker(self, layout, parent, tower, floor, label):
        picker = MemberPicker(label, parent)
        picker.changed.connect(lambda: self._on_copy_team_changed(tower, floor))
        self.copy_pickers[(tower, floor)] = picker
        layout.addWidget(picker)

    def _current_mode(self):
        mode = self.mode_tabs.current_key()
        return mode if mode in MODES else MODE_TOWER

    def _tower_copy(self):
        index = self.copy_combo.currentIndex()
        return COPY_CHOICES[index] if 0 <= index < len(COPY_CHOICES) else COPY_NONE

    def _stored_copy_teams(self):
        """{塔: {'1': [类名或 None ×3], …}} 的拷贝(按框的位置存); 改完整个赋回 options 才会存盘(Config 只认换了值)。"""
        return stored_copy_teams(self.options)

    @staticmethod
    def _tower_slots(teams, tower):
        return tower_slots(teams, tower)

    def _copy_teams_for_plan(self):
        return copy_teams_for_plan(self.options, per_floor=self.per_floor_check.isChecked())

    def _member_choices(self):
        """复写的层上期是谁打的: 用人里勾的人。"""
        ratio = screen_ratio(self)
        rank = release_rank()
        names = sorted(self._roster().owned_classes(), key=lambda name: (-rank.get(name, 0), name))
        return [(name, zh_name(name), QIcon(head_pixmap(name, MEMBER_ICON_SIZE, ratio))) for name in names]

    def _refresh_copy_pickers(self):
        if not self.copy_pickers:
            return
        choices = self._member_choices()
        teams = self._stored_copy_teams()
        for (tower, floor), picker in self.copy_pickers.items():
            slots = self._tower_slots(teams, tower) if floor is None else tuple(teams[tower][str(floor)])
            picker.set_choices(choices, slots)

    def _update_tower_box(self):
        self.tower_box.setVisible(self._current_mode() == MODE_TOWER)
        depth = self._tower_copy()
        copying = depth != COPY_NONE
        per_floor = self.per_floor_check.isChecked()
        self.per_floor_check.setVisible(copying)
        for (tower, floor), picker in self.copy_pickers.items():
            if floor is None:
                picker.label.setText(f'{TOWER_LABELS[tower]} 1~{depth} 层复写的队')
                picker.setVisible(copying and not per_floor)
            else:
                picker.setVisible(copying and per_floor and floor <= depth)

    def _on_copy_changed(self, *_args):
        self.options['tower_copy'] = self._tower_copy()
        self.options['copy_per_floor'] = self.per_floor_check.isChecked()
        self._update_tower_box()
        self._replan()

    def _on_copy_team_changed(self, tower, floor):
        teams = self._stored_copy_teams()
        slots = list(self.copy_pickers[(tower, floor)].slots())
        for number in (COPY_FLOORS if floor is None else (floor,)):
            teams[tower][str(number)] = list(slots)
        self.options['copy_teams'] = teams
        # 别的行(不分层那行 / 分层的几行)跟着同步; 等这个下拉的信号走完再重建, 不在它自己的信号里清空它
        QTimer.singleShot(0, self._refresh_copy_pickers)
        self._replan()

    def _plan_options(self):
        """排配队用的选项(和打本任务用的 settings.plan_options 一样, 按这个本的打法改过, 见 settings.for_style)。"""
        mode = self._current_mode()
        gold, resist, features, monsters = self._wastes_cache() if mode == MODE_WASTES else ((), {}, {}, {})
        effects = self._tower_effects() if mode == MODE_TOWER else {}
        plan = PlanOptions(allow_advanced=self.advanced_check.isChecked(),
                           allow_generic=self.generic_check.isChecked(),
                           tower_copy=self._tower_copy(),
                           copy_teams=self._copy_teams_for_plan(),
                           manual=self._manual_picks(),
                           teams=self._manual_teams(),
                           matrix_teams=self._matrix_counts(),
                           matrix_stable=matrix_stable(self.options),
                           wastes_levels=wastes_level_picks(self.options),
                           wastes_tokens=wastes_token_picks(self.options),
                           wastes_gold=tuple(gold),
                           wastes_resist=resist,
                           wastes_features=features,
                           wastes_monsters=monsters,
                           tower_effects=effects)
        return for_style(plan, is_auto(self.options, mode))

    def _tower_effects(self):
        """深塔每层的怪和深境干扰: 自动深塔开打前读到存下的, 第一次用时读(打完、再打开这页清掉重读)。"""
        if self.tower_cache is None:
            self.tower_cache = load_effects()
        return self.tower_cache

    def _wastes_cache(self):
        """(本期金色信物, 每格怪的抗性, 海域特性, 放大镜里的怪): 自动海墟打本时读到存下的, 第一次用时读(打完、再打开这页
        清掉重读)。"""
        if self.wastes_cache is None:
            self.wastes_cache = (load_gold(), load_resist(), load_features(), load_monsters())
        return self.wastes_cache

    def _manual_picks(self):
        """自己指定的 {位置: 轴} 的拷贝; 改完整个赋回 options 才会存盘(Config 只认换了值)。"""
        return manual_picks(self.options)

    def _manual_teams(self):
        """自己挑的 {位置: 三个人(team_value)} 的拷贝; 改完整个赋回 options 才会存盘。"""
        return manual_teams(self.options)

    def _row_for(self, key):
        return next((row for row in self.plan.rows if row.key == key), None) if self.plan is not None else None

    def _on_team_chosen(self, key, value):
        """选人面板: '' = 交回自动(连这格指定的轴一起清掉); 别的是挑的三个人(planner.team_value)。
        换了人以后原来指定的轴不是这队的就清掉; 「原代码」留着(新的这队照样内置代码打)。"""
        slot = slot_id(key)
        teams, manual = self._manual_teams(), self._manual_picks()
        team = parse_team_value(value) if value else None
        if team is not None:
            teams[slot] = value
            axis = manual.get(slot)
            if axis and axis != NATIVE_PICK and not axis_fits_team(axis, *team):
                manual.pop(slot)
        else:
            teams.pop(slot, None)
            manual.pop(slot, None)
        self.options['manual_teams'] = teams
        self.options['manual_picks'] = manual
        # 重排会把整张表连这一格一起重建, 等面板的信号走完再排
        QTimer.singleShot(0, self._replan)

    def _on_pick_chosen(self, key, value):
        """选轴面板选了一行: '' = 这队交回自动挑轴, NATIVE_PICK = 原代码, 别的是轴 id。
        面板里列的是这一格现在这队的轴: 这格还没挑过人的, 把现在这队记成挑了的(交回自动时这格本来就是自动的除外)。"""
        slot = slot_id(key)
        manual = self._manual_picks()
        had_pick = slot in manual
        if value:
            manual[slot] = value
        else:
            manual.pop(slot, None)
        teams = self._manual_teams()
        row = self._row_for(key)
        if (value or had_pick) and slot not in teams and isinstance(row, TeamPick):
            teams[slot] = team_value(row.entry.members, row.entry.rover_form)
            self.options['manual_teams'] = teams
        self.options['manual_picks'] = manual
        QTimer.singleShot(0, self._replan)

    def _clear_manual(self):
        """「全部改回自动」: 只清这个玩法里挑的人和指定的轴; 矩阵的队数也回到默认(稳态 3 队、奇点能凑几队凑几队)。
        不打稳态协议时表里没有的稳态那几格不清(再勾上「打稳态协议」照旧)。"""
        mode = self._current_mode()
        prefix = f'{mode}|'

        def kept(slot):
            return not slot.startswith(prefix) or not self._visible_slot(slot)

        self.options['manual_picks'] = {slot: axis for slot, axis in self._manual_picks().items() if kept(slot)}
        self.options['manual_teams'] = {slot: team for slot, team in self._manual_teams().items() if kept(slot)}
        if mode == MODE_MATRIX:
            self.options['matrix_teams'] = {} if matrix_stable(self.options) else {
                sub: count for sub, count in self._matrix_counts().items() if sub == MATRIX_STABLE}
        if mode == MODE_WASTES:
            self.options['wastes_tokens'] = {}
        self._replan()

    def _matrix_counts(self):
        """矩阵加过、删过队的子模式排几队 {子模式: 队数}(拷贝)。"""
        return matrix_team_counts(self.options.get('matrix_teams'))

    def _matrix_rows(self, sub):
        """配队表里这个子模式现在有几队。"""
        if self.plan is None or self.plan.mode != MODE_MATRIX:
            return 0
        return sum(1 for row in self.plan.rows if row.key[1] == sub)

    def _add_matrix_team(self, sub):
        """「稳态加一队」「奇点加一队」: 这个子模式最后一队后面加一队(能自动排的自动排上, 排不上的空着等挑人)。"""
        if self.plan is None or self.plan.mode != MODE_MATRIX:
            return
        counts = self._matrix_counts()
        counts[sub] = min(MATRIX_MAX_TEAMS, self._matrix_rows(sub) + 1)
        self.options['matrix_teams'] = counts
        self._replan()

    def _on_team_removed(self, key):
        """选人面板「删掉这队」: 这个子模式少一队, 后面几队挑的人、指定的轴往前挪一格。"""
        _mode, sub, number = key
        rows = self._matrix_rows(sub)
        if rows <= 1:
            return
        prefix = slot_id((MODE_MATRIX, sub, ''))

        def shifted(picks):
            result = {}
            for slot, value in picks.items():
                index = int(slot[len(prefix):]) if slot.startswith(prefix) and slot[len(prefix):].isdigit() else None
                if index == number:
                    continue
                result[f'{prefix}{index - 1}' if index is not None and index > number else slot] = value
            return result

        self.options['manual_teams'] = shifted(self._manual_teams())
        self.options['manual_picks'] = shifted(self._manual_picks())
        counts = self._matrix_counts()
        counts[sub] = rows - 1
        self.options['matrix_teams'] = counts
        QTimer.singleShot(0, self._replan)

    def _on_options_changed(self, *_args):
        """两个开关改的是当前这个本的。"""
        mode = self._current_mode()
        stored = with_mode_option(self.options, mode, 'allow_advanced', self.advanced_check.isChecked())
        stored[mode]['allow_generic'] = self.generic_check.isChecked()
        self.options['mode_options'] = stored
        self._replan()

    def _sync_mode_options(self):
        """开关照当前这个本存的摆好(没单独存过的照老的共用值)。"""
        mode = self._current_mode()
        for check, key in ((self.advanced_check, 'allow_advanced'), (self.generic_check, 'allow_generic')):
            check.blockSignals(True)
            check.setChecked(mode_option(self.options, mode, key))
            check.blockSignals(False)
        self.style_combo.blockSignals(True)
        self.style_combo.setCurrentText(style_label(mode_style(self.options, mode)))
        self.style_combo.blockSignals(False)
        chosen = set(wastes_level_picks(self.options))
        for level, check in self.level_checks.items():
            check.blockSignals(True)
            check.setChecked(level in chosen)
            check.blockSignals(False)

    def _on_levels_changed(self, *_args):
        self.options['wastes_levels'] = [level for level, check in self.level_checks.items() if check.isChecked()]
        self._replan()

    def _update_mode_view(self):
        """只属于某个本的东西跟着页签显示: 深塔的复写、矩阵打不打稳态和加队、增幅、海墟打哪几层和信物、各本的自动打。"""
        mode = self._current_mode()
        self._update_tower_box()
        self.tower_card.setVisible(mode == MODE_TOWER)
        self.matrix_card.setVisible(mode == MODE_MATRIX)
        self.wastes_card.setVisible(mode == MODE_WASTES)
        self.wastes_box.setVisible(mode == MODE_WASTES)
        self.plan_table.setColumnHidden(BUFF_COLUMN, mode not in BUFF_HEADERS)
        if mode in BUFF_HEADERS:
            self.plan_table.horizontalHeaderItem(BUFF_COLUMN).setText(BUFF_HEADERS[mode])
        stable = matrix_stable(self.options)
        self.stable_check.setVisible(mode == MODE_MATRIX)
        self.matrix_sub_combo.setVisible(stable)  # 不打稳态协议: 只剩奇点扩张, 不用选
        self._update_style_view()

    def _update_style_view(self):
        """跟着打法: 全自动分析不看手选, 藏起「全部改回自动」和矩阵加队; 自动打那张卡的说明、矩阵重打次数跟着换。"""
        mode = self._current_mode()
        auto = is_auto(self.options, mode)
        stable = matrix_stable(self.options)
        for sub, button in self.add_team_buttons.items():
            button.setVisible(mode == MODE_MATRIX and not auto and (stable or sub != MATRIX_STABLE))
        self.auto_button.setVisible(not auto)
        for card_mode, label in ((MODE_TOWER, self.tower_caption), (MODE_MATRIX, self.matrix_caption),
                                 (MODE_WASTES, self.wastes_caption)):
            label.setText(RUN_CAPTIONS[card_mode][mode_style(self.options, card_mode)])
        for widget in self.matrix_retry_widgets:
            widget.setVisible(is_auto(self.options, MODE_MATRIX))

    def _on_style_changed(self, label):
        """打法改的是当前这个本的; 配队表跟着重排(全自动分析不看手选, 深塔按怪的抗性排)。label 是下拉里显示的名字。"""
        mode = self._current_mode()
        style = style_from_label(label)
        if style is None or mode_style(self.options, mode) == style:
            return
        self.options['mode_options'] = with_mode_style(self.options, mode, style)
        self._update_style_view()
        self._replan()

    def _on_mode_changed(self, mode):
        self.options['mode'] = mode
        self._sync_mode_options()
        self._update_mode_view()
        self._replan()

    def show_mode(self, mode):
        """首页右卡点齿轮、目标框跳过来时切到那个本的页签(跟手点页签一样存、重排)。"""
        if mode in MODES and mode != self._current_mode():
            self.mode_tabs.set_current(mode)

    def showEvent(self, event):
        super().showEvent(event)
        if self.catalog is None and not self.catalog_loading:
            self._load_catalog()
        elif not self.catalog_loading and not self.busy and self.catalog_stamp != workshop_cache_stamp():
            # 角色代码页打开工坊时更新了工坊索引缓存: 重读目录, 配队和悬停卡片跟上新索引
            self._load_catalog()
        self._sync_tower_options()
        self._refresh_tower_state()
        self._sync_matrix_options()
        self._refresh_matrix_state()
        self._sync_wastes_options()
        self._refresh_wastes_state()
        if self.wastes_cache is not None:  # 藏着的时候可能打过海墟: 读到的金色信物、抗性重读
            self.wastes_cache = None
            if self._current_mode() == MODE_WASTES:
                self._replan()
        if self.tower_cache is not None:  # 藏着的时候可能打过深塔: 读到的怪和干扰重读
            self.tower_cache = None
            if self._current_mode() == MODE_TOWER:
                self._replan()
        self.tower_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.tower_timer.stop()

    def _run_in_background(self, work, done):
        def runner():
            try:
                result, error = work(), None
            except Exception as e:  # noqa: BLE001 交回界面线程显示
                result, error = None, e
            self.background_done.emit(done, result, error)

        threading.Thread(target=runner, name='endgame_tab', daemon=True).start()

    def _load_catalog(self):
        self.catalog_loading = True
        # 建之前记: 建的时候缓存又被更新的话, 下次回到这页还会再读一次
        self.catalog_stamp = workshop_cache_stamp()
        self._set_status('正在读轴目录…')

        def done(result, error):
            self.catalog_loading = False
            if error is not None:
                logger.error('endgame: build catalog failed', error)
                self._set_status(f'读轴目录出错: {error}')
                return
            self.catalog = result
            self._replan()

        self._run_in_background(build_catalog, done)

    def _set_status(self, text):
        """配队表上面那行: 只在读目录、拉索引、下载、出错、还没拉过工坊索引时有字, 平时藏起来。"""
        self.catalog_label.setText(text)
        self.catalog_label.setVisible(bool(text))

    @staticmethod
    def _catalog_summary():
        return '' if load_cached_workshop_codes() else '还没拉过工坊索引, 点「刷新工坊索引」'

    def _replan(self):
        if self.catalog is None:
            return
        try:
            mode, roster, options = self._current_mode(), self._roster(), self._plan_options()
            self.plan = plan_mode(mode, self.catalog, roster, options)
            self.suggested = suggested_picks(mode, self.catalog, roster, options, self.plan)
        except Exception as e:  # noqa: BLE001 配队出错只影响这页显示
            logger.error('endgame: plan failed', e)
            self._set_status(f'配队出错: {e}')
            return
        self._set_status(self._catalog_summary())
        self._show_plan(self.plan)

    def _show_plan(self, plan):
        table = self.plan_table
        ratio = screen_ratio(self)
        self.axis_picker.close_popover()  # 两个面板都挂在表里的格子上, 格子马上要删了
        self.team_picker.close_popover()
        self._buff_titles = {}  # 增幅回路卡名(打本时读到的), 每次重建表重读
        table.setRowCount(0)  # 连上次的下拉格子一起清掉, 整张表重建
        table.setRowCount(len(plan.rows))
        for row, item in enumerate(plan.rows):
            if isinstance(item, CopiedRow):
                self._show_copied_row(table, row, item, ratio)
                continue
            notes = self._row_notes(plan, item) if isinstance(item, TeamPick) else [item.reason]
            issues = item.issues if isinstance(item, TeamPick) else ()
            values = {SLOT_COLUMN: self._slot_text(item), HINT_COLUMN: ';  '.join(notes)}
            for column in range(len(PLAN_COLUMNS)):
                if column == SUGGEST_COLUMN:
                    table.setItem(row, column, self._suggest_item(item, ratio))
                    continue
                cell = QTableWidgetItem(values.get(column, ''))
                if column == SLOT_COLUMN:
                    effect = self._tower_effects().get(slot_id(item.key)) if plan.mode == MODE_TOWER else None
                    cell.setToolTip('\n'.join(list(issues) + ([effect.summary()] if effect is not None else [])))
                    if issues:
                        cell.setIcon(issue_icon(ratio))
                if column == HINT_COLUMN and notes:
                    cell.setToolTip('\n'.join(notes))
                    if issues:
                        cell.setForeground(WARN)
                table.setItem(row, column, cell)
            table.setCellWidget(row, TEAM_COLUMN, self._team_combo(item, ratio))
            table.setCellWidget(row, AXIS_COLUMN, self._pick_combo(item))
            if isinstance(item, TeamPick) and item.key[0] == MODE_MATRIX:
                table.setCellWidget(row, BUFF_COLUMN, self._buff_combo(item))
            elif isinstance(item, TeamPick) and item.key[0] == MODE_WASTES:
                table.setCellWidget(row, BUFF_COLUMN, self._token_combo(item))
        table.resizeRowsToContents()
        self._fit_plan_table()
        prefix = f'{plan.mode}|'
        manual = list(self._manual_picks()) + list(self._manual_teams()) + list(wastes_token_picks(self.options))
        manual_count = len({slot for slot in manual if slot.startswith(prefix) and self._visible_slot(slot)})
        counts = [sub for sub in self._matrix_counts() if matrix_stable(self.options) or sub != MATRIX_STABLE]
        self.auto_button.setText(f'全部改回自动({manual_count})' if manual_count else '全部改回自动')
        self.auto_button.setEnabled(bool(manual_count) or (plan.mode == MODE_MATRIX and bool(counts)))
        self.excluded_button.setText(f'看不能用的轴({len(plan.excluded)})' if not self.excluded_table.isVisible()
                                     else f'收起不能用的轴({len(plan.excluded)})')
        excluded = self.excluded_table
        excluded.setRowCount(len(plan.excluded))
        for row, candidate in enumerate(plan.excluded):
            entry = candidate.entry
            values = (team_zh(entry.members, entry.rover_form), entry.title, entry.author, candidate.excluded)
            for column, value in enumerate(values):
                excluded.setItem(row, column, QTableWidgetItem(value))
        download = [entry for entry in plan.entries_in_use() if code_status(entry) == CODE_DOWNLOAD]
        self.download_button.setText(f'下载要用的轴({len(download)})' if download else '要用的轴本地都有')
        self.download_button.setEnabled(bool(download) and not self.busy)

    def _fit_plan_table(self, *_args):
        """配队表有几行就多高, 整页一起滚, 表里不另外上下滚; 窗口窄到要左右滚时给滚动条留出高度。"""
        table = self.plan_table
        height = (table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
                  + sum(table.rowHeight(row) for row in range(table.rowCount())))
        bar = table.horizontalScrollBar()
        if bar.maximum() > bar.minimum():
            height += bar.sizeHint().height()
        table.setFixedHeight(height)

    def _chains(self, members, rover_form=None):
        """按号位的命座, 如 '2·0·?链'(? = 没填)。"""
        values = (self.book.chain(name, rover_form) for name in members)
        return '·'.join('?' if chain is None else str(chain) for chain in values) + '链'

    def _chain_tip(self, members, rover_form=None, label='命座'):
        parts = []
        for name in members:
            chain = self.book.chain(name, rover_form)
            parts.append(f'{member_zh(name, rover_form)} ' + ('没填命座' if chain is None else f'{chain}链'))
        return f'{label}: ' + '、'.join(parts)

    def _slot_text(self, item):
        """位置那格: 选了「原代码」的标「(原代码)」, 挑了人或指定了轴的标「(手选)」。全自动分析不看手选, 都不标。"""
        if is_auto(self.options, self._current_mode()):
            return item.slot
        slot = slot_id(item.key)
        if self._manual_picks().get(slot) == NATIVE_PICK:
            return f'{item.slot} (原代码)'
        if (isinstance(item, TeamPick) and item.manual) or slot in self._manual_teams():
            return f'{item.slot} (手选)'
        return item.slot

    def _row_notes(self, plan, item):
        """提示那格: 有问题的(疲劳不够、重人、指定的没了)在前, 再是扣多少疲劳、要注意的、提示。"""
        entry = item.entry
        notes = list(item.issues)
        if item.cost:
            notes.append(f'每人扣 {item.cost} 点疲劳')
        notes += list(item.warnings) + list(item.all_hints)
        suggested = self.suggested.get(item.key)
        slot = slot_id(item.key)
        own_pick = slot in self._manual_picks() or slot in self._manual_teams()  # 这格自己选过(含「原代码」)
        if not own_pick and suggested is not None \
                and not same_team(suggested.entry, entry.members, entry.rover_form):
            notes.append('别的格子手选了, 这格跟着换了')
        if item.manual and not entry.runs_custom_code:
            unusable = sum(1 for candidate in plan.excluded
                           if same_team(candidate.entry, entry.members, entry.rover_form))
            if unusable:
                notes.append(f'这队有 {unusable} 份轴用不了(看「不能用的轴」)')
        return notes

    def _suggest_item(self, item, ratio):
        """「建议」那格: 这格实际要上的队, 只画头像, 和「队伍」那格一致(用户 12-09: 手选换了队这格也要跟着换);
        悬停看是谁、用哪份轴, 和程序自己排的(不算任何手选)不一样时把程序排的也写上。"""
        if not isinstance(item, TeamPick):
            return QTableWidgetItem('—')
        entry = item.entry
        cell = QTableWidgetItem('')
        cell.setIcon(team_icon(item.order, entry.rover_form, ratio))
        cell.setData(VALUE_ROLE, team_value(entry.members, entry.rover_form))
        tip = [team_zh(item.order, entry.rover_form, entry.play_modes), f'{axis_text(entry)} · {kind_text(entry)}']
        suggested = self.suggested.get(item.key)
        if suggested is not None and not same_team(suggested.entry, entry.members, entry.rover_form):
            own = suggested.entry
            tip.append(f'不算手选的话程序排: {team_zh(suggested.order, own.rover_form, own.play_modes)}')
        cell.setToolTip('\n'.join(tip))
        return cell

    def _team_combo(self, item, ratio):
        """「队伍」那格: 这格上的三个人(按号位); 点开是选人面板, 挑了马上重排。"""
        combo = PickCombo(lambda box, row=item: self._open_team_picker(box, row))
        combo.setIconSize(QSize(TEAM_CELL_HEAD * 3 + TEAM_HEAD_GAP * 2, TEAM_CELL_HEAD))
        if isinstance(item, TeamPick):
            entry = item.entry
            combo.addItem(team_icon(item.order, entry.rover_form, ratio, TEAM_CELL_HEAD),
                          team_zh(item.order, entry.rover_form, entry.play_modes))
            combo.setToolTip(self._chain_tip(item.order, entry.rover_form) + '\n点开换人')
        else:
            combo.addItem('挑人')
            combo.setToolTip('这格没排上队, 点开自己挑三个人')
        return combo

    def _manual_blocked(self):
        """全自动分析不看手选: 点了要挑的格子只提示一下。"""
        if not is_auto(self.options, self._current_mode()):
            return False
        show_toast(self.window(), '全自动分析不看手选的, 要自己挑先把打法换回「按配队表」', title='没改')
        return True

    def _open_team_picker(self, anchor, item=None, key=None, label=None):
        """打开选人面板: item = 配队表的一行(也可以不给行, 给 key 和 label)。"""
        plan = self.plan
        if plan is None or self._manual_blocked():
            return
        if item is not None:
            key, label = item.key, item.slot
        current = []
        if isinstance(item, TeamPick):
            current = [member_unit(name, item.entry.rover_form) for name in item.order]
        slot = slot_id(key)
        picked = slot in self._manual_picks() or slot in self._manual_teams()
        deletable = key[0] == MODE_MATRIX and self._matrix_rows(key[1]) > 1
        self.team_picker.open_for(anchor, key, label, self._team_units(), current, self._team_choices(plan),
                                  self._used_elsewhere(plan, key), self._unit_tip, picked, deletable,
                                  screen_ratio(self))

    def _team_units(self):
        """选人面板里能挑的人: 用人里勾的人, 漂泊者按形态分开; 顺序和「用人」那里一样(漂泊者在前, 新角色在前)。"""
        roster = self._roster()
        rank = release_rank()
        infos = all_characters()
        names = sorted((name for name in roster.owned_classes() if name != ROVER and name in infos),
                       key=lambda name: (-rank.get(name, 0), name))
        return [(ROVER, form) for form in roster.owned_rover_forms()] + [(name, None) for name in names]

    def _unit_tip(self, unit):
        name, form = unit
        chain = self.book.chain(name, form)
        return f'{member_zh(name, form)} · ' + ('没填命座' if chain is None else f'{chain}链')

    def _used_elsewhere(self, plan, key):
        """同一批位置里别的格子用了的人 {类名: 哪一格}: 矩阵稳态、奇点各算各的(奶位有两点疲劳, 用满两次才标),
        海墟每层的上下半; 深塔按疲劳能重复上, 不标。"""
        if key[0] == MODE_TOWER:
            return {}
        group = key[:2]
        used, uses = {}, Counter()
        for row in plan.picks:
            if row.key != key and row.key[:len(group)] == group:
                for name in row.entry.members:
                    used.setdefault(name, row.slot)
                    uses[name] += 1
        if key[0] == MODE_MATRIX:
            return {name: slot for name, slot in used.items() if uses[name] >= matrix_stamina(name)}
        return used

    def _team_choices(self, plan):
        """选人面板下面「现成的队」: 有轴的队和内置标准队, 每队一行, 分高的在前; 同一次配队算一次。"""
        if self._team_rows[0] is plan:
            return self._team_rows[1]
        groups = {}
        for candidate in plan.choices:
            entry = candidate.entry
            if entry.runs_custom_code or entry.kind == KIND_NATIVE:
                groups.setdefault((tuple(entry.members), entry.rover_form), []).append(candidate)
        rows = []
        for (members, form), group in groups.items():
            if ROVER in members and form is None:  # 认不出漂泊者形态的存不了「用谁」
                continue
            best = group[0]
            entry = best.entry
            axes = sum(1 for candidate in group if candidate.entry.runs_custom_code)
            detail = axis_text(entry) + (f'  · 共 {axes} 份轴' if axes > 1 else '')
            rows.append(TeamChoice(value=team_value(members, form), order=best.order, rover_form=form,
                                   units=frozenset(member_unit(name, form) for name in members),
                                   title=f'{team_zh(best.order, form, entry.play_modes)}  {self._chains(best.order, form)}',
                                   detail=detail, tag=entry.kind_label, tip=self._choice_tip(best)))
        self._team_rows = (plan, rows)
        return rows

    def _team_axes(self, entry):
        """这队(同样三个人、同一个漂泊者形态)能用的轴, 分高的在前; 只算跑自定义代码的(内置代码收进「原代码」)。"""
        plan = self.plan
        if plan is None:
            return []
        if self._axis_groups[0] is not plan:
            groups = {}
            for candidate in plan.choices:
                axis = candidate.entry
                if axis.runs_custom_code:
                    form = axis.rover_form if ROVER in axis.members else None
                    groups.setdefault((tuple(axis.members), form), []).append(candidate)
            self._axis_groups = (plan, groups)
        form = entry.rover_form if ROVER in entry.members else None
        return self._axis_groups[1].get((tuple(entry.members), form), [])

    def _pick_choice(self, candidate):
        entry = candidate.entry
        form = entry.rover_form
        team = team_zh(candidate.order, form, entry.play_modes)
        chains = self._chains(candidate.order, form)
        if entry.runs_custom_code:
            byline = ' '.join(part for part in (entry.author, entry.version) if part)
            title = f'{entry.title}  ({byline})' if byline else entry.title
            newer = ('这个包有更新的版本, 自动排不挑它',) if candidate.superseded else ()
            detail = '  ·  '.join((f'{team}  {chains}',) + candidate.warnings + newer)
            tag = f'{entry.kind_label} · {code_status_label(entry)}'
        else:
            title = f'{team}  {chains}'
            detail = '  ·  '.join((axis_text(entry),) + candidate.warnings)
            tag = entry.kind_label
        words = [entry.title, entry.author, entry.version, team, axis_text(entry), entry.kind_label, entry.source_label,
                 code_status_label(entry)]
        words += [member_zh(name, form) for name in entry.members] + [zh_name(name) for name in entry.members]
        words += list(entry.members)
        return PickChoice(value=axis_id(entry), title=title, detail=detail, tag=tag, tip=self._choice_tip(candidate),
                          order=candidate.order, rover_form=form, team=(entry.team_key, form),
                          units=frozenset(member_unit(name, form) for name in entry.members), kind=entry.kind,
                          local=code_status(entry) in (CODE_LIVE, CODE_VARIANT), search=' '.join(words).casefold())

    def _choice_tip(self, candidate):
        entry = candidate.entry
        if entry.runs_custom_code and entry.details is not None:
            return self._details_tip(candidate)
        lines = [entry.title if entry.runs_custom_code else axis_text(entry)]
        byline = ' '.join(part for part in (entry.author, entry.version) if part)
        if byline and entry.runs_custom_code:
            lines.append(byline)
        lines.append(f'{kind_text(entry)} · {code_status_label(entry)}')
        lines.append(self._chain_tip(candidate.order, entry.rover_form))
        lines += list(candidate.warnings) + list(candidate.hints)
        description = entry.description.strip() if entry.runs_custom_code else ''
        if description:
            lines.append(description[:300] + ('…' if len(description) > 300 else ''))
        return '\n'.join(lines)

    def _details_tip(self, candidate):
        """带配置的轴: 跟工坊列表一样的卡片(头像、号位、样本链数、共效、武器、场景、说明), 下面是这页自己的几行。
        卡片里的链数是作者的样本, 下面「你的命座」是角色库里填的, 分开写免得看混。"""
        # 角色代码页在函数里引用本页(头像), 这边也到用时再引, 两个模块谁先加载都行
        from src.gui.CharacterCodeTab import details_card_text
        entry = candidate.entry
        byline = ' '.join(part for part in (entry.author, entry.version) if part)
        lines = [' · '.join(part for part in (byline, kind_text(entry), code_status_label(entry)) if part),
                 self._chain_tip(candidate.order, entry.rover_form, '你的命座')]
        lines += list(candidate.warnings) + list(candidate.hints)
        extra = '<br>'.join(html.escape(line).replace('\n', '<br>') for line in lines if line)
        return details_card_text(entry.details, notes_limit=300) + f"<p style='margin:8px 0 0 0;'>{extra}</p>"

    def _buff_combo(self, item):
        """矩阵「增幅」那格: 这队选哪张增幅回路, 按队里的人存(哪队打第几队是打的时候当场挑的)。
        卡名是自动矩阵在增幅回路页读到的, 还没读过就只写第几个; 选的时候知道卡名就存卡名, 换期以后对不上的打的时候用默认。"""
        sub = item.key[1]
        if sub not in self._buff_titles:
            self._buff_titles[sub] = load_titles(sub)
        titles = self._buff_titles[sub]
        key = team_key(sub, item.candidate.members, item.entry.rover_form)
        combo = ComboBox()
        combo.addItem('默认', None)
        for position in range(1, BUFF_COUNT + 1):
            title = titles[position - 1] if position <= len(titles) else ''
            combo.addItem(f'{position} {title}' if title else f'第 {position} 个', title or position)
        stored = stored_choices(self.options).get(key)
        if isinstance(stored, int):
            index = stored
        elif stored:
            index = combo.findData(stored)
            if index < 0:  # 存的卡名这期没有(换期了): 照样列出来, 打的时候用默认
                combo.addItem(f'{stored}(这期没有)', stored)
                index = combo.count() - 1
        else:
            index = 0
        combo.setCurrentIndex(index)
        combo.setToolTip('这队选哪张增幅回路; 默认: 全自动分析按模态和伤害构成挑, 按配队表用「自动矩阵」里设的第几个')
        combo.currentIndexChanged.connect(lambda _index: self._on_buff_changed(key, combo.currentData()))
        return combo

    def _on_buff_changed(self, key, value):
        self.options['matrix_buffs'] = with_choice(self.options, key, value)

    def _token_combo(self, item):
        """海墟「信物」那格: 这队带哪个。「自动 · X」= 配队时挑的(按这队的伤害构成, 难的层先挑, 金色、紫色每个 2 次);
        名字照游戏里的全名, 金色是这期的名字(还不知道这期是哪三个就不列); 一种颜色一组, 中间隔开。
        选了的存名字, 次数先留给它; 存的这期没有了: 照样列出来, 打的时候按自动挑。"""
        slot = slot_id(item.key)
        combo = ComboBox()
        auto = item.token.name if item.token is not None else '不换'
        combo.addItem(f'自动 · {auto}', TOKEN_AUTO)
        tier = None
        tokens = token_catalog(self._wastes_cache()[0])
        for token in tokens:
            if token.tier == TOKEN_GOLD and not token.title:
                continue
            if token.tier != tier:
                combo.insertSeparator(combo.count())
                tier = token.tier
            combo.addItem(token.name, token.name)
            combo.setItemData(combo.count() - 1, token_tip(token), Qt.ItemDataRole.ToolTipRole)
        stored = wastes_token_picks(self.options).get(slot, TOKEN_AUTO)
        index = combo.findData(stored) if stored else 0
        if index < 0:  # 以前按位置存的金色(「黄金信物2」)、OCR 那样的半截名字: 按名字对
            found = find_token(stored, tokens)
            index = combo.findData(found.name) if found is not None else -1  # 这期还不知道名字的金色没列, 找不到
        if index < 0:
            combo.addItem(f'{pick_label(stored)}(这期没有)', stored)
            index = combo.count() - 1
        combo.setCurrentIndex(index)
        tip = [token_tip(item.token)] if item.token is not None else []
        combo.setToolTip('\n'.join(tip + ['金色、紫色一期每个只能用 2 次, 自动挑的时候难的层先用']))
        combo.currentIndexChanged.connect(lambda _index: self._on_token_changed(slot, combo.currentData()))
        combo.setEnabled(not is_auto(self.options, MODE_WASTES))  # 全自动分析: 信物也交给程序挑
        return combo

    def _on_token_changed(self, slot, value):
        picks = wastes_token_picks(self.options)
        if value:
            picks[slot] = value
        else:
            picks.pop(slot, None)
        self.options['wastes_tokens'] = picks
        # 别的层的次数跟着变, 整张表重排; 等这个下拉的信号走完再重建
        QTimer.singleShot(0, self._replan)

    def _pick_combo(self, item):
        """「用哪份轴」那格: 这队现在用哪份轴(没指定的写「自动」, 这队不止一份的写一共几份); 点开是这队的几份轴,
        选了马上重排。"""
        combo = PickCombo(lambda box, row=item: self._open_axis_picker(box, row))
        combo.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(PICK_COMBO_CHARS)
        stored = self._manual_picks().get(slot_id(item.key))
        if not isinstance(item, TeamPick):
            combo.addItem('原代码 · 没排上队' if stored == NATIVE_PICK else '自动')
            combo.setToolTip('这格没排上队, 先在「队伍」那格挑人')
            return combo
        picked = item.candidate
        if stored == NATIVE_PICK:
            text = '原代码(不用轴)'
        elif stored:
            text = axis_text(picked.entry)
        else:
            text = f'自动 · {axis_text(picked.entry)}'
        combo.addItem(text)
        combo.set_tag(axis_tag(picked.entry, 0 if stored == NATIVE_PICK else len(self._team_axes(picked.entry))))
        combo.setToolTip(self._choice_tip(picked))
        return combo

    def _open_axis_picker(self, combo, item):
        plan = self.plan
        if plan is None or self._manual_blocked():
            return
        picked = item.candidate if isinstance(item, TeamPick) else None
        # 以前存的轴 id 不带标题: 换成排上的那份的 id, 下拉里才勾得上
        stored = current_axis_value(self._manual_picks().get(slot_id(item.key), PICK_AUTO), picked)
        axes = self._team_axes(picked.entry) if picked is not None else []
        upper = item.key[0] == MODE_WASTES and item.key[2] == WASTES_UPPER  # 海墟上半: 「自动」默认内置代码
        if upper:
            auto_detail = '上半默认用内置代码打这队' if picked is not None else '交回自动排: 上半默认挑内置代码的队'
        elif picked is None:
            auto_detail = '交回自动排: 按分数挑, 避开别的格子用掉的人和疲劳'
        elif axes:
            best = next((candidate for candidate in axes if not candidate.superseded), axes[0])  # 自动不挑有新版的
            auto_detail = f'这队自动用的那份(轮椅轴优先): {axis_text(best.entry)}'
        else:
            auto_detail = '这队没有现成的轴, 内置代码打'
        if picked is not None:
            native_detail = '这队不用轴, 内置角色逻辑打'
        else:
            native_detail = '内置角色逻辑打, 这格用谁程序挑, 避开别的格子用掉的人和疲劳' + (
                '(先挑内置标准队, 没有再按定位凑)' if self.generic_check.isChecked() else '(只挑内置标准队)')
        self.axis_picker.open_for(combo, item.key, item.slot, [self._pick_choice(candidate) for candidate in axes],
                                  stored, auto_detail, native_detail, screen_ratio(self))

    @staticmethod
    def _show_copied_row(table, row, item, ratio):
        """复写的层: 灰字, 不用打; 写清楚扣了谁多少疲劳。"""
        team = QTableWidgetItem(team_zh(item.members) if item.members else '没填')
        if item.members:
            team.setIcon(team_icon(item.members, None, ratio))
        fatigue = f'每人扣 {item.cost} 点疲劳' if item.members else ''
        notes = [part for part in (fatigue, item.note) if part]
        values = {SLOT_COLUMN: item.slot, TEAM_COLUMN: team, AXIS_COLUMN: '复写(不用打)', HINT_COLUMN: ';  '.join(notes)}
        for column in range(len(PLAN_COLUMNS)):
            value = values.get(column, '')
            cell = value if isinstance(value, QTableWidgetItem) else QTableWidgetItem(value)
            cell.setForeground(MUTED)
            if column == HINT_COLUMN and notes:
                cell.setToolTip('\n'.join(notes))
            table.setItem(row, column, cell)

    def _toggle_excluded(self):
        visible = not self.excluded_table.isVisible()
        self.excluded_table.setVisible(visible)
        count = len(self.plan.excluded) if self.plan else 0
        self.excluded_button.setText(f'收起不能用的轴({count})' if visible else f'看不能用的轴({count})')
        self.excluded_button.set_icon('chevron-up' if visible else 'chevron-down')

    def _set_busy(self, busy, text=None):
        self.busy = busy
        self.refresh_button.setEnabled(not busy)
        self.download_button.setEnabled(not busy)
        if text:
            self._set_status(text)

    def _refresh_workshop(self):
        if self.busy:
            return
        self._set_busy(True, '正在拉工坊索引…')

        def work():
            count = refresh_workshop_codes()
            return count, build_catalog()

        def done(result, error):
            self._set_busy(False)
            if error is not None:
                show_toast(self.window(), f'工坊连不上: {error}', title='刷新失败', tone='danger')
                self._replan()
                return
            count, self.catalog = result
            self.catalog_stamp = workshop_cache_stamp()
            show_toast(self.window(), f'工坊里有 {count} 份队伍代码', title='刷新好了', tone='success')
            self._replan()

        self._run_in_background(work, done)

    def _download_needed(self):
        if self.busy or self.plan is None:
            return
        needed = [entry for entry in self.plan.entries_in_use() if code_status(entry) == CODE_DOWNLOAD]
        if not needed:
            return
        self._set_busy(True, f'正在下载 {len(needed)} 份轴到存档库…')

        def work():
            results = []
            for entry in needed:
                try:
                    results.append((entry, ensure_local_copy(entry), None))
                except Exception as e:  # noqa: BLE001 一份失败不影响别的
                    results.append((entry, None, e))
            return results, build_catalog()

        def done(result, error):
            self._set_busy(False)
            if error is not None:
                show_toast(self.window(), str(error), title='下载失败', tone='danger')
                self._replan()
                return
            results, self.catalog = result
            self.catalog_stamp = workshop_cache_stamp()
            failed = [f'{entry.title}: {problem}' for entry, _copy, problem in results if problem is not None]
            ok_count = len(results) - len(failed)
            if failed:
                show_toast(self.window(), f'下好 {ok_count} 份, 失败 {len(failed)} 份:\n' + '\n'.join(failed),
                           title='下载', tone='warning', duration=0)
            else:
                show_toast(self.window(), f'下好 {ok_count} 份, 都放在存档库里, 正在生效的队伍代码没动',
                           title='下载好了', tone='success')
            self._replan()

        self._run_in_background(work, done)

    # ---------------- 自动深塔 ----------------

    def _build_tower_run_card(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tower_caption = Label(RUN_CAPTIONS[MODE_TOWER][STYLE_PLAN], role='caption', word_wrap=True)
        layout.addWidget(self.tower_caption)
        row = QHBoxLayout()
        row.addWidget(QLabel('输了重打'))
        self.tower_retry_box = NumberBox(1, 0, 5)
        self.tower_retry_box.setToolTip('一层打输了再打几次, 用完跳过这层')
        self.tower_retry_box.valueChanged.connect(
            lambda value: self._set_tower_option(TowerTask.CONFIG_RETRY, int(value)))
        row.addWidget(self.tower_retry_box)
        row.addWidget(QLabel('次'))
        checks = self._check_row(row)
        self.tower_rehearsal_check = QCheckBox('只编队不开打')
        self.tower_rehearsal_check.setToolTip('只进塔、把每层的队编好就退回, 不点开启挑战, 不花疲劳')
        self.tower_rehearsal_check.toggled.connect(
            lambda value: self._set_tower_option(TowerTask.CONFIG_REHEARSAL, bool(value)))
        checks.addWidget(self.tower_rehearsal_check)
        self.tower_full_check = QCheckBox('满印记的层也打')
        self.tower_full_check.setToolTip('三个印记都拿了的层(和 12/12 的塔)默认跳过; 勾上照样重打')
        self.tower_full_check.toggled.connect(lambda value: self._set_tower_option(TowerTask.CONFIG_FULL, bool(value)))
        checks.addWidget(self.tower_full_check)
        self.tower_shots_check = QCheckBox('存过程截图')
        self.tower_shots_check.setToolTip('每层的编队、结算画面存到 screenshots/tower(认不出的画面总是存)')
        self.tower_shots_check.toggled.connect(
            lambda value: self._set_tower_option(TowerTask.CONFIG_SHOTS, bool(value)))
        checks.addWidget(self.tower_shots_check)
        row.addStretch(1)
        self.tower_button = Button('开始自动深塔', icon='play', variant='primary')
        self.tower_button.clicked.connect(self._toggle_tower)
        row.addWidget(self.tower_button)
        layout.addLayout(row)
        only_row = QHBoxLayout()
        only_row.addWidget(QLabel('只打这些层'))
        self.tower_only_edit = QLineEdit()
        self.tower_only_edit.setPlaceholderText('空 = 配队里的层都打; 例: 深境3, 残响4')
        self.tower_only_edit.editingFinished.connect(
            lambda: self._set_tower_option(TowerTask.CONFIG_ONLY, self.tower_only_edit.text().strip()))
        only_row.addWidget(self.tower_only_edit, 1)
        layout.addLayout(only_row)
        self.tower_status = Label('', role='caption', word_wrap=True)
        layout.addWidget(self.tower_status)
        return box

    def _tower_task(self):
        return self._task_of(TowerTask)

    def _task_of(self, cls):
        executor = self.executor or getattr(og, 'executor', None)
        if executor is None:
            return None
        try:
            return executor.get_task_by_class(cls)
        except Exception:  # noqa: BLE001 没注册/还没建好
            return None

    def _tower_widgets(self):
        return (self.tower_retry_box, self.tower_rehearsal_check, self.tower_full_check, self.tower_shots_check,
                self.tower_only_edit, self.tower_button)

    def _sync_tower_options(self):
        """选项框照任务存的值(configs/TowerTask.json)摆好。"""
        task = self._tower_task()
        ready = task is not None and task.config is not None
        for widget in self._tower_widgets():
            widget.setEnabled(ready)
        if not ready:
            self.tower_status.setText('自动深塔还没准备好, 重启程序再试')
            return
        config = task.config
        widgets = self._tower_widgets()[:-1]
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.tower_retry_box.setValue(int(config.get(TowerTask.CONFIG_RETRY, 1) or 0))
            self.tower_rehearsal_check.setChecked(bool(config.get(TowerTask.CONFIG_REHEARSAL, False)))
            self.tower_full_check.setChecked(bool(config.get(TowerTask.CONFIG_FULL, False)))
            self.tower_shots_check.setChecked(bool(config.get(TowerTask.CONFIG_SHOTS, False)))
            self.tower_only_edit.setText(str(config.get(TowerTask.CONFIG_ONLY, '') or ''))
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def _set_tower_option(self, key, value):
        task = self._tower_task()
        if task is not None and task.config is not None and task.config.get(key) != value:
            task.config[key] = value

    def _toggle_tower(self):
        task = self._tower_task()
        if task is None:
            show_toast(self.window(), '自动深塔还没准备好, 重启程序再试', title='开不了', tone='danger')
            return
        from ok.ui.qt.tasks.tasks_page import start_task, stop_task, task_active
        try:
            if task_active(task):
                stop_task(task)
            else:
                self._set_tower_option(TowerTask.CONFIG_ONLY, self.tower_only_edit.text().strip())
                start_task(task, self)
        except Exception as e:  # noqa: BLE001 显示给用户
            logger.error(f'自动打本: 自动深塔按钮出错 {e}')
            show_toast(self.window(), str(e), title='出错了', tone='danger')
        QTimer.singleShot(200, self._refresh_tower_state)

    def _refresh_tower_state(self):
        task = self._tower_task()
        if task is None:
            return
        from ok.ui.qt.tasks.tasks_page import task_active
        active = task_active(task)
        if self._tower_active and not active:  # 刚打完: 开打前读到的怪和干扰重读, 配队跟着重排
            self.tower_cache = None
            if self._current_mode() == MODE_TOWER:
                self._replan()
        self._tower_active = active
        self.tower_button.setText('停止' if active else '开始自动深塔')
        self.tower_button.set_icon('stop' if active else 'play')
        info = dict(getattr(task, 'info', None) or {})
        lines = [f'{key}: {value}' for key, value in info.items() if value not in (None, '')]
        self.tower_status.setText('\n'.join(lines))

    # ---------------- 自动矩阵 ----------------

    def _build_matrix_run_card(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        self.matrix_caption = Label(RUN_CAPTIONS[MODE_MATRIX][STYLE_PLAN], role='caption', word_wrap=True)
        layout.addWidget(self.matrix_caption)
        row = QHBoxLayout()
        self.matrix_sub_combo = ComboBox(list(MATRIX_SUB_CHOICES))
        self.matrix_sub_combo.currentTextChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_SUB, value))
        row.addWidget(self.matrix_sub_combo)
        row.addWidget(QLabel('增幅默认选第'))
        self.matrix_buff_box = NumberBox(1, 1, 4)
        self.matrix_buff_box.setToolTip('配队表「增幅」那格没单独选的队用这个: 按从左到右的位置; 点不上就往后顺延')
        self.matrix_buff_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_BUFF, int(value)))
        row.addWidget(self.matrix_buff_box)
        row.addWidget(QLabel('个'))
        row.addWidget(QLabel('最多打'))
        self.matrix_max_box = NumberBox(0, 0, 99)
        self.matrix_max_box.setToolTip('0 = 打到疲劳用完')
        self.matrix_max_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_MAX, int(value)))
        row.addWidget(self.matrix_max_box)
        row.addWidget(QLabel('队'))
        row.addWidget(QLabel('总分到'))
        self.matrix_target_box = NumberBox(0, 0, 999000, step=1000)
        self.matrix_target_box.setToolTip('奇点扩张总积分到这个数就停(拿满档位就够时用): 强的队先上, 不重打。0 = 不停')
        self.matrix_target_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_TARGET, int(value)))
        row.addWidget(self.matrix_target_box)
        row.addWidget(QLabel('停'))
        row.addStretch(1)
        self.matrix_button = Button('开始自动矩阵', icon='play', variant='primary')
        self.matrix_button.clicked.connect(self._toggle_matrix)
        row.addWidget(self.matrix_button)
        layout.addLayout(row)
        checks = QHBoxLayout()
        checks.setSpacing(CHECK_GAP)
        self.matrix_resist_check = QCheckBox('避开怪抗的属性')
        self.matrix_resist_check.setToolTip('怪抗某个属性时, 先上主C不是这个属性的队')
        self.matrix_resist_check.toggled.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_RESIST, bool(value)))
        checks.addWidget(self.matrix_resist_check)
        self.matrix_rehearsal_check = QCheckBox('只编队不开打')
        self.matrix_rehearsal_check.setToolTip('只给下一队编好队、选好增幅, 不点前往, 不花疲劳')
        self.matrix_rehearsal_check.toggled.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_REHEARSAL, bool(value)))
        checks.addWidget(self.matrix_rehearsal_check)
        self.matrix_shots_check = QCheckBox('存过程截图')
        self.matrix_shots_check.setToolTip('每队的编队、结算画面存到 screenshots/matrix(认不出的画面总是存)')
        self.matrix_shots_check.toggled.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_SHOTS, bool(value)))
        checks.addWidget(self.matrix_shots_check)
        checks.addStretch(1)
        layout.addLayout(checks)
        # 重打那几样只有全自动分析才有: 单独一行, 按配队表时整行藏起来
        retry_row = QWidget()
        retry = QHBoxLayout(retry_row)
        retry.setContentsMargins(0, 0, 0, 0)
        retry.addWidget(QLabel('每队最多重打'))
        self.matrix_retry_box = NumberBox(4, 0, 9)
        self.matrix_retry_box.setToolTip('奇点扩张一队打得比估的少很多(或有人倒了)就在这个位置再打: 同一队两次还不行换一队; '
                                         '打得不差的按右边的分数再打。留分最高的那次, 重打不多扣疲劳。0 = 不重打')
        self.matrix_retry_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_RETRY, int(value)))
        retry.addWidget(self.matrix_retry_box)
        retry.addWidget(QLabel('次'))
        retry.addWidget(QLabel('估计多拿'))
        self.matrix_luck_box = NumberBox(1000, 0, 20000, step=500)
        self.matrix_luck_box.setToolTip('打得不差的队: 按它一局的分上下浮动多少, 估同一队再打一局比现在的记录多拿多少分, '
                                        '够这个数就再打(一局三四分钟)。0 = 打得不差就不再打')
        self.matrix_luck_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_LUCK, int(value)))
        retry.addWidget(self.matrix_luck_box)
        retry.addWidget(QLabel('分也重打'))
        retry.addWidget(QLabel('椰果轴凹'))
        self.matrix_coco_box = NumberBox(2, 0, 9)
        self.matrix_coco_box.setToolTip('有椰果(进阶)轴的队先用它打, 没到轮椅轴的估分就再凹, 凹满这么多次还不行用轮椅轴打一次保底; '
                                        '要勾「允许进阶/椰果轴」。0 = 不凹')
        self.matrix_coco_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_COCO, int(value)))
        retry.addWidget(self.matrix_coco_box)
        retry.addWidget(QLabel('次'))
        retry.addStretch(1)
        layout.addWidget(retry_row)
        self.matrix_retry_widgets = (retry_row,)
        template_row = QHBoxLayout()
        template_row.addWidget(QLabel('低于'))
        self.matrix_level_box = NumberBox(FULL_LEVEL, 1, 120)
        self.matrix_level_box.setToolTip('编队时读卡上自己练到几级, 低于这个算没练')
        self.matrix_level_box.valueChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_LEVEL, int(value)))
        template_row.addWidget(self.matrix_level_box)
        template_row.addWidget(QLabel('级的角色'))
        self.matrix_low_combo = ComboBox(list(LOW_CHOICES))
        self.matrix_low_combo.setToolTip('模板角色: 编队页「模板角色」里的 90 级模板版, 继承原角色的共鸣链, 疲劳和原角色共用')
        self.matrix_low_combo.currentTextChanged.connect(
            lambda value: self._set_matrix_option(MatrixTask.CONFIG_LOW, value))
        template_row.addWidget(self.matrix_low_combo)
        template_row.addWidget(QLabel('这些也用模板'))
        self.matrix_template_edit = QLineEdit()
        self.matrix_template_edit.setPlaceholderText('例: 秧秧, 桃祈')
        self.matrix_template_edit.setToolTip('四星、不常用的, 满级也从模板角色里选; 漂泊者不换')
        self.matrix_template_edit.editingFinished.connect(self._save_matrix_templates)
        template_row.addWidget(self.matrix_template_edit, 1)
        layout.addLayout(template_row)
        self.matrix_status = Label('', role='caption', word_wrap=True)
        layout.addWidget(self.matrix_status)
        return box

    def _matrix_task(self):
        return self._task_of(MatrixTask)

    def _matrix_widgets(self):
        """最后一个是开始按钮(摆选项时不挡它的信号)。"""
        return (self.matrix_sub_combo, self.matrix_buff_box, self.matrix_max_box, self.matrix_target_box,
                self.matrix_resist_check,
                self.matrix_rehearsal_check, self.matrix_shots_check, self.matrix_retry_box, self.matrix_luck_box,
                self.matrix_coco_box, self.matrix_level_box, self.matrix_low_combo, self.matrix_template_edit,
                self.matrix_button)

    def _sync_matrix_options(self):
        """选项框照任务存的值(configs/MatrixTask.json)摆好。"""
        task = self._matrix_task()
        ready = task is not None and task.config is not None
        for widget in self._matrix_widgets():
            widget.setEnabled(ready)
        if not ready:
            self.matrix_status.setText('自动矩阵还没准备好, 重启程序再试')
            return
        config = task.config
        widgets = self._matrix_widgets()[:-1]
        for widget in widgets:
            widget.blockSignals(True)
        try:
            sub = str(config.get(MatrixTask.CONFIG_SUB) or '')
            self.matrix_sub_combo.setCurrentText(sub if sub in MATRIX_SUB_CHOICES else next(iter(MATRIX_SUB_CHOICES)))
            self.matrix_buff_box.setValue(int(config.get(MatrixTask.CONFIG_BUFF, 1) or 1))
            self.matrix_max_box.setValue(int(config.get(MatrixTask.CONFIG_MAX, 0) or 0))
            try:
                target = int(config.get(MatrixTask.CONFIG_TARGET, 0) or 0)
            except (TypeError, ValueError):
                target = 0
            self.matrix_target_box.setValue(target)
            self.matrix_resist_check.setChecked(bool(config.get(MatrixTask.CONFIG_RESIST, True)))
            self.matrix_rehearsal_check.setChecked(bool(config.get(MatrixTask.CONFIG_REHEARSAL, False)))
            self.matrix_shots_check.setChecked(bool(config.get(MatrixTask.CONFIG_SHOTS, False)))
            try:
                retry = int(config.get(MatrixTask.CONFIG_RETRY, 4))
            except (TypeError, ValueError):
                retry = 4
            self.matrix_retry_box.setValue(retry)
            try:
                luck = int(config.get(MatrixTask.CONFIG_LUCK, 1000))
            except (TypeError, ValueError):
                luck = 1000
            self.matrix_luck_box.setValue(luck)
            try:
                coco = int(config.get(MatrixTask.CONFIG_COCO, 2))
            except (TypeError, ValueError):
                coco = 2
            self.matrix_coco_box.setValue(coco)
            try:
                level = int(config.get(MatrixTask.CONFIG_LEVEL, FULL_LEVEL) or FULL_LEVEL)
            except (TypeError, ValueError):
                level = FULL_LEVEL
            self.matrix_level_box.setValue(level)
            low = str(config.get(MatrixTask.CONFIG_LOW) or '')
            self.matrix_low_combo.setCurrentText(low if low in LOW_CHOICES else LOW_TEMPLATE)
            self.matrix_template_edit.setText(str(config.get(MatrixTask.CONFIG_TEMPLATES, '') or ''))
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def _set_matrix_option(self, key, value):
        task = self._matrix_task()
        if task is not None and task.config is not None and task.config.get(key) != value:
            task.config[key] = value

    def _save_matrix_templates(self):
        self._set_matrix_option(MatrixTask.CONFIG_TEMPLATES, self.matrix_template_edit.text().strip())

    def _toggle_matrix(self):
        task = self._matrix_task()
        if task is None:
            show_toast(self.window(), '自动矩阵还没准备好, 重启程序再试', title='开不了', tone='danger')
            return
        from ok.ui.qt.tasks.tasks_page import start_task, stop_task, task_active
        try:
            if task_active(task):
                stop_task(task)
            else:
                self._save_matrix_templates()  # 打了字没按回车也算
                start_task(task, self)
        except Exception as e:  # noqa: BLE001 显示给用户
            logger.error(f'自动打本: 自动矩阵按钮出错 {e}')
            show_toast(self.window(), str(e), title='出错了', tone='danger')
        QTimer.singleShot(200, self._refresh_matrix_state)

    def _refresh_matrix_state(self):
        task = self._matrix_task()
        if task is None:
            return
        from ok.ui.qt.tasks.tasks_page import task_active
        active = task_active(task)
        self.matrix_button.setText('停止' if active else '开始自动矩阵')
        self.matrix_button.set_icon('stop' if active else 'play')
        info = dict(getattr(task, 'info', None) or {})
        lines = [f'{key}: {value}' for key, value in info.items() if value not in (None, '')]
        self.matrix_status.setText('\n'.join(lines))

    # ---------------- 自动海墟 ----------------

    def _build_wastes_run_card(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        self.wastes_caption = Label(RUN_CAPTIONS[MODE_WASTES][STYLE_PLAN], role='caption', word_wrap=True)
        layout.addWidget(self.wastes_caption)
        row = QHBoxLayout()
        row.setSpacing(CHECK_GAP)
        self.wastes_rehearsal_check = QCheckBox('只编队不开打')
        self.wastes_rehearsal_check.setToolTip('只给每层编好两队、换好信物就退回地图, 不点开始挑战')
        self.wastes_rehearsal_check.toggled.connect(
            lambda value: self._set_wastes_option(WastesTask.CONFIG_REHEARSAL, bool(value)))
        row.addWidget(self.wastes_rehearsal_check)
        self.wastes_skip_check = QCheckBox('满分的层跳过')
        self.wastes_skip_check.setToolTip('总分到了最高那档的层不打')
        self.wastes_skip_check.toggled.connect(
            lambda value: self._set_wastes_option(WastesTask.CONFIG_SKIP_MAXED, bool(value)))
        row.addWidget(self.wastes_skip_check)
        self.wastes_tokens_check = QCheckBox('自动换信物')
        self.wastes_tokens_check.setToolTip('按配队表给每队换信物(次数用完了换下一个); 关掉就用游戏里现在带的')
        self.wastes_tokens_check.toggled.connect(
            lambda value: self._set_wastes_option(WastesTask.CONFIG_TOKENS, bool(value)))
        row.addWidget(self.wastes_tokens_check)
        self.wastes_shots_check = QCheckBox('存过程截图')
        self.wastes_shots_check.setToolTip('每层的编队、结算画面存到 screenshots/wastes(认不出的画面总是存)')
        self.wastes_shots_check.toggled.connect(
            lambda value: self._set_wastes_option(WastesTask.CONFIG_SHOTS, bool(value)))
        row.addWidget(self.wastes_shots_check)
        row.addStretch(1)
        self.wastes_button = Button('开始自动海墟', icon='play', variant='primary')
        self.wastes_button.clicked.connect(self._toggle_wastes)
        row.addWidget(self.wastes_button)
        layout.addLayout(row)
        self.wastes_status = Label('', role='caption', word_wrap=True)
        layout.addWidget(self.wastes_status)
        return box

    def _wastes_task(self):
        return self._task_of(WastesTask)

    def _wastes_widgets(self):
        """最后一个是开始按钮(摆选项时不挡它的信号)。"""
        return (self.wastes_rehearsal_check, self.wastes_skip_check, self.wastes_tokens_check, self.wastes_shots_check,
                self.wastes_button)

    def _sync_wastes_options(self):
        """选项框照任务存的值(configs/WastesTask.json)摆好。"""
        task = self._wastes_task()
        ready = task is not None and task.config is not None
        for widget in self._wastes_widgets():
            widget.setEnabled(ready)
        if not ready:
            self.wastes_status.setText('自动海墟还没准备好, 重启程序再试')
            return
        config = task.config
        widgets = self._wastes_widgets()[:-1]
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.wastes_rehearsal_check.setChecked(bool(config.get(WastesTask.CONFIG_REHEARSAL, False)))
            self.wastes_skip_check.setChecked(bool(config.get(WastesTask.CONFIG_SKIP_MAXED, True)))
            self.wastes_tokens_check.setChecked(bool(config.get(WastesTask.CONFIG_TOKENS, True)))
            self.wastes_shots_check.setChecked(bool(config.get(WastesTask.CONFIG_SHOTS, False)))
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def _set_wastes_option(self, key, value):
        task = self._wastes_task()
        if task is not None and task.config is not None and task.config.get(key) != value:
            task.config[key] = value

    def _toggle_wastes(self):
        task = self._wastes_task()
        if task is None:
            show_toast(self.window(), '自动海墟还没准备好, 重启程序再试', title='开不了', tone='danger')
            return
        from ok.ui.qt.tasks.tasks_page import start_task, stop_task, task_active
        try:
            if task_active(task):
                stop_task(task)
            else:
                start_task(task, self)
        except Exception as e:  # noqa: BLE001 显示给用户
            logger.error(f'自动打本: 自动海墟按钮出错 {e}')
            show_toast(self.window(), str(e), title='出错了', tone='danger')
        QTimer.singleShot(200, self._refresh_wastes_state)

    def _refresh_wastes_state(self):
        task = self._wastes_task()
        if task is None:
            return
        from ok.ui.qt.tasks.tasks_page import task_active
        active = task_active(task)
        if self._wastes_active and not active:  # 刚打完: 读到的金色信物、怪的抗性重读, 配队跟着重排
            self.wastes_cache = None
            if self._current_mode() == MODE_WASTES:
                self._replan()
        self._wastes_active = active
        self.wastes_button.setText('停止' if active else '开始自动海墟')
        self.wastes_button.set_icon('stop' if active else 'play')
        info = dict(getattr(task, 'info', None) or {})
        lines = [f'{key}: {value}' for key, value in info.items() if value not in (None, '')]
        self.wastes_status.setText('\n'.join(lines))
