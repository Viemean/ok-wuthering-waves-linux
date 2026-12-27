"""深塔/矩阵编队页的识别: 在角色列表里找某个角色的卡、读右下角预览里编的是谁。

终焉矩阵的「角色编队」页(12-09 用户截图)左边角色列表和深塔编队页位置一模一样, 下面这些照用; 不一样的是:
卡上疲劳是头像右下角一个小牌子「⚡1」「⚡2」, 用光了变灰、写红字「⚡0」(MATRIX_FATIGUE_BOX); 右边是角色详情和「确定」,
没有预览, 编好的队要回队伍页看三个圆头像(TEAM_CIRCLES, 认法和深塔预览一样)。

只做图像, 不碰游戏: 给一帧画面(BGR, 16:9)就能算, 截图能直接测。坐标都按 2560x1440 量(12-08 实机),
用的时候按画面宽度缩放。认头像都缩到 2560 下的一半再比(快 4 倍, 分照样拉得开); 别的分辨率也缩到这个大小
(1080p 缩到 2/3), 分数和门槛才和 2560 下量的一样(match_scale)。

角色列表(左边 4 列卡片):
- 普通卡头像框左上角 x = 142/354/566/778, 头像 180 见方, 行距 254; 列表能看到的范围 y ≈ 250~1250
- 选中的卡(金框)和鼠标停着的卡(白框)放大约 4%(188), 往左上偏 4~6 像素
- 卡面左上角元素图标、右上角号码牌(选中的卡)、底下「⚡10 > ⚡5」疲劳条挡着头像, 比对时遮掉。
  遮掉以后没选中的卡认准的分 0.76~0.95, 和第二像的差 0.15 以上; 模板滑到两张卡中间凑出来的假峰
  最高 0.66, 所以没选中的卡门槛 0.70
- 选中的卡分低(0.64~0.77, 金框那层叠色), 和第二像只差 0.08 左右; 窗口一放大「第二像」能挪到更像的位置,
  所以先用金框把这张卡钉死: 卡左外侧 4~6 像素有一条亮金竖线(BGR 166/235/247), 金框上沿在头像顶上 6~9 像素、
  下沿在头像顶下 231~234 像素(滚到列表边上时上下沿会被裁掉一条, 不会两条都没有)
- 头像素材就是 assets/char_heads/<类名>.png(和游戏卡面同一张图, 带透明通道)。列表里是游戏里有的所有角色
  (角色库没勾的低等级四星也在), 所以比「那格最像谁」要拿全部头像比, 不然真正的主人不在候选里, 会认成别人
- 换了皮肤的角色卡面整张换掉(默认头像只有 0.1~0.2 分): assets/char_heads/variants/<类名>__<说明>.png 是各皮肤的头像
  (游戏的 IconRoleHead256_<编号>_a / _Skin1, 12-08 从 encore.moe 下的, 3.8 和 4.0 测试服一共 10 套) 和女漂泊者的默认头像;
  比对时每个角色拿默认 + 这些一起比。以后出的新皮肤素材里没有: 编队时把认不出的卡点一下看预览是谁(预览圆圈里一直是默认头像),
  认出来的卡面存到 configs/endgame_heads/<类名>__learned.png(每台机器自己的), 下次直接认
- 疲劳不够的卡变灰、疲劳条写红字「⚡不足」(没有黄色闪电), 点了也编不进去
- 每张卡头像底下一条 5 像素的亮线(五星金、四星紫, 亮度 250 左右), 普通卡在头像顶往下 180~184, 线下面紧接着是深灰的等级条
  (Lv. 90); 不认人、只数「这屏有哪几张卡」时按这条线找行(list_cards)

预览(右下角三个圆头像, 一二三号位): 圆心 (1384,1104) (1544,1104) (1700,1104), 头像约 140 见方;
认准的分 0.79~0.95, 和第二像的差 0.39 以上。
"""
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from src.char.BaseChar import Elements

REF_WIDTH = 2560
HEAD_FOLDER = Path('assets') / 'char_heads'
VARIANT_FOLDER = HEAD_FOLDER / 'variants'  # 皮肤 / 女漂泊者的头像: <类名>__<说明>.png, 带透明, 随程序发
CARD_FOLDER = HEAD_FOLDER / 'cards'  # 从 2K 截图截的列表卡面(皮肤素材和卡面差太多的): <类名>__<说明>.png, 只认列表, 随程序发
LEARNED_FOLDER = Path('configs') / 'endgame_heads'  # 编队时点出来的卡面(素材里没有的皮肤): <类名>__learned.png, 不透明
LEARNED_SUFFIX = '__learned'
LEARNED_SIZE = 128  # 存学到的卡面: 头像框那一块缩成 128 见方(和素材同尺寸)
SCALE = 0.5

LIST_BOX = (130, 250, 990, 1250)  # 角色列表看得到的部分(x1, y1, x2, y2)
LIST_SCROLL_POINT = (560, 760)  # 滚轮放这儿: 列表中间
CARD_COLUMNS = (142, 354, 566, 778)  # 普通卡头像框左上角 x
CARD_SIZES = (180, 188)  # 普通卡 / 选中或鼠标停着的卡
CARD_CLICK_OFFSET = (90, 110)  # 点卡: 头像框左上角往右下这么多(头像中间偏下, 躲开号码牌和元素图标)
COLUMN_TOLERANCE = 16  # 峰离最近的列超过这么多就不是卡的位置(两张卡中间凑出来的)
COARSE_PEAKS = 4  # 整片找时目标角色每个尺寸取前几个峰去细比
REFINE_PAD_X = 8  # 细比时左右多看几像素(2560 下); 列是固定的, 不用多
REFINE_PAD_Y = 32  # 上下多看: 峰可能落在卡的上下错位处, 要把那格真正的主人整张框进来跟它比
CARD_MIN_SCORE = 0.70
CARD_MIN_MARGIN = 0.08  # 比第二像的角色高这么多才算认出
# 截的 / 学到的卡面(连卡底一起截的)比出来低于这个分当没比: 本人穿这身 0.91 以上, 别人的卡最高 0.70(卡底一样);
# 不设下限会顶成别人的第二像、把差距吃掉(海墟列表里的爱弥斯 2K 下就认不出了)
FACE_MIN_SCORE = 0.80
SELECTED_MIN_SCORE = 0.55
SELECTED_MIN_MARGIN = 0.04
SELECTED_PAD = 6  # 钉死以后只在 ±6 像素里比

GOLD_HSV = ((18, 50, 200), (34, 140, 255))  # 选中卡的金框
GOLD_BORDER_X = (-8, -2)  # 金竖线在头像框左边往外 2~8 像素
GOLD_SIDE_SPAN = (30, 170)  # 量金竖线的竖直范围(头像顶往下)
GOLD_SIDE_MIN = 0.8  # 这一段里有金色的行占这么多才算选中
GOLD_TOP = (-9, -6)  # 金框上沿相对头像顶(普通卡 180 的位置)
GOLD_BOTTOM = (231, 234)
GOLD_ROW_MIN = 0.6  # 一行里金色占这么多算金框横线
SELECTED_RUN_MIN = 120  # 卡左外侧金竖线至少这么长(2560 下)才算一张选中的卡; 整张卡约 240
BADGE_BOX = (150, -18, 206, 34)  # 选中卡右上角的号码牌(相对普通卡头像框左上角)
FATIGUE_BAND = (40, 160, 178, 210)  # 疲劳条(相对普通卡头像框左上角): 正常是黄色闪电, 不够是红字「不足」
RED_HSV = (((0, 120, 140), (8, 255, 255)), ((172, 120, 140), (180, 255, 255)))
YELLOW_HSV = ((18, 80, 160), (34, 255, 255))
INSUFFICIENT_RED_MIN = 0.01  # 实测不足 0.028~0.038, 正常 0
# 疲劳不够的卡变灰, 分掉一截(实测 0.65~0.75, 和第二像差 0.15 以上); 灰卡只拿来报「疲劳不够」、不会去点, 门槛放低
INSUFFICIENT_MIN_SCORE = 0.60
INSUFFICIENT_MIN_MARGIN = 0.12
# 卡面左上角的元素图标: 高饱和像素的色相中位数(OpenCV 0~180)。12-08 实机每种元素量了 2~4 张卡, 同一元素一模一样,
# 相邻两种差 19 以上。漂泊者的卡显示的是他现在的形态
ELEMENT_ICON_BOX = (6, 6, 46, 46)  # 相对普通卡头像框左上角
ELEMENT_HUES = {Elements.SPECTRO: 26, Elements.ELECTRIC: 135, Elements.FIRE: 7, Elements.ICE: 102,
                Elements.WIND: 77, Elements.HAVOC: 162}
ELEMENT_HUE_TOLERANCE = 9
ELEMENT_MIN_PIXELS = 0.08  # 图标里高饱和像素至少占这么多(实测 0.18~0.27)
# 头像底下那条亮线(找行用): 量线的横向范围、亮度门槛; 线下面几行是深灰等级条
SEPARATOR_OFFSET = 180  # 普通卡亮线第一行在头像顶往下这么多
SEPARATOR_SPAN = (10, 170)  # 相对头像框左边
SEPARATOR_BRIGHT = 200  # HSV 的 V, 实测线上 228~255
SEPARATOR_ROW_MIN = 0.85  # 一行里亮像素占这么多算亮线
SEPARATOR_BAND = (6, 12)  # 亮线下面这几行(相对亮线第一行)是等级条
SEPARATOR_BAND_DARK = 80  # 等级条 V 实测 47~52
SEPARATOR_BAND_MIN = 0.7
ROW_PITCH = 254  # 行距
ROW_PHASE_TOLERANCE = 8  # 各列找到的行对不上同一个行距网格(差太多)的不要: 金框上下沿、立绘里的亮条
LIST_EDGE_TOLERANCE = 8  # 头像框露出来至少到列表边往里这么多才算整张(滚到一半被切掉的不算)

PREVIEW_CENTERS = ((1384, 1104), (1544, 1104), (1700, 1104))
PREVIEW_RADIUS = 80  # 圆心周围看多大一块
PREVIEW_SIZES = (132, 138, 144, 150, 156)
PREVIEW_MIN_SCORE = 0.55
PREVIEW_MIN_MARGIN = 0.08
# 深塔层列表每层右边三个小圆头像 = 这层现在的记录是谁打的: 圆更小, 只看得见头像中间一块(比 RECORD_MASK 那么大的圆),
# 每个角色画多大、往哪偏不一样, 所以多试几个尺寸。12-17 实机 29 个全认对: 最低 0.82 分、比第二像高 0.13 以上,
# 空位最高 0.68 分、高 0.08
RECORD_XS = (578, 722, 866)
RECORD_YS = {1: 307, 2: 513, 3: 716, 4: 920}
RECORD_RADIUS = 84
RECORD_SIZES = tuple(range(112, 141, 4))
RECORD_MASK = 0.30
RECORD_MIN_SCORE = 0.75
RECORD_MIN_MARGIN = 0.1

# ---- 终焉矩阵(12-09 用户截图, 2560 下量的) ----
# 队伍页「角色编队」那条: 三个圆头像(一二三号位, 认法同预览; 圆底下有「⚡1」牌子挡一点, 截图上认准 0.74~0.81),
# 空位是深灰圆里一个「+」。右边方格是增幅回路(空的也是「+」)
TEAM_CIRCLES = ((1535, 1008), (1708, 1008), (1883, 1008))
CIRCLE_PROBE_RADIUS = 55  # 量空没空: 圆心周围这么大(躲开中间的「+」)
CIRCLE_FILLED_STD = 15  # 空圆亮度几乎一样(标准差 0~1), 有头像的 47~69
BUFF_SLOT_BOX = (2185, 960, 2280, 1058)
BUFF_CROSS_HALF = 10  # 「+」横竖两笔的半宽: 量的时候躲开
BUFF_FILLED_MIN = 0.05  # 躲开「+」以后亮像素(V>170)占比: 空的 0, 有图标的 0.4 左右
# 增幅回路页(12-09 实机): 四张卡左边框 x 85 / 709 / 1333 / 1957, 卡宽约 594。点卡身选中(点上面的图标不算),
# 选中(还没确认)的那张边框变亮白: 竖着量的列平均实测 255, 别的卡 105~125, 鼠标停着的 168;
# 同时右下「确认」从灰(平均 43)变白(237)。卡右上角「已选择」是这队已经装上的那张, 不是刚点中的
BUFF_CARD_LEFTS = (85, 709, 1333, 1957)
BUFF_CARD_WIDTH = 594
BUFF_BORDER_SPAN = (400, 1000)  # 量边框的那一段高度(躲开卡上的标题条)
BUFF_PENDING_GRAY = 220
BUFF_CONFIRM_REF = (2100, 1270, 2400, 1330)
BUFF_CONFIRM_ON = 150
# 角色列表卡上的疲劳牌子(相对普通卡头像框左上角): 够的是黄闪电 + 白字, 用光了是红色「⚡0」(卡也变灰)
MATRIX_FATIGUE_BOX = (112, 128, 186, 180)
# 深塔的卡写「⚡10 ❯ ⚡6」: 现在剩 10, 打完这层剩 6; 只写一个「⚡2」的是这层记录里的人(重打这层不另扣), 写在右边。
# 左右两个数各读各的(12-17 实机 5 页 3 种分辨率, 合着读箭头、闪电老被认成数字)
TOWER_FATIGUE_BOXES = ((30, 134, 102, 180), (118, 134, 182, 180))
# 两个数中间的白箭头。左边那个没读出来时靠它知道写的是两个数, 不然会把打完剩的当成现在剩的
TOWER_ARROW_BOX = (106, 138, 124, 170)
TOWER_ARROW_WHITE = 215  # B G R 都比这亮算白
TOWER_ARROW_SHARE = 0.1  # 实测有箭头的 0.15~0.20, 只写一个数的最多 0.05
EXHAUSTED_RED_MIN = 0.03  # 实测「⚡0」0.073~0.075, 正常卡 0~0.05(头发红的角色会沾一点)
EXHAUSTED_YELLOW_MAX = 0.02  # 正常卡黄闪电 0.05~0.10, 「⚡0」0
FATIGUE_DIGIT_HSV = ((15, 80, 150), (40, 255, 255))  # 牌子上的黄闪电和数字
# 只留黄字时, 小于牌子那块面积这么多的黄点不要(红头发、手套沾的; 12-09 实机字最小占 2.8%, 留着斑点 OCR 会整个读不出)
FATIGUE_SPECK_RATIO = 0.0065
# 卡底下的「Lv. 90」(12-09 实机: 字在头像框左上角往右 88~170、往下 193~214)。直接读常丢掉「Lv.」, 一位数整个读不出;
# 照疲劳牌子放大了读, Lv.1~Lv.90 全对
MATRIX_LEVEL_BOX = (60, 188, 186, 224)
LEVEL_MAX = 120  # 读出来超过这个当读错
# 角色编队页列表上面的三个页签(12-09 实机): 角色选择 / 预设编队 / 模板角色。选中的那个底色亮(实测灰度 207, 别的 44)。
# 模板角色是同一批人的 90 级模板版(继承原角色激活的共鸣链节点), 卡左下角多一个模板标记, 疲劳和原角色共用;
# 选中的模板卡在「角色选择」里排最前面(带模板标记、Lv.90、金框和号码), 原角色那张照旧在列表里
TAB_OWN, TAB_PRESET, TAB_TEMPLATE = 'own', 'preset', 'template'
LIST_TAB_CENTERS = {TAB_OWN: (274, 196), TAB_PRESET: (552, 196), TAB_TEMPLATE: (830, 196)}
LIST_TAB_PROBE = 95  # 量底色: 页签中心左右各这么远(躲开字)
LIST_TAB_ON = 150
# 角色编队页列表右边的滚动条(矩阵 12-09 实机): 细线 x 997~1000、y 269~1196(灰度 226), 滑块盖在细线上、宽一点
# (x 994~1003, 灰度 190)。后台发滚轮游戏不一定认: 它按真实鼠标在哪找该滚的控件(鼠标移动消息里带的坐标不用,
# 按下/抬起的才用), 鼠标不在列表上就不滚。点滚动条一直准: 点在滑块上面, 滑块上沿跳到点的地方; 点在下面, 下沿跳到点的地方
SCROLLBAR_X = 998
SCROLLBAR_THUMB_XS = (994, 1003)  # 滑块左右沿(含)
SCROLLBAR_TRACK_XS = (997, 1000)  # 细线左右沿(含)
SCROLLBAR_SPAN = (269, 1196)
# 认滑块按每行亮的有多宽(滑块比细线宽), 不按定死的几列: 1080p 下细线、滑块的边落在哪一列说不准(缩小时边上那列
# 半亮, 不抗锯齿时整列亮), 12-09 量几列取中位数的老办法在 1080p 不抗锯齿时把整条细线认成滑块(翻页当到底了)
SCROLLBAR_DIM = 120  # 灰度到这儿算不亮(滑块旁边 6~108)
SCROLLBAR_LIT = 180  # 到这儿算整格亮(滑块 190、细线 226), 中间的按比例算(边上半格)
SCROLLBAR_THUMB_MIN = 30  # 滑块至少这么长
SCROLLBAR_END_SLACK = 4  # 滑块离轨道头尾这么近就算到顶/到底(1080p 下一行像素合 2560 下 1.3 行, 量出来差一两个)
SCROLLBAR_PAGE = 0.6  # 一次往下翻 0.6 个滑块长(= 0.6 屏): 每张卡总有一页整张露出来

# 「共鸣模态临时切换」面板(编队页的 ✦ 按钮打开; 深塔 12-08、海墟 12-09、矩阵 12-16 实机是同一个面板): 三张卡依次是
# 一二三号位, 只有一种模态的写「无法切换」(漂泊者也是: 形态只能在共鸣者界面切); 有两种的卡底下写「共鸣模态·同奏」,
# 再下面一条左右两个模态图标, 选中的那边底色发金、图标带金圈。点一下就换成另一个, 点哪边都是翻转(点已经选中的那边
# 也会切走), 所以先看现在是哪个、不对才点; 弹「已切换为共鸣模态·电磁, 仅在本玩法内临时生效」。esc 关面板。
# 矩阵的角色编队页右边详情里也有这个开关(切的是同一个东西), 但那儿不写现在是哪个, 高低还跟着标签行数变, 不用它。
# 切了以后一直留着(点确定、退出去再进来都在); 矩阵的模板角色和自己的角色各留各的
MODE_BUTTON = (1260, 1312)  # 深塔编队页「角色详情」左边
# 矩阵编队页「前往」左边(队里有双模态的人才有): 半径 36 的白圈。「前往」就在它右边 74 像素, 点之前先看白圈在不在
MATRIX_MODE_BUTTON = (1767, 1298)
MODE_DISC_HALF = 30
MODE_DISC_HSV = ((0, 0, 200), (180, 45, 255))
MODE_DISC_MIN = 0.4  # 有按钮时 0.69(中间是黑色的 ✦), 没有时 0
MODE_TITLE_BOX = (140, 130, 700, 200)  # 面板标题「共鸣模态临时切换」
MODE_CARD_LEFTS = (510, 1038, 1566)
MODE_LABEL_BOX = (10, 975, 460, 1045)  # 写模态名那行: x 相对卡左边, y 是画面上的
MODE_ICON_XS = (112, 349)  # 左右两个模态图标的中心(相对卡左边)
MODE_ICON_Y = 1092
MODE_SIDE_XS = ((20, 190), (280, 450))  # 量底色的左右两段(相对卡左边); 中间的 ✦ 一直是金的, 躲开
MODE_SIDE_Y = (1062, 1122)
MODE_GOLD_HSV = ((15, 80, 150), (35, 255, 255))
MODE_SIDE_MIN = 0.05  # 选中那边实测 0.13~0.27, 另一边 0


@dataclass(frozen=True)
class ListLayout:
    """角色列表的几何(2560 下): 深塔编队页和矩阵角色编队页是一套(TOWER_LIST), 海墟海域详情页的是另一套(WASTES_LIST)。
    认卡的函数都带 layout 参数, 不给就是深塔/矩阵的。"""
    box: tuple = LIST_BOX
    columns: tuple = CARD_COLUMNS
    sizes: tuple = CARD_SIZES
    click_offset: tuple = CARD_CLICK_OFFSET
    row_pitch: float = ROW_PITCH
    separator_offset: float = SEPARATOR_OFFSET
    separator_span: tuple = SEPARATOR_SPAN
    separator_band: tuple = SEPARATOR_BAND  # 亮线第一行往下这几行该是深色等级条
    gold_border_x: tuple = GOLD_BORDER_X
    gold_side_span: tuple = GOLD_SIDE_SPAN
    gold_top: tuple = GOLD_TOP
    gold_bottom: tuple = GOLD_BOTTOM
    selected_run_min: float = SELECTED_RUN_MIN
    badge: tuple = BADGE_BOX
    kind: str = 'card'  # 头像模板用哪种遮罩(CARD_MASKS)


TOWER_LIST = ListLayout()

# ---- 冥歌海墟(12-09 实机, 海域详情页点队伍那一行, 左边出来「角色列表」) ----
# 三列卡, 头像 168 见方, 左上角 x = 123/315/508, 行距 239(第二行头像顶 511); 选中的(这一队, 金框 + 右上「I」「II」)
# 放大到 176、往左上偏 4。金竖线在头像左边往外 4~7, 金框上沿在头像顶上 4~6、下沿在头像顶下 218~220;
# 头像底下亮线从头像顶往下 166 起(前面几行是头像底的渐变), 下面是 20 来行黑色等级条(Lv. 90); 亮线一般 5 行,
# 编另一队时上面那排灰框卡的亮线有 9 行, 所以等级条量亮线往下 10~14 行。
# 另一队的人是灰框 + 「II」/「I」牌子, 点了会从那队挪到这队。卡面遮罩见 _wastes_overlay_mask
WASTES_LIST = ListLayout(box=(110, 256, 700, 1240), columns=(123, 315, 508), sizes=(168, 176), click_offset=(84, 100),
                         row_pitch=239, separator_offset=166, separator_span=(10, 158), separator_band=(10, 14),
                         gold_border_x=(-8, -3),
                         gold_side_span=(30, 160), gold_top=(-6, -4), gold_bottom=(218, 220), selected_run_min=110,
                         badge=(124, 0, 176, 52), kind='card_wastes')
WASTES_LIST_SCROLL_POINT = (400, 750)
# 列表右边滚动条: 细线 x 719~722、y 261~1236, 滑块宽一点(x 717~724)
WASTES_SCROLLBAR_X = 720
WASTES_SCROLLBAR_THUMB_XS = (717, 724)
WASTES_SCROLLBAR_TRACK_XS = (719, 722)
WASTES_SCROLLBAR_SPAN = (261, 1236)
# 海域详情页两队的圆头像在 wastes_run.TEAM_CIRCLES(跟着版式挪, 和点队伍行、信物格放一起)


def frame_scale(frame):
    return frame.shape[1] / REF_WIDTH


def match_scale(frame):
    """认头像时把这帧缩到多少: 都缩成 2560 下的一半(1080p 缩到 2/3, 1280 宽以下不放大)。
    1080p 要是也照 2560 缩一半, 头像只剩 67 像素, 穿皮肤的、本来分就不高的卡会掉到门槛下面(12-09 拿 2K 截图缩到 1080p 试的)。"""
    return min(1.0, SCALE / frame_scale(frame))


def _card_overlay_mask(size):
    """卡面上挡着头像的地方(元素图标、号码牌、疲劳条)置 0。按 180 见方量的。"""
    mask = np.full((size, size), 255, np.uint8)
    k = size / 180
    mask[:int(52 * k), :int(52 * k)] = 0  # 左上元素图标
    mask[:int(40 * k), int(140 * k):] = 0  # 右上号码牌(选中的卡才有)
    mask[int(132 * k):, :] = 0  # 底下疲劳条
    return mask


def _wastes_overlay_mask(size):
    """海墟列表卡面上挡着头像的地方: 左上元素图标、右上「I」「II」牌子(比深塔的号码牌大一圈)、底下渐变。
    按 168 见方量的(12-09 实机: 用深塔的遮罩, 戴牌子的卡只认到 0.59~0.76; 换这个 0.77~0.90, 和第二像差 0.25 以上)。"""
    mask = np.full((size, size), 255, np.uint8)
    k = size / 168
    mask[:int(54 * k), :int(54 * k)] = 0
    mask[:int(54 * k), int(118 * k):] = 0
    mask[int(150 * k):, :] = 0
    return mask


CARD_MASKS = {'card': _card_overlay_mask, 'card_wastes': _wastes_overlay_mask}


CIRCLE_MASKS = {'preview': 0.40, 'record': RECORD_MASK}  # 圆头像比中间多大的圆(半径占头像边长)


def _circle_mask(size, share):
    mask = np.zeros((size, size), np.uint8)
    cv2.circle(mask, (size // 2, size // 2), int(size * share), 255, -1)
    return mask


def _read_png(path):
    """读一张头像, 统一成 BGRA(不透明的图补一层全不透明); 读不出来 None。"""
    path = Path(path)
    if not path.is_file():
        return None
    image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None or image.ndim != 3 or image.shape[2] not in (3, 4):
        return None
    if image.shape[2] == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
    return image


def _make_template(image, size, kind):
    bgr = cv2.resize(image[:, :, :3], (size, size), interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(image[:, :, 3], (size, size), interpolation=cv2.INTER_AREA)
    shape = CARD_MASKS[kind](size) if kind in CARD_MASKS else _circle_mask(size, CIRCLE_MASKS[kind])
    mask = cv2.min(alpha, shape)
    return bgr, cv2.merge([mask, mask, mask])


class _Template(NamedTuple):
    """缩放好的一张头像模板。floor: 比出来低于这个分当没比(截的 / 学到的卡面是 FACE_MIN_SCORE)。"""
    bgr: np.ndarray
    mask: np.ndarray
    floor: float = -1.0


class HeadLibrary:
    """assets/char_heads 的头像, 按尺寸和用途(卡片/预览)缓存缩放好的模板。

    每个角色比的是: 默认头像(<类名>.png) + variants 里的皮肤头像和女漂泊者 + cards 里截好的卡面
    + learned_folder 里学到的卡面(给了才有)。
    预览圆圈里一直是默认头像(12-08 实机: 穿皮肤的绯雪预览比默认 0.93), 截的、学到的卡面(连卡底一起截的)只拿来认列表里的卡,
    而且分数到 FACE_MIN_SCORE 才算。
    cards: 皮肤头像素材和列表卡面差太多(今汐的只有 0.75 分, 1080p 下和第二像分不开), 直接截 2K 卡面补的。"""

    def __init__(self, folder=HEAD_FOLDER, variant_folder=None, learned_folder=None, card_folder=None):
        self.folder = Path(folder)
        self.variant_folder = Path(variant_folder) if variant_folder is not None else self.folder / 'variants'
        self.card_folder = Path(card_folder) if card_folder is not None else self.folder / 'cards'
        self.learned_folder = Path(learned_folder) if learned_folder is not None else None
        self._images = {}
        self._variants = {}
        self._templates = {}

    def image(self, name):
        """默认头像(BGRA); 没有 None。"""
        if name not in self._images:
            image = _read_png(self.folder / f'{name}.png')
            self._images[name] = image if image is not None and image.shape[2] == 4 else None
        return self._images[name]

    def has(self, name):
        return self.image(name) is not None

    def all_names(self):
        """素材里所有角色(类名), 比「那格最像谁」用。"""
        if not self.folder.is_dir():
            return []
        return sorted(path.stem for path in self.folder.glob('*.png') if self.has(path.stem))

    def variant_images(self, name):
        """这个角色的其它卡面: [(BGRA, 是不是只认列表的卡面(截的 / 学到的))], 素材里的皮肤在前。"""
        if name not in self._variants:
            found = []
            folders = [(self.variant_folder, False), (self.card_folder, True)]
            if self.learned_folder is not None:
                folders.append((self.learned_folder, True))
            for folder, learned in folders:
                if not folder.is_dir():
                    continue
                for path in sorted(folder.glob(f'{name}__*.png')):
                    if path.stem.split('__', 1)[0] != name:  # Windows 上 glob 不分大小写
                        continue
                    image = _read_png(path)
                    if image is not None:
                        found.append((image, learned))
            self._variants[name] = found
        return self._variants[name]

    def templates(self, name, size, kind):
        """[_Template(BGR 模板, 三通道遮罩, 分数下限)], 默认头像在前; 没有这个角色 []。
        kind: 'card'(深塔/矩阵列表) / 'card_wastes'(海墟列表, 遮罩不一样) / 'preview'、'record'(圆头像不用截的、学到的卡面)。
        截的、学到的卡面下限是 FACE_MIN_SCORE, 别的不设。"""
        key = (name, size, kind)
        if key not in self._templates:
            images = [(self.image(name), False)] if self.has(name) else []
            images += [(image, learned) for image, learned in self.variant_images(name)
                       if kind in CARD_MASKS or not learned]
            self._templates[key] = [_Template(*_make_template(image, size, kind), FACE_MIN_SCORE if learned else -1.0)
                                    for image, learned in images]
        return self._templates[key]

    def learn(self, name, crop):
        """把认出来的卡面(card_crop 截的)存成 name 的学到卡面, 下次直接认; 存不了返回 False。"""
        if self.learned_folder is None or crop is None or crop.size == 0 or not self.has(name):
            return False
        try:
            self.learned_folder.mkdir(parents=True, exist_ok=True)
            ok, data = cv2.imencode('.png', crop)
            if not ok:
                return False
            data.tofile(str(self.learned_folder / f'{name}{LEARNED_SUFFIX}.png'))
        except OSError:
            return False
        self._variants.pop(name, None)
        for key in [key for key in self._templates if key[0] == name]:
            del self._templates[key]
        return True


def _match(region, template):
    """TM_CCOEFF_NORMED(带遮罩); 返回结果图, 算不出来的点(纯色区域)记 -1。"""
    if template is None:
        return None
    bgr, mask = template[0], template[1]
    if region.shape[0] < bgr.shape[0] or region.shape[1] < bgr.shape[1]:
        return None
    result = cv2.matchTemplate(region, bgr, cv2.TM_CCOEFF_NORMED, mask=mask)
    result[~np.isfinite(result)] = -1
    return result


def _region(frame, x1, y1, x2, y2, scale=SCALE):
    """2560 坐标的一块, 裁出来再缩到 scale; 返回 (图, 实际左上角像素)。"""
    k = frame_scale(frame)
    height, width = frame.shape[:2]
    left, top = max(0, int(round(x1 * k))), max(0, int(round(y1 * k)))
    right, bottom = min(width, int(round(x2 * k))), min(height, int(round(y2 * k)))
    crop = frame[top:bottom, left:right]
    if crop.size and scale != 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return crop, (left, top)


@dataclass
class Recognized:
    """认出来的一张卡 / 一个预览位。x, y 是画面里该点的位置(像素): 卡是点击点, 预览是圆心。"""
    name: str
    score: float
    runner_up: str = ''
    runner_up_score: float = -1.0
    x: float = 0.0
    y: float = 0.0
    size: int = 0  # 2560 下的头像边长
    selected: bool = False  # 卡带金框(在队里)
    insufficient: bool = False  # 疲劳不够(卡变灰、写「不足」), 编不进去
    card_left: float = 0.0  # 普通卡头像框左上角(画面像素)
    card_top: float = 0.0

    @property
    def margin(self):
        return self.score - self.runner_up_score


def _rank(region, names, library, sizes, kind, scale):
    """region 里每个候选角色的最高分(卡面分数不到下限的不算), 从高到低: [(分, 名字, 尺寸, 左上角)]。"""
    ranked = []
    for name in names:
        best = (-1.0, name, 0, (0, 0))
        for size in sizes:
            for template in library.templates(name, max(8, int(round(size * scale))), kind):
                result = _match(region, template)
                if result is None:
                    continue
                _, value, _, location = cv2.minMaxLoc(result)
                if value > best[0] and value >= template.floor:
                    best = (float(value), name, size, location)
        if best[0] > -1:
            ranked.append(best)
    ranked.sort(key=lambda item: -item[0])
    return ranked


def identify_card_at(frame, x, y, names, library, pad_x=REFINE_PAD_X, pad_y=REFINE_PAD_Y, layout=TOWER_LIST):
    """(x, y) 是 2560 下普通卡头像框左上角的大概位置: 在附近比所有候选角色, 返回最像的(Recognized)或 None。
    Recognized.x/y 是这张卡的点击点(画面像素)。"""
    k, scale = frame_scale(frame), match_scale(frame)
    plain = layout.sizes[0]
    region, (left, top) = _region(frame, x - pad_x - 8, y - pad_y - 8, x + plain + pad_x + 8, y + plain + pad_y + 8,
                                  scale=scale)
    ranked = _rank(region, names, library, layout.sizes, layout.kind, k * scale)
    if not ranked:
        return None
    score, name, size, (dx, dy) = ranked[0]
    runner = ranked[1] if len(ranked) > 1 else (-1.0, '', 0, (0, 0))
    # 换回普通卡的左上角(放大的卡往左上偏了一半的差)再加点击偏移
    shift = (size - plain) / 2 * k
    card_x = left + dx / scale + shift
    card_y = top + dy / scale + shift
    return Recognized(name, score, runner[1], runner[0], x=card_x + layout.click_offset[0] * k,
                      y=card_y + layout.click_offset[1] * k, size=size, card_left=card_x, card_top=card_y)


def _hsv_ratio(region, ranges):
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    hit = np.zeros(region.shape[:2], bool)
    for low, high in ranges:
        hit |= cv2.inRange(hsv, np.array(low, np.uint8), np.array(high, np.uint8)) > 0
    return float(hit.mean())


def card_insufficient(frame, card_left, card_top):
    """深塔: 这张卡(头像框左上角, 画面像素)疲劳够不够: 疲劳条有红字、没有黄闪电 = 不够。"""
    k = frame_scale(frame)
    x1, y1, x2, y2 = FATIGUE_BAND
    region, _origin = _region(frame, card_left / k + x1, card_top / k + y1, card_left / k + x2, card_top / k + y2,
                              scale=1)
    if region.size == 0:
        return False
    red = _hsv_ratio(region, RED_HSV)
    yellow = _hsv_ratio(region, (YELLOW_HSV,))
    return red >= INSUFFICIENT_RED_MIN and red > yellow


def card_exhausted(frame, card_left, card_top):
    """矩阵: 这张卡(头像框左上角, 画面像素)疲劳用光了没: 右下牌子是红色「⚡0」、没有黄闪电。"""
    k = frame_scale(frame)
    x1, y1, x2, y2 = MATRIX_FATIGUE_BOX
    region, _origin = _region(frame, card_left / k + x1, card_top / k + y1, card_left / k + x2, card_top / k + y2,
                              scale=1)
    if region.size == 0:
        return False
    return (_hsv_ratio(region, RED_HSV) >= EXHAUSTED_RED_MIN
            and _hsv_ratio(region, (YELLOW_HSV,)) <= EXHAUSTED_YELLOW_MAX)


def fatigue_box(column_x, top):
    """矩阵卡上疲劳牌子「⚡1」那一块, 2560 下的 (x1, y1, x2, y2); 读数字用。"""
    x1, y1, x2, y2 = MATRIX_FATIGUE_BOX
    return column_x + x1, top + y1, column_x + x2, top + y2


def parse_fatigue(text):
    """疲劳牌子 OCR 出来的字 -> 几点。闪电常被读成「4」「1」或者丢掉(「⚡2」读成「42」「12」「2」), 取最后一个数字;
    没有数字 None。"""
    digits = [char for char in str(text or '') if char.isdigit()]
    return int(digits[-1]) if digits else None


def tower_fatigue_boxes(column_x, top):
    """深塔卡上左右两个疲劳数字的位置, 2560 下的 ((x1, y1, x2, y2), …)。"""
    return tuple((column_x + x1, top + y1, column_x + x2, top + y2) for x1, y1, x2, y2 in TOWER_FATIGUE_BOXES)


def tower_fatigue_arrow(frame, column_x, top):
    """深塔卡上有没有「10 ❯ 6」中间那个白箭头(有 = 写了两个数)。column_x、top 是 2560 下的。"""
    k = frame.shape[1] / REF_WIDTH
    x1, y1, x2, y2 = (int(round((base + value) * k)) for base, value in zip((column_x, top) * 2, TOWER_ARROW_BOX))
    part = frame[max(y1, 0):y2, max(x1, 0):x2, :3]
    return part.size > 0 and float((part.min(axis=2) > TOWER_ARROW_WHITE).mean()) >= TOWER_ARROW_SHARE


def parse_tower_fatigue(lefts, rights, cost, arrow=False):
    """深塔卡上「⚡10 ❯ ⚡6」左右两个数各读几遍出来的字 -> 现在剩几点: 左边读出来的, 和右边 + 这层扣的(cost)一起数,
    多的算。左边没有数字、中间也没有箭头(arrow) = 只写了一个数(这层记录里的人), 就是右边那个。读不出 None。"""
    def digits(text):
        return ''.join(char for char in str(text or '') if char.isdigit())

    left = [10 if text.endswith('10') else int(text[-1]) for text in map(digits, lefts) if text]
    right = [int(text[-1]) for text in map(digits, rights) if text]
    votes = Counter(left + [value + cost for value in right] if left or arrow else right)
    return max(votes, key=lambda value: (votes[value], value in left[:1])) if votes else None


def fatigue_ocr_image(image):
    """疲劳牌子那一小块直接 OCR 多半读不出: 放大 3 倍、四周补一圈暗色再读(12-09 截图实测 12 张对 11 张)。
    给 ocr 的 frame_processor 用(只要字, 不要位置)。"""
    big = cv2.resize(image, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(30, 30, 30))


def fatigue_mask_image(image):
    """fatigue_ocr_image 读不出时再读一次用: 只留黄色的闪电和数字(去掉零星的黄点), 变成白底黑字再放大
    (12-09 实机 76 张卡全对; 不去黄点时莫特斐那种红头发沾的一点会让整块读不出)。"""
    low, high = FATIGUE_DIGIT_HSV
    ink = _drop_specks(cv2.inRange(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), low, high),
                       image.shape[0] * image.shape[1] * FATIGUE_SPECK_RATIO)
    plain = np.where(ink > 0, 0, 255).astype(np.uint8)
    big = cv2.resize(plain, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)


def _drop_specks(mask, min_area):
    """二值图里面积小于 min_area 的连通块去掉。"""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    small = [index for index in range(1, count) if stats[index, cv2.CC_STAT_AREA] < min_area]
    if not small:
        return mask
    mask = mask.copy()
    mask[np.isin(labels, small)] = 0
    return mask


def level_box(column_x, top):
    """矩阵卡底下「Lv. 90」那一块, 2560 下的 (x1, y1, x2, y2); 读的时候用 fatigue_ocr_image 放大。"""
    x1, y1, x2, y2 = MATRIX_LEVEL_BOX
    return column_x + x1, top + y1, column_x + x2, top + y2


LEVEL_RE = re.compile(r'[Vv]\D{0,2}(\d{1,3})')
BARE_LEVEL_RE = re.compile(r'\D{0,2}(\d{1,3})\D{0,2}')


def parse_level(text):
    """卡底下等级 OCR 出来的字(放大了读多半是「Lv.90」, 偶尔只剩「V40」「90」) -> 等级; 读不出 None。"""
    text = str(text or '').replace(' ', '').translate(str.maketrans({'O': '0', 'o': '0'}))
    match = LEVEL_RE.search(text) or BARE_LEVEL_RE.fullmatch(text)
    if match is None:
        return None
    level = int(match[1])
    return level if 1 <= level <= LEVEL_MAX else None


def list_tab(frame):
    """角色编队页列表上面现在选着哪个页签: TAB_OWN / TAB_PRESET / TAB_TEMPLATE; 看不出(不在这一页)None。"""
    lit = []
    for tab, (cx, cy) in LIST_TAB_CENTERS.items():
        values = []
        for dx in (-LIST_TAB_PROBE, LIST_TAB_PROBE):
            region, _origin = _region(frame, cx + dx - 8, cy - 12, cx + dx + 8, cy + 12, scale=1)
            if region.size == 0:
                return None
            values.append(float(cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).mean()))
        if min(values) >= LIST_TAB_ON:
            lit.append(tab)
    return lit[0] if len(lit) == 1 else None


def list_scrollbar(frame, thumb_xs=SCROLLBAR_THUMB_XS, span=SCROLLBAR_SPAN, track_xs=SCROLLBAR_TRACK_XS):
    """角色列表滚动条滑块的 (上沿, 下沿)(2560 下的 y); 看不到滑块 None(列表一屏放得下, 或者不在这一页)。
    thumb_xs / track_xs: 滑块、细线的左右沿, span: 轨道上下端(都是 2560 下); 默认是矩阵的, 深塔、海墟的滚动条在别处,
    传自己的。一行里亮的部分比滑块和细线宽度的中间值还宽, 就是滑块那一段。"""
    k = frame_scale(frame)
    top, bottom = span
    region, (_left, origin_y) = _region(frame, thumb_xs[0] - 3, top - 5, thumb_xs[1] + 4, bottom + 5, scale=1)
    if region.size == 0:
        return None
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lit = np.clip((gray - SCROLLBAR_DIM) / (SCROLLBAR_LIT - SCROLLBAR_DIM), 0, 1).sum(axis=1) / k  # 每行亮多宽
    bright = lit >= (thumb_xs[1] - thumb_xs[0] + track_xs[1] - track_xs[0] + 2) / 2
    best, start = None, None
    for index, value in enumerate(list(bright) + [False]):  # 最长的一段亮的是滑块
        if value and start is None:
            start = index
        elif not value and start is not None:
            if best is None or index - start > best[1] - best[0]:
                best = (start, index)
            start = None
    if best is None or (best[1] - best[0]) / k < SCROLLBAR_THUMB_MIN:
        return None
    return (origin_y + best[0]) / k, (origin_y + best[1] - 1) / k


def scrollbar_page_down(bar, span=SCROLLBAR_SPAN):
    """列表往下翻一页该点滚动条的哪儿(2560 下的 y): 滑块下沿往下 0.6 个滑块长; 已经到底(或没有滑块)None。
    span: 轨道上下端, 默认矩阵的(同 list_scrollbar)。"""
    if bar is None:
        return None
    top, bottom = bar
    if bottom >= span[1] - SCROLLBAR_END_SLACK:
        return None
    return min(span[1], bottom + max(20.0, (bottom - top) * SCROLLBAR_PAGE))


def _hue_distance(a, b):
    distance = abs(a - b) % 180
    return min(distance, 180 - distance)


def card_element(frame, card):
    """卡(Recognized)左上角的元素图标 -> Elements; 认不出 None。漂泊者的卡就是他现在的形态。"""
    k = frame_scale(frame)
    x1, y1, x2, y2 = ELEMENT_ICON_BOX
    region, _origin = _region(frame, card.card_left / k + x1, card.card_top / k + y1,
                              card.card_left / k + x2, card.card_top / k + y2, scale=1)
    if region.size == 0:
        return None
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    colored = (hsv[..., 1] > 120) & (hsv[..., 2] > 110)
    if colored.mean() < ELEMENT_MIN_PIXELS:
        return None
    hue = float(np.median(hsv[..., 0][colored]))
    element, center = min(ELEMENT_HUES.items(), key=lambda item: _hue_distance(hue, item[1]))
    return element if _hue_distance(hue, center) <= ELEMENT_HUE_TOLERANCE else None


def _column_of(ref_x, size, layout=TOWER_LIST):
    """头像框左上角 x(2560 下) -> 对上的列号; 不在任何一列上返回 None。"""
    shift = (size - layout.sizes[0]) / 2
    for index, column in enumerate(layout.columns):
        if abs(ref_x - (column - shift)) <= COLUMN_TOLERANCE:
            return index
    return None


def _gold_mask(region):
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    low, high = GOLD_HSV
    return cv2.inRange(hsv, np.array(low, np.uint8), np.array(high, np.uint8)) > 0


def is_selected_card(frame, column_x, top, layout=TOWER_LIST):
    """这一列、头像顶在 top(2560 下, 大概)的卡是不是选中的: 左外侧那条金竖线。"""
    region, _origin = _region(frame, column_x + layout.gold_border_x[0], top + layout.gold_side_span[0],
                              column_x + layout.gold_border_x[1], top + layout.gold_side_span[1], scale=1)
    if region.size == 0:
        return False
    rows = _gold_mask(region).any(axis=1)
    return float(rows.mean()) >= GOLD_SIDE_MIN


def pin_selected_top(frame, column_x, top, search=24, layout=TOWER_LIST):
    """选中的卡: 用金框上沿或下沿把头像顶(普通卡的位置, 2560 下)钉准; 两条都没找到返回 None。"""
    k = frame_scale(frame)
    x1, x2 = column_x + 10, column_x + layout.sizes[0] - 10

    def gold_runs(y1, y2):
        """这段里的金色横线, 每条 (第一行, 最后一行), 2560 下。"""
        region, (_left, origin_y) = _region(frame, x1, y1, x2, y2, scale=1)
        if region.size == 0:
            return []
        runs = []
        for index, ratio in enumerate(_gold_mask(region).mean(axis=1)):
            if ratio < GOLD_ROW_MIN:
                continue
            row = (origin_y + index) / k
            if runs and row - runs[-1][1] <= 1.5 / k:
                runs[-1][1] = row
            else:
                runs.append([row, row])
        return runs

    # 上下各找一条; 上一行也选中时它的下沿会落进窗口, 取离预计位置最近的那条
    gold_top, gold_bottom = layout.gold_top, layout.gold_bottom
    expected_top = top + gold_top[0]
    upper = gold_runs(expected_top - search, top + gold_top[1] + search)
    if upper:
        start, _end = min(upper, key=lambda run: abs(run[0] - expected_top))
        return start - gold_top[0]
    expected_bottom = top + gold_bottom[1]
    lower = gold_runs(top + gold_bottom[0] - search, expected_bottom + search)
    if lower:
        _start, end = min(lower, key=lambda run: abs(run[1] - expected_bottom))
        return end - gold_bottom[1]
    return None


def selected_cards(frame, layout=TOWER_LIST):
    """当前这屏角色列表里选中(金框)的卡: [(列 x, 头像顶 y)](2560 下)。不认是谁: 换了皮肤的角色卡面和头像素材
    对不上, 要拿掉他时按号码牌(badge_box)对号位。"""
    k = frame_scale(frame)
    _x1, y1, _x2, y2 = layout.box
    found = []
    for column_x in layout.columns:
        region, (_left, origin_y) = _region(frame, column_x + layout.gold_border_x[0], y1,
                                            column_x + layout.gold_border_x[1], y2, scale=1)
        if region.size == 0:
            continue
        rows = list(_gold_mask(region).any(axis=1)) + [False]
        start = None
        for index, gold in enumerate(rows):
            if gold and start is None:
                start = index
            elif not gold and start is not None:
                if (index - start) / k >= layout.selected_run_min:
                    # 金竖线从金框上沿开始(头像顶上几个像素); 卡被列表顶裁掉时上沿找不到, pin 会改用下沿
                    pinned = pin_selected_top(frame, column_x, (origin_y + start) / k - layout.gold_top[0],
                                              layout=layout)
                    if pinned is not None and is_selected_card(frame, column_x, pinned, layout) \
                            and y1 <= pinned + layout.click_offset[1] <= y2:
                        found.append((column_x, pinned))
                start = None
    return found


def badge_box(column_x, top, layout=TOWER_LIST):
    """选中卡右上角号码牌(深塔白字 1/2/3 = 几号位; 海墟「I」「II」= 第几队)那一块, 2560 下的 (x1, y1, x2, y2)。"""
    x1, y1, x2, y2 = layout.badge
    return column_x + x1, top + y1, column_x + x2, top + y2


def card_click_point(frame, column_x, top, layout=TOWER_LIST):
    """普通卡头像框左上角(2560 下) -> 点这张卡的位置(画面像素)。"""
    k = frame_scale(frame)
    return (column_x + layout.click_offset[0]) * k, (top + layout.click_offset[1]) * k


def _phase_distance(a, b, pitch=ROW_PITCH):
    distance = abs(a - b) % pitch
    return min(distance, pitch - distance)


def list_cards(frame, layout=TOWER_LIST):
    """当前这屏角色列表里头像整张露出来的卡: [(列 x, 头像顶 y)](2560 下, 按普通卡的位置, 从上到下), 不认是谁。
    每列找「亮线 + 紧挨着下面的深灰等级条」, 再按行距网格去掉对不上的(金框上下沿、立绘里碰巧的亮条)。
    疲劳不够的灰卡亮线也暗下去了, 多半数不出来(反正编不进去)。"""
    k = frame_scale(frame)
    _x1, y1, _x2, y2 = layout.box
    span, pitch, band = layout.separator_span, layout.row_pitch, layout.separator_band
    band_from = int(round(band[0] * k))
    band_to = max(int(round(band[1] * k)), band_from + 1)
    candidates = []
    for column_x in layout.columns:
        region, (_left, origin_y) = _region(frame, column_x + span[0], y1,
                                            column_x + span[1], y2 + band[1], scale=1)
        if region.size == 0:
            continue
        value = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)[..., 2]
        bright = (value >= SEPARATOR_BRIGHT).mean(axis=1)
        dark = (value <= SEPARATOR_BAND_DARK).mean(axis=1)
        previous = False
        for index, ratio in enumerate(bright):
            line = ratio >= SEPARATOR_ROW_MIN
            if line and not previous and index + band_to <= len(dark) \
                    and dark[index + band_from:index + band_to].mean() >= SEPARATOR_BAND_MIN:
                candidates.append((column_x, (origin_y + index) / k - layout.separator_offset))
            previous = line
    if not candidates:
        return []
    phases = [top % pitch for _column, top in candidates]
    best = max(phases, key=lambda phase: sum(_phase_distance(phase, other, pitch) <= ROW_PHASE_TOLERANCE
                                             for other in phases))
    cards = [(column_x, top) for column_x, top in candidates
             if _phase_distance(top % pitch, best, pitch) <= ROW_PHASE_TOLERANCE
             and top >= y1 - LIST_EDGE_TOLERANCE and top + layout.sizes[0] <= y2 + LIST_EDGE_TOLERANCE]
    return sorted(cards, key=lambda item: (round(item[1] / 40), item[0]))


def card_at(frame, column_x, top, layout=TOWER_LIST):
    """网格上的一张卡(2560 下普通卡头像框左上角) -> 只有位置、还没认人的 Recognized。"""
    k = frame_scale(frame)
    x, y = card_click_point(frame, column_x, top, layout)
    return Recognized('', -1.0, x=x, y=y, size=layout.sizes[0], card_left=column_x * k, card_top=top * k)


def no_fatigue(_frame, _card_left, _card_top):
    """海墟没有疲劳: 给 find_card / unknown_cards 的 insufficient 用。"""
    return False


def unknown_cards(frame, names, library, element=None, insufficient=card_insufficient, layout=TOWER_LIST):
    """这屏里认不出是谁的卡(不在队里、疲劳够): 穿着素材里没有的皮肤, 或者素材里还没有这个角色。
    element 给了就跳过元素图标明摆着是别的元素的卡(漂泊者的卡是他现在的形态)。
    insufficient: 看疲劳够不够的办法(深塔 card_insufficient, 矩阵 card_exhausted, 海墟 no_fatigue)。
    返回 [Recognized]: 位置按网格; name/score 是最像的那个(分不够才算认不出)。"""
    result = []
    for column_x, top in list_cards(frame, layout):
        if is_selected_card(frame, column_x, top, layout):
            continue
        card = card_at(frame, column_x, top, layout)
        if insufficient(frame, card.card_left, card.card_top):
            continue
        if element is not None:
            got = card_element(frame, card)
            if got is not None and got != element:
                continue
        found = identify_card_at(frame, column_x, top, names, library, layout=layout)
        if found is not None:
            if found.score >= CARD_MIN_SCORE and found.margin >= CARD_MIN_MARGIN:
                continue
            card.name, card.score = found.name, found.score
            card.runner_up, card.runner_up_score = found.runner_up, found.runner_up_score
        result.append(card)
    return result


def card_crop(frame, card, layout=TOWER_LIST):
    """卡的头像框那一块(普通卡的大小)缩成 128 见方, 存成学到的卡面用; 被画面边切掉了返回 None。"""
    k = frame_scale(frame)
    left, top = int(round(card.card_left)), int(round(card.card_top))
    size = int(round(layout.sizes[0] * k))
    if left < 0 or top < 0:
        return None
    crop = frame[top:top + size, left:left + size]
    if crop.shape[0] != size or crop.shape[1] != size:
        return None
    return cv2.resize(crop, (LEARNED_SIZE, LEARNED_SIZE), interpolation=cv2.INTER_AREA)


def _coarse_peaks(frame, target, library, layout=TOWER_LIST):
    """目标角色在角色列表里的候选位置 [(分, 列 x, 头像顶 y)](2560 下, 已对到固定的列, 分高的在前)。"""
    k, scale = frame_scale(frame), match_scale(frame)
    coarse, (left, top) = _region(frame, *layout.box, scale=scale)
    peaks = []
    for size in layout.sizes:
        for template in library.templates(target, max(8, int(round(size * k * scale))), layout.kind):
            result = _match(coarse, template)
            if result is None:
                continue
            span = template[0].shape[0]
            for _ in range(COARSE_PEAKS):
                _, value, _, (px, py) = cv2.minMaxLoc(result)
                if value < max(SELECTED_MIN_SCORE - 0.1, template.floor):
                    break
                result[max(0, py - span // 2):py + span // 2 + 1, max(0, px - span // 2):px + span // 2 + 1] = -1
                ref_x, ref_y = (left + px / scale) / k, (top + py / scale) / k
                column = _column_of(ref_x, size, layout)
                if column is not None:
                    shift = (size - layout.sizes[0]) / 2
                    peaks.append((float(value), layout.columns[column], ref_y + shift))
    peaks.sort(key=lambda item: -item[0])
    unique = []
    for peak in peaks:
        if not any(peak[1] == other[1] and abs(peak[2] - other[2]) < 40 for other in unique):
            unique.append(peak)
    return unique


def find_card(frame, target, names, library, insufficient=card_insufficient, layout=TOWER_LIST):
    """角色列表里找 target 的卡; 找到返回 Recognized(x/y 是点击点, selected = 在队里, insufficient = 疲劳不够),
    没有返回 None。names: 拿来比「那格最像谁」的角色, 给全部头像(HeadLibrary.all_names)。
    insufficient: 看疲劳够不够的办法(深塔 card_insufficient, 矩阵 card_exhausted, 海墟 no_fatigue)。

    半分辨率整片找目标的前几个峰, 对到固定的列上; 每个峰: 带金框的先钉准位置再在 ±6 像素里比所有候选角色,
    没金框的在附近(上下 ±32)比, 网格(list_cards)上附近有卡就在卡的准位置再比一次, 取好的那个
    (细比也是半分辨率, 只按峰的位置比会差 1 像素; 穿皮肤的卡分本来就低, 差这 1 像素就掉到门槛下)。
    目标得是那一格最像的、分够、比第二像的高出一截。只认整张头像都露出来的卡(滚到一半被切掉的模板放不下)。"""
    if not library.has(target):
        return None
    names = list(dict.fromkeys([target, *names]))
    grid = None
    best = None
    for _value, column_x, top in _coarse_peaks(frame, target, library, layout):
        if is_selected_card(frame, column_x, top, layout):
            pinned = pin_selected_top(frame, column_x, top, layout=layout)
            if pinned is None:
                continue
            found = identify_card_at(frame, column_x, pinned, names, library,
                                     pad_x=SELECTED_PAD, pad_y=SELECTED_PAD, layout=layout)
            if found is None:
                continue
            found.selected = True
            tries = [(found, found.score >= SELECTED_MIN_SCORE and found.margin >= SELECTED_MIN_MARGIN)]
        else:
            if grid is None:
                grid = list_cards(frame, layout)
            tops = [top] + [other for other_x, other in grid
                            if other_x == column_x and other != top and abs(other - top) <= REFINE_PAD_Y]
            tries = [(found, _plain_card_good(frame, found, target, insufficient))
                     for found in (identify_card_at(frame, column_x, start, names, library, layout=layout)
                                   for start in tops)
                     if found is not None]
        for found, good in tries:
            if good and found.name == target and (best is None or found.score > best.score):
                best = found
    if best is not None:
        best.insufficient = insufficient(frame, best.card_left, best.card_top)
    return best


def _plain_card_good(frame, found, target, insufficient):
    """没金框的卡认得够不够准; 疲劳不够的灰卡分低一点也认。"""
    if found.score >= CARD_MIN_SCORE and found.margin >= CARD_MIN_MARGIN:
        return True
    return (found.name == target and found.score >= INSUFFICIENT_MIN_SCORE
            and found.margin >= INSUFFICIENT_MIN_MARGIN and insufficient(frame, found.card_left, found.card_top))


def scan_cards(frame, names, library, insufficient=card_exhausted, layout=TOWER_LIST):
    """这屏角色列表里整张露出来的卡各是谁(矩阵读疲劳用): [Recognized], 认不准的 name 是 ''。
    selected = 在队里(金框), insufficient = 疲劳用光(矩阵的红「⚡0」)。灰掉的卡数不出来(list_cards, 12-09 实机
    疲劳用光的都灰着排在列表最后): 任务从头翻到尾读完以后, 列表上没看到的人记成用光。"""
    spots = [(column_x, top, True) for column_x, top in selected_cards(frame, layout)]
    for column_x, top in list_cards(frame, layout):
        if not any(column_x == other_x and abs(top - other_top) < 40 for other_x, other_top, _ in spots):
            spots.append((column_x, top, is_selected_card(frame, column_x, top, layout)))
    result = []
    for column_x, top, selected in sorted(spots, key=lambda item: (round(item[1] / 40), item[0])):
        if selected:
            found = identify_card_at(frame, column_x, top, names, library, pad_x=SELECTED_PAD, pad_y=SELECTED_PAD,
                                     layout=layout)
            good = found is not None and found.score >= SELECTED_MIN_SCORE and found.margin >= SELECTED_MIN_MARGIN
        else:
            found = identify_card_at(frame, column_x, top, names, library, layout=layout)
            good = found is not None and found.score >= CARD_MIN_SCORE and found.margin >= CARD_MIN_MARGIN
        card = card_at(frame, column_x, top, layout)  # 认不出的卡留在网格位置上
        exhausted = insufficient(frame, card.card_left, card.card_top)
        if not good and found is not None and exhausted:  # 灰卡分低一点也认
            good = found.score >= INSUFFICIENT_MIN_SCORE and found.margin >= INSUFFICIENT_MIN_MARGIN
        if good:
            card = found
        card.selected = selected
        card.insufficient = exhausted
        result.append(card)
    return result


def read_preview(frame, names, library, centers=PREVIEW_CENTERS):
    """右下角预览一二三号位各是谁: [Recognized 或 None] ×3; 认不准(空位、分低、和别人分不开)的是 None。
    centers: 三个圆心(2560 下), 矩阵队伍页给 TEAM_CIRCLES。"""
    k, scale = frame_scale(frame), match_scale(frame)
    result = []
    for cx, cy in centers:
        region, (left, top) = _region(frame, cx - PREVIEW_RADIUS, cy - PREVIEW_RADIUS,
                                      cx + PREVIEW_RADIUS, cy + PREVIEW_RADIUS, scale=scale)
        ranked = _rank(region, names, library, PREVIEW_SIZES, 'preview', k * scale)
        if not ranked:
            result.append(None)
            continue
        score, name, size, (dx, dy) = ranked[0]
        runner = ranked[1] if len(ranked) > 1 else (-1.0, '', 0, (0, 0))
        found = Recognized(name, score, runner[1], runner[0],
                           x=left + dx / scale + size * k / 2, y=top + dy / scale + size * k / 2, size=size)
        result.append(found if score >= PREVIEW_MIN_SCORE and found.margin >= PREVIEW_MIN_MARGIN else None)
    return result


def preview_names(preview):
    return tuple(item.name if item is not None else None for item in preview)


def read_record_team(frame, floor, names, library):
    """深塔层列表上这层现在的记录是谁打的: 认准了的类名(空位、认不准的不在里面)。names 给得越少越快。"""
    k, scale = frame_scale(frame), match_scale(frame)
    found = []
    for cx in RECORD_XS:
        region, _origin = _region(frame, cx - RECORD_RADIUS, RECORD_YS[floor] - RECORD_RADIUS,
                                  cx + RECORD_RADIUS, RECORD_YS[floor] + RECORD_RADIUS, scale=scale)
        ranked = _rank(region, names, library, RECORD_SIZES, 'record', k * scale)
        runner = ranked[1][0] if len(ranked) > 1 else 0.0
        if ranked and ranked[0][0] >= RECORD_MIN_SCORE and ranked[0][0] - runner >= RECORD_MIN_MARGIN:
            found.append(ranked[0][1])
    return tuple(found)


# 队伍页圆里有人、但认不出是谁(素材里没有这个角色)
UNKNOWN_MEMBER = '?'


def circle_filled(frame, center, radius=CIRCLE_PROBE_RADIUS):
    """矩阵队伍页的一个圆里有没有人: 空位是一片均匀的深灰(中间一个「+」, 躲开), 有头像的亮度起伏大。"""
    k = frame_scale(frame)
    cx, cy = center
    region, (left, top) = _region(frame, cx - radius, cy - radius, cx + radius, cy + radius, scale=1)
    if region.size == 0:
        return False
    value = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)[..., 2].astype(np.float32)
    ys, xs = np.mgrid[0:region.shape[0], 0:region.shape[1]]
    px, py = xs + left - cx * k, ys + top - cy * k
    cross = BUFF_CROSS_HALF * 1.2 * k
    ring = (px ** 2 + py ** 2 <= (radius * k) ** 2) & (np.abs(px) > cross) & (np.abs(py) > cross)
    return bool(ring.any()) and float(value[ring].std()) >= CIRCLE_FILLED_STD


def read_team_circles(frame, names, library):
    """矩阵队伍页三个圆头像(一二三号位): (类名 / None = 空位 / UNKNOWN_MEMBER = 有人但认不出) ×3。"""
    preview = read_preview(frame, names, library, centers=TEAM_CIRCLES)
    result = []
    for center, item in zip(TEAM_CIRCLES, preview):
        if item is not None:
            result.append(item.name)
        else:
            result.append(UNKNOWN_MEMBER if circle_filled(frame, center) else None)
    return tuple(result)


def buff_slot_filled(frame):
    """矩阵队伍页右边的增幅回路格子选了没有: 空的只有中间一个「+」, 选了的是一个白色图标。"""
    k = frame_scale(frame)
    x1, y1, x2, y2 = BUFF_SLOT_BOX
    region, (left, top) = _region(frame, x1, y1, x2, y2, scale=1)
    if region.size == 0:
        return False
    bright = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)[..., 2] > 170
    ys, xs = np.mgrid[0:region.shape[0], 0:region.shape[1]]
    cx, cy = (x1 + x2) / 2 * k - left, (y1 + y2) / 2 * k - top
    off_cross = (np.abs(xs - cx) > BUFF_CROSS_HALF * k) & (np.abs(ys - cy) > BUFF_CROSS_HALF * k)
    return bool(off_cross.any()) and float(bright[off_cross].mean()) >= BUFF_FILLED_MIN


def buff_pending(frame):
    """增幅回路页点中了(还没确认)第几张: 边框亮白的那张, 1~4; 都没有 None。"""
    k = frame_scale(frame)
    region, (left, _top) = _region(frame, 40, BUFF_BORDER_SPAN[0], REF_WIDTH - 40, BUFF_BORDER_SPAN[1], scale=1)
    if region.size == 0:
        return None
    columns = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).mean(axis=0)
    votes = [0] * len(BUFF_CARD_LEFTS)
    for index in np.flatnonzero(columns >= BUFF_PENDING_GRAY):
        x = (left + index) / k
        for card, card_left in enumerate(BUFF_CARD_LEFTS):
            if card_left - 10 <= x <= card_left + BUFF_CARD_WIDTH + 10:
                votes[card] += 1
                break
    best = max(range(len(votes)), key=lambda card: votes[card])
    return best + 1 if votes[best] else None


def buff_confirm_enabled(frame):
    """增幅回路页右下「确认」能点了没有(点中一张卡以后才从灰变白)。"""
    region, _origin = _region(frame, *BUFF_CONFIRM_REF, scale=1)
    return region.size > 0 and float(cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).mean()) >= BUFF_CONFIRM_ON


def list_signature(frame, layout=TOWER_LIST):
    """角色列表那块的缩略灰度图: 滚轮滚完和滚之前比, 差不多一样就是滚到头了。"""
    region, _origin = _region(frame, *layout.box, scale=1)
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (86, 100), interpolation=cv2.INTER_AREA).astype(np.int16)


def same_list(before, after, tolerance=3.0):
    if before is None or after is None or before.shape != after.shape:
        return False
    return float(np.abs(before - after).mean()) < tolerance


def plan_team_changes(current, target):
    """编队要怎么点: 返回 (先点掉的人, 再按顺序点上的人)。

    游戏规则(12-08 实机): 点一张选中的卡就把这人从队里拿掉, 那个号位空着; 点没选的卡填进最前面的空位。
    所以先把站错号位的人(和不要的人)点掉, 站对的不动, 再从一号位往后把空位按目标顺序填上。"""
    current = (list(current) + [None] * 3)[:3]
    target = list(target)[:3]
    remove = [name for slot, name in enumerate(current)
              if name is not None and (slot >= len(target) or target[slot] != name)]
    kept = [name if name is not None and name not in remove else None for name in current]
    add = [target[slot] for slot in range(len(target)) if kept[slot] is None]
    return remove, add


# ---------------- 共鸣模态切换面板 ----------------

def mode_label_box(slot):
    """面板上第 slot 张卡(0~2)写「共鸣模态·X」那行, 2560 下的 (x1, y1, x2, y2)。"""
    left = MODE_CARD_LEFTS[slot]
    x1, y1, x2, y2 = MODE_LABEL_BOX
    return left + x1, y1, left + x2, y2


def mode_icon_point(slot, side):
    """第 slot 张卡左(0)/右(1)那个模态图标的中心, 2560 下。"""
    return MODE_CARD_LEFTS[slot] + MODE_ICON_XS[side], MODE_ICON_Y


def mode_selected_side(frame, slot):
    """第 slot 张卡现在选的是左(0)还是右(1)那个模态: 选中那边底色发金; 分不出(没有模态条、两边差不多)返回 None。"""
    left = MODE_CARD_LEFTS[slot]
    ratios = []
    for x1, x2 in MODE_SIDE_XS:
        region, _origin = _region(frame, left + x1, MODE_SIDE_Y[0], left + x2, MODE_SIDE_Y[1], scale=1)
        ratios.append(_hsv_ratio(region, (MODE_GOLD_HSV,)) if region.size else 0.0)
    if max(ratios) < MODE_SIDE_MIN or abs(ratios[0] - ratios[1]) < MODE_SIDE_MIN:
        return None
    return 0 if ratios[0] > ratios[1] else 1


def matrix_mode_button_shown(frame):
    """矩阵编队页「前往」左边的 ✦ 按钮在不在(队里有双模态的人才有)。"""
    x, y = MATRIX_MODE_BUTTON
    region, _origin = _region(frame, x - MODE_DISC_HALF, y - MODE_DISC_HALF, x + MODE_DISC_HALF, y + MODE_DISC_HALF,
                              scale=1)
    return region.size > 0 and _hsv_ratio(region, (MODE_DISC_HSV,)) >= MODE_DISC_MIN


def parse_mode_label(text, choices):
    """OCR 出来的「共鸣模态·电磁」-> choices 里对上的那个模态名; 没对上 None。"""
    text = str(text or '').replace(' ', '')
    if '模态' in text:
        text = text.split('模态', 1)[1]
    return next((choice for choice in choices if choice in text), None)
