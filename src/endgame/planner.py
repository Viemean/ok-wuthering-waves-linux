"""配队: 按角色库从轴目录里挑队, 排进深塔每层 / 终焉矩阵每队 / 冥歌海墟上下半。

先给每份代码打分(evaluate), 同一支队的几份只留一份(best_per_team), 再按玩法分配:
- 深塔: 只排深境区(稳定区、实验区难度低, 不排)。每层一支队, 角色疲劳够就能跨层复用;
  从最难的层往下, 每层挑还用得起的最高分队。残响、回音之塔复写了的层不用打, 但那几层用的人照样扣疲劳。
  全自动分析(PlanOptions.tower_auto)看每层的怪和干扰, 要打的层放在一起排(tower_model)。
- 终焉矩阵: 稳态协议、奇点扩张的疲劳分开算, 各排各的; 每人一点疲劳(上一队), 奶位两点(MATRIX_TWO_STAMINA, 用户 12-11)。
  稳态协议默认挑 3 支不超疲劳、总分最高的;
  奇点扩张尽量多出队(用户 12-09 要的): 先在有轴的队、内置标准队里挑不超疲劳、总分最高的几队(auto_teams),
  剩下的人按定位凑(主C+副C+辅助), 一套凑不齐了(多半是辅助不够)三个一队凑数, 勾了的人基本都上
  (实打时按编队页读到的疲劳当场照这样挑, 见 matrix_run)。
  奇点扩张挑出来的队按出场顺序排(matrix_order, 用户 12-11 要的): 主C 命座低的先上垫分, 高命座的放后面, 分更高;
  稳态协议强的先上(强队一队就能全通, 不用垫分)。
  两个子模式都能加队、删队(PlanOptions.matrix_teams 定队数, 高链队一队就能打通稳态)。
  稳态协议是低难度的、会复写(用户 12-09 说的), 页面上默认不打: PlanOptions.matrix_stable 关着就不排稳态的队。
- 冥歌海墟: 页面上勾了的层(默认 9、10、11 层和无尽湍渊; 1~8 层勾了才排)每层上下半两支不重人的队,
  层和层之间能再用同样的人(没有疲劳)。上半进场协奏能量满, 自动只排内置代码; 下半和深塔一样轴能用。
  两半都能手选「原代码」或这队的轴(有的轴打得了上半)。
  每队带的信物一起挑(wastes_tokens, 按这队的伤害构成算谁乘得多): 难的层先挑, 金色、紫色每个一期 2 次;
  带上金色信物的队加一点分。全自动分析照深塔的规矩算一支队值多少(wastes_model)。
深塔、海墟排不上的位置也拿剩下的人凑数。凑数和按定位凑一样, 只在开了「没有现成的队时按定位凑」时用。
用户可以给每个位置挑人(PlanOptions.teams, 三个人): 用这队自动用的那份轴(轮椅轴优先, 见 _axis_key), 没有轴就内置代码打;
再给这格指定一份轴(PlanOptions.manual: 这队的某份轴, 或「原代码」NATIVE_PICK = 这队用内置代码)。
只指定了轴没挑人的(以前存的): 轴定了队; 只指定了「原代码」没挑人的: 不用轴, 用谁照样程序挑
(只在内置标准队、按定位凑的队里挑)。配队表「建议」那列是不算这些指定、程序自己排的(suggested_picks)。

分数(越高越先上; 用户 12-11 定的先后: 先标准队, 再主C命座高的, 最后才比轴):
    +3000  标准队(STANDARD_LINEUPS)。同一个主C有能用的标准队(有轴或内置代码)时, 换了人的下位替代队不加;
           按定位凑的、凑数的不加; 表里没有这个主C、没有主C的队不分标准替代, 照加
    +300   x 主C几链(队里有几个主C看最高的; 四星、常驻五星、漂泊者的链不算, 见 characters.CHEAP_CHAINS)
    类别   轮椅 100 / 普通 70 / 进阶椰果 60(默认不用) / 内置标准队 40 / 按定位凑的 10 / 凑数 5; 刷图轴不用
    +5     本地已经有这份代码(不用下载)
    +10    说明里写了这个玩法
    +0~10  角色越新越高(同一档里新角色的队先上, 强度大体跟着出场顺序走)
    +3     按定位凑的队里主C副C同元素
    +0~39  命座加分(CHAIN_BONUS, 链不算的人不加)
    -15    每条硬性命座没填(填了又不够 → 不用这份)
    -5     每条作者样本命座比你填的高
后面这几项加起来不到 300, 所以前两档说了算; 海墟的信物加分、抗性扣分也只在同一档里换队。

玩法规则(疲劳、层数、信物)在下面的表里: 深塔的疲劳(每人 10 点)、每层消耗、复写规则 12-08 在游戏里核对过;
矩阵 12-09 按攻略站(wuthering.th.gl 矩阵叠兵)和用户截图核对: 每次出战扣 1 点疲劳, 0 点不能上, 稳态和奇点分开算;
奇点里每人初始 1 或 2 点(截图里两种都有, 规则没查到), 以编队页卡上的 ⚡ 为准。海墟 12-09 实机核对(层数、上下半能量、信物次数)。
数值以游戏内为准。
这些出处只记在这里, 不写到页面上(页面只放操作要用的字)。
实跑时以编队界面读到的剩余疲劳为准, 每层重排(plan_tower 的 fatigue 参数)。
"""
import itertools
import math
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache

from src.char.BaseChar import CharType, Elements
from src.char.CustomCharLoader import normalize_team
from src.endgame.axis_catalog import (
    KIND_ADVANCED, KIND_FARM, KIND_FILL, KIND_GENERIC, KIND_NATIVE, KIND_NORMAL, KIND_OWN, KIND_WHEELCHAIR, MODE_LABELS,
    MODE_MATRIX, MODE_TOWER, MODE_WASTES, SOURCE_GENERIC, SOURCE_WORKSHOP, AxisEntry, default_order,
    is_standard_lineup, name_key, version_key,
)
from src.endgame import wastes_tokens
from src.endgame.characters import (
    CHEAP_CHAINS, DUAL_MODES, ELEMENT_ZH, RELEASE_AFTER, ROLE_ZH, ROVER, ROVER_FORM_ZH, ROVER_FORMS, all_characters,
    matrix_stamina, member_zh, rover_role, team_zh,
)

KIND_SCORES = {
    KIND_WHEELCHAIR: 100,
    KIND_NORMAL: 70,
    KIND_ADVANCED: 60,
    KIND_NATIVE: 40,
    KIND_GENERIC: 10,
    KIND_FILL: 5,
}
LOCAL_BONUS = 5
MODE_BONUS = 10
NEWNESS_BONUS = 10
GENERIC_ELEMENT_BONUS = 3
CHAIN_UNKNOWN_PENALTY = 15
SAMPLE_SHORT_PENALTY = 5
# 先后的两档(用户 12-11): 标准队先上, 同一档里主C命座高的先上。下面的类别、命座加分等加起来不到 CORE_CHAIN_WEIGHT,
# 主C 差一链就比它们都大; 主C 6 链也不到 STANDARD_WEIGHT
STANDARD_WEIGHT = 3000
CORE_CHAIN_WEIGHT = 300
# 命座加分: 队里每人每一链加分, 主C 的链最值钱; 没填命座按 0 链算, 四星、常驻五星、漂泊者的链不算(CHEAP_CHAINS)。
# 主C的链已经在上面那一档里, 这里只在主C命座一样的队之间分先后(副C、辅助几链)
CHAIN_BONUS = {CharType.MAIN_DPS: 3.0, CharType.SUB_DPS: 2.0, CharType.HEALER: 1.5}
MIN_WORKSHOP_DESCRIPTION = 6

# ---------------- 玩法规则表(以游戏内为准) ----------------

TOWER_LEFT, TOWER_RIGHT, TOWER_MIDDLE = 'left', 'right', 'middle'
# 游戏里的名字(12-08 实机): 左边残响之塔、中间深境之塔、右边回音之塔
TOWER_LABELS = {TOWER_LEFT: '残响之塔', TOWER_RIGHT: '回音之塔', TOWER_MIDDLE: '深境之塔'}
TOWER_ORDER = (TOWER_LEFT, TOWER_RIGHT, TOWER_MIDDLE)
# 深境区每个角色的疲劳, 打一层扣一次, 不会自己恢复(重置那层能返还)。漂泊者四种形态在编队里是同一张卡、同一份疲劳
TOWER_FATIGUE = 10
# 每层扣多少(12-08 游戏里逐层看过): 残响/回音之塔 1~4 层 1/2/3/4 点, 深境之塔每层 5 点
TOWER_FLOOR_COSTS = {
    TOWER_LEFT: {1: 1, 2: 2, 3: 3, 4: 4},
    TOWER_RIGHT: {1: 1, 2: 2, 3: 3, 4: 4},
    TOWER_MIDDLE: {1: 5, 2: 5, 3: 5, 4: 5},
}
# 复写(游戏内说明): 上期结算时印记够 30、残响和回音之塔 1~3 层都满印记, 新一期这两座塔的 1~3 层自动用上期
# 同样的阵容复写(够 24 印记、1~2 层满印记时复写 1~2 层)。复写的层不用打, 但那几层的人照样扣疲劳;
# 复写的队常是一两个人(实机见过单人、双人)。值 = 复写到第几层, 0 = 没复写 / 想全部重打
COPY_NONE, COPY_TO_2, COPY_TO_3 = 0, 2, 3
COPY_LABELS = {
    COPY_TO_3: '残响、回音之塔 1~3 层已复写(只打这两座的第 4 层和深境之塔)',
    COPY_TO_2: '残响、回音之塔 1~2 层已复写(打这两座的 3、4 层和深境之塔)',
    COPY_NONE: '没复写 / 全部重打(12 层都打)',
}
COPY_TOWERS = (TOWER_LEFT, TOWER_RIGHT)

# 终焉矩阵: 稳态协议最多 3 队。稳态和奇点的疲劳分开算, 每次出战扣 1 点; 配队表里每人先只排一次,
# 奇点里 2 点疲劳的人能再上一次, 打的时候按卡上读到的当场挑(matrix_run.choose_team)
MATRIX_STABLE_TEAMS = 3
MATRIX_STABLE, MATRIX_SINGULARITY = 'stable', 'singularity'
MATRIX_LABELS = {MATRIX_STABLE: '稳态协议', MATRIX_SINGULARITY: '奇点扩张'}

# 冥歌海墟(12-09 实机): 禁忌海域 1~6 层(常驻), 再生海域 7~11 层(每期刷新, 复写到第 8 层, 一般从第 9 层打),
# 最后是无尽湍渊(按分算, 信物不限次数)。打哪几层页面上勾, 默认 9、10、11 层和无尽湍渊。
# 每层上半、下半各一支队, 同一层两队不重人; 海墟没有疲劳, 换一层能再用同样的人。
# 上半进场协奏能量是满的(不少自定义轴的启动轴对不上): 自动(没挑人, 或挑了人没指定轴)排内置代码;
# 手选了轴照用, 不提示(有的轴打得了上半, 用户 12-09 要两半都能选)。
# 下半进场共鸣能量满, 和深塔/矩阵一样, 轴能用。信物见 wastes_tokens。
WASTES_UPPER, WASTES_LOWER = 'upper', 'lower'
WASTES_HALVES = (WASTES_UPPER, WASTES_LOWER)
WASTES_LABELS = {WASTES_UPPER: '上半', WASTES_LOWER: '下半'}
WASTES_ENDLESS = 'endless'
WASTES_LEVELS = tuple(range(1, 12))  # 1~6 禁忌海域, 7~11 再生海域
WASTES_ALL_LEVELS = WASTES_LEVELS + (WASTES_ENDLESS,)
WASTES_DEFAULT_LEVELS = (9, 10, 11, WASTES_ENDLESS)  # 前 8 层(复写的、常驻的)勾了才排
WASTES_GOLD_BONUS = 10  # 按配队表: 这层带上金色信物(对这队有用才挑它): 差不多的两支队先挑它
WASTES_RESIST_PENALTY = 30  # 按配队表: 这半场的怪抗这队主C的属性(打本时读到的)
# 一半以上的怪抗主C的属性才算逆抗性(扣上面的分 / 全自动分析扣 RESISTED); 「怪物特性」写了抗性的半场是全抗。
# 无尽湍渊这种写「无」的半场怪各是各的属性(放大镜里看), 用户 12-21: 抗冰的怪多就别上冰队, 抗暗的只有一只上暗队问题不大
WASTES_MAJORITY = 0.5

# 挑互不重人的几支队: 限了队数时只在分最高的这么多支里搜(再往后都是按定位凑的, 差别不大);
# 最多试这么多步, 超了用试过的里最好的(第一条路就是一队队挑最强的, 不会比那差)
PACK_POOL = 60
PACK_BUDGET = 4000
COUNT_WEIGHT = 1e6  # 先比能出几队, 再比分(比几十队的总分都大)
ROLE_ORDER = (CharType.MAIN_DPS, CharType.SUB_DPS, CharType.HEALER)
# 凑数一轮轮给每队挑一个人: 第一轮先挑主C(没了挑副C, 再没了挑辅助), 第二轮先挑副C, 第三轮先挑辅助
FILL_ROUNDS = (
    (CharType.MAIN_DPS, CharType.SUB_DPS, CharType.HEALER),
    (CharType.SUB_DPS, CharType.MAIN_DPS, CharType.HEALER),
    (CharType.HEALER, CharType.SUB_DPS, CharType.MAIN_DPS),
)


# ---------------- 打分 ----------------

@dataclass
class PlanOptions:
    allow_advanced: bool = False  # 进阶/椰果轴也用
    allow_generic: bool = True  # 没有现成的队时按定位凑
    tower_copy: int = COPY_NONE  # 深塔残响、回音之塔复写到第几层
    copy_teams: dict = field(default_factory=dict)  # 复写的层上期是谁打的 {塔: {层号: (类名, …)}}, 没填的不扣
    manual: dict = field(default_factory=dict)  # 用户指定 {slot_id(位置): axis_id(轴) 或 NATIVE_PICK}; 没指定的自动排
    teams: dict = field(default_factory=dict)  # 用户挑的人 {slot_id(位置): team_value(三个人)}; 轴照 manual 或这队自动用的那份
    matrix_teams: dict = field(default_factory=dict)  # 矩阵每个子模式排几队 {子模式: 队数}; 没有 = 稳态 3 队, 奇点能凑几队凑几队
    matrix_stable: bool = True  # 排不排稳态协议(会复写, 页面上默认不打, 见 settings.OPTIONS_DEFAULT)
    wastes_levels: tuple = WASTES_DEFAULT_LEVELS  # 海墟排哪几层(层号, 无尽湍渊是 WASTES_ENDLESS)
    wastes_tokens: dict = field(default_factory=dict)  # 海墟每格带哪个信物 {slot_id: 全名}; 没有 = 自动挑
    wastes_gold: tuple = ()  # 本期金色信物从左到右 ((游戏里的名字, 说明), …)(打本时读到的 / 内置的); 没有 = 不知道
    wastes_resist: dict = field(default_factory=dict)  # 海墟每格的怪抗什么属性 {slot_id: (属性, …)}(打本时读到的)
    # 「怪物特性」写「无」的格(无尽湍渊)每只怪的属性 {slot_id: (wastes_run.Monster, …)}(打本时在放大镜里读到的)
    wastes_monsters: dict = field(default_factory=dict)
    wastes_features: dict = field(default_factory=dict)  # 海墟每格的海域特性原文 {slot_id: 原文}(打本时读到的)
    wastes_uses: dict = field(default_factory=dict)  # 这期金色、紫色信物还剩几次 {全名: 次数}(打本时在信物一览读到的); 没读到的按 2 次
    # 全自动分析: 深塔怪的抗性、主C命座、疲劳一起算, 要打的层放在一起排(tower_model); 海墟照同样的规矩挑队(wastes_model)
    tower_auto: bool = False
    rover_form: Elements | None = None  # 漂泊者现在是哪个形态(打本时在角色列表上读到的): 要别的形态的队不排
    tower_effects: dict = field(default_factory=dict)  # 深塔每层的怪和深境干扰 {slot_id: tower_run.FloorEffect}(打本时读到的)


@dataclass
class Candidate:
    """一份代码在某个玩法下能不能用、多少分、按什么号位上。"""
    entry: AxisEntry
    score: float = 0.0
    order: tuple = ()  # 一二三号位
    warnings: tuple = ()  # 会影响打不打得过: 命座没填、号位没认出来
    hints: tuple = ()  # 只是提示: 作者样本、校正表里的备注
    excluded: str = ''  # 不能用的原因; 空 = 能用
    core_chain: int = 0  # 主C几链(core_chain), 已经算在分里; 矩阵出场顺序按它
    standard: bool = False  # 标准队(_mark_standard 定的, 已经算在分里; 只有配队时一起排的候选才有)
    # 同一作者同一队同一类(包名也一样)还有版本更新的一份、标题不一样(_prepare 定的): 列在可选里给手选, 自动不挑它
    superseded: bool = False

    @property
    def usable(self):
        return not self.excluded

    @property
    def members(self):
        return self.entry.members

    @property
    def team_key(self):
        return self.entry.team_key


@lru_cache(maxsize=1)
def release_rank():
    """角色登记顺序(大体就是出场顺序, 对不上的照 characters.RELEASE_AFTER 挪) -> 0~1, 越新越大。"""
    from src.char.CharFactory import char_dict
    order = []
    for info in char_dict.values():
        name = info['cls'].__name__
        if name not in order:
            order.append(name)
    for name, before in RELEASE_AFTER.items():
        if name in order and before in order:
            order.remove(name)
            order.insert(order.index(before) + 1, name)
    last = max(len(order) - 1, 1)
    return {name: index / last for index, name in enumerate(order)}


def newness(members):
    rank = release_rank()
    values = [rank.get(name, 0.0) for name in members]
    return sum(values) / len(values) if values else 0.0


def member_profile(name, rover_form=None):
    """(定位, 元素); 漂泊者跟着形态走, 没认出形态时元素不知道。认不出的人返回 (None, None)。"""
    if name == ROVER:
        return rover_role(rover_form), rover_form
    info = all_characters().get(name)
    return (info.role, info.element) if info is not None else (None, None)


def team_element(members, rover_form=None):
    """队伍的输出元素: 主C的元素; 没有主C或主C元素不定时取队里最多的元素。"""
    elements = []
    for name in members:
        role, element = member_profile(name, rover_form)
        if element is None:
            continue
        if role == CharType.MAIN_DPS:
            return element
        elements.append(element)
    if not elements:
        return None
    return max(set(elements), key=lambda element: (elements.count(element), -int(element)))


def _generic_bonus(members, rover_form=None):
    by_role = {}
    for name in members:
        role, element = member_profile(name, rover_form)
        if role is not None:
            by_role.setdefault(role, element)
    main, sub = by_role.get(CharType.MAIN_DPS), by_role.get(CharType.SUB_DPS)
    if main is not None and main == sub:
        return GENERIC_ELEMENT_BONUS
    return 0


def evaluate(entry, roster, mode, options=None):
    """这份代码在 mode 下的分数和提示; 不能用时 excluded 写原因。"""
    options = options or PlanOptions()
    candidate = Candidate(entry=entry, order=default_order(entry.members, entry.positions))
    form = entry.rover_form
    missing = [name for name in entry.members if not roster.has(name, form)]
    if missing:
        candidate.excluded = f'没有{team_zh(missing, form)}'
        return candidate
    if ROVER in entry.members and form is not None and options.rover_form not in (None, form):
        candidate.excluded = f'漂泊者现在是{ROVER_FORM_ZH.get(options.rover_form, "别的形态")}'
        return candidate
    if entry.kind == KIND_FARM:
        candidate.excluded = '刷图轴(4C/速刷), 打本不用'
        return candidate
    if entry.source == SOURCE_WORKSHOP and len(entry.description.strip()) < MIN_WORKSHOP_DESCRIPTION:
        # 工坊里有说明只写了「3」「11」的测试包
        candidate.excluded = '说明太少, 看不出是什么轴'
        return candidate
    if entry.kind == KIND_ADVANCED and not options.allow_advanced:
        candidate.excluded = '进阶/椰果轴, 没开「允许进阶轴」'
        return candidate
    if entry.kind in (KIND_GENERIC, KIND_FILL) and not options.allow_generic:
        candidate.excluded = '没开「按定位凑队」'
        return candidate
    warnings, hints = [], []
    score = KIND_SCORES.get(entry.kind, 0)
    if entry.runs_custom_code and entry.local_folder:
        score += LOCAL_BONUS
    if mode in entry.modes:
        score += MODE_BONUS
    score += NEWNESS_BONUS * newness(entry.members)
    if entry.kind in (KIND_GENERIC, KIND_FILL):
        score += _generic_bonus(entry.members, form)
    if entry.kind == KIND_FILL:
        short = missing_roles(entry.members, form)
        if short:
            hints.append(f'{"、".join(short)}不够了, 剩下的人凑一队')
    candidate.core_chain = core_chain(entry.members, roster, form)
    score += CORE_CHAIN_WEIGHT * candidate.core_chain
    score += chain_bonus(entry.members, roster, form)
    for name, need in sorted(entry.chain_reqs.items()):
        have = roster.chain(name, form)
        if have is None:
            score -= CHAIN_UNKNOWN_PENALTY
            warnings.append(f'需{need}链{member_zh(name, form)}(没填命座)')
        elif have < need:
            candidate.excluded = f'需{need}链{member_zh(name, form)}, 你是{have}链'
            return candidate
    for name, sample in sorted(entry.chain_samples.items()):
        have = roster.chain(name, form)
        if have is not None and have < sample:
            score -= SAMPLE_SHORT_PENALTY
            hints.append(f'作者样本{sample}链{member_zh(name, form)}, 你是{have}链')
    if entry.runs_custom_code and not entry.positions:
        warnings.append('说明里没认出号位, 按辅助→副C→主C排的, 开打前对一下说明')
    if entry.runs_custom_code and ROVER in entry.members and form is None:
        warnings.append('说明里没认出漂泊者用哪个形态, 开打前对一下说明')
    modes = entry.play_modes
    for name in entry.members:
        if name in DUAL_MODES and name not in modes:
            hints.append(f'{member_zh(name)}用哪个模态定不下来, 自动编队不切(按游戏里现在的)')
    if entry.note:
        hints.append(entry.note)
    candidate.score = score
    candidate.warnings = tuple(warnings)
    candidate.hints = tuple(hints)
    return candidate


def missing_roles(members, rover_form=None):
    """队里缺哪种定位: ['辅助'] 这样; 主C、副C、辅助都有返回空。"""
    roles = {member_profile(name, rover_form)[0] for name in members}
    return [ROLE_ZH[role] for role in ROLE_ORDER if role not in roles]


def counted_chain(name, roster, rover_form=None):
    """配队排先后看的命座: 没填按 0; 四星、常驻五星、漂泊者(CHEAP_CHAINS)几链都按 0。"""
    if name in CHEAP_CHAINS:
        return 0
    return roster.chain(name, rover_form) or 0


def chain_bonus(members, roster, rover_form=None):
    """命座加分: 每人 链数 x 定位权重(主C 3、副C 2、辅助和认不出的 1.5); 链数按 counted_chain。"""
    total = 0.0
    for name in members:
        role, _element = member_profile(name, rover_form)
        total += CHAIN_BONUS.get(role, CHAIN_BONUS[CharType.HEALER]) * counted_chain(name, roster, rover_form)
    return total


def team_carries(members, rover_form=None):
    """队里的主C(漂泊者不算, 他跟着别人的队走); 没有主C的队(两个副C)返回空。"""
    return tuple(name for name in members
                 if name != ROVER and member_profile(name, rover_form)[0] == CharType.MAIN_DPS)


def core_chain(members, roster, rover_form=None):
    """队伍命座: 主C几链(几个主C看最高的; 没有主C的看副C)。链数按 counted_chain, 6 链四星主C的队算 0。"""
    roles = {name: member_profile(name, rover_form)[0] for name in members}
    pool = [name for name, role in roles.items() if role == CharType.MAIN_DPS] \
        or [name for name, role in roles.items() if role == CharType.SUB_DPS]
    return max((counted_chain(name, roster, rover_form) for name in pool), default=0)


MAKESHIFT_KINDS = (KIND_GENERIC, KIND_FILL, KIND_OWN)  # 程序凑的、自己挑的: 不算标准队


def _mark_standard(candidates):
    """给一起排的候选定标准队(standard), 标准队加 STANDARD_WEIGHT 分。
    阵容在 STANDARD_LINEUPS 里的是标准队; 按定位凑的、凑数的不是; 别的队看主C: 有主C已经有能用的标准队
    (候选里有它的轴或内置代码)的是下位替代, 不是标准队; 剩下的(表里没写这个主C、标准队的人没勾、
    没有主C的队)分不出来, 都当标准队, 不往后压。"""
    listed = {id(candidate): candidate.entry.kind not in MAKESHIFT_KINDS
              and is_standard_lineup(candidate.members, candidate.entry.rover_form) for candidate in candidates}
    covered = {name for candidate in candidates if listed[id(candidate)]
               for name in team_carries(candidate.members, candidate.entry.rover_form)}
    for candidate in candidates:
        if candidate.entry.kind in MAKESHIFT_KINDS:
            candidate.standard = False
        else:
            candidate.standard = listed[id(candidate)] or covered.isdisjoint(
                team_carries(candidate.members, candidate.entry.rover_form))
        if candidate.standard:
            candidate.score += STANDARD_WEIGHT


def generic_entries(roster):
    """按定位凑的队: 有的角色里 主C + 副C + 辅助 的每种组合, 内置代码打。漂泊者每个有的形态各算一个人选。"""
    infos = all_characters()
    units = []  # (类名, 漂泊者形态, 定位)
    for name in sorted(roster.owned_classes(), key=str.casefold):
        if name == ROVER:
            units += [(name, form, rover_role(form)) for form in roster.owned_rover_forms()]
        elif name in infos:
            units.append((name, None, infos[name].role))
    by_role = {role: [unit for unit in units if unit[2] == role] for role in CharType}
    entries = []
    for picked in itertools.product(by_role[CharType.MAIN_DPS], by_role[CharType.SUB_DPS],
                                    by_role[CharType.HEALER]):
        names = [unit[0] for unit in picked]
        if len(set(names)) < len(names):  # 两种形态的漂泊者不能同队
            continue
        form = next((unit[1] for unit in picked if unit[1] is not None), None)
        entries.append(AxisEntry(members=normalize_team(names), source=SOURCE_GENERIC, kind=KIND_GENERIC,
                                 name='按定位凑的', rover_form=form))
    return entries


def _local_key(candidate):
    entry = candidate.entry
    return version_key(entry.version), entry.local_folder is not None, entry.is_live, entry.timestamp


def team_form_key(entry):
    """同一支队: 同样三个人; 有漂泊者的还要同一个形态。风主和光主的轴(按定位凑的也是每个形态一份)各是各的队,
    不能互相顶掉: 不然只剩下分高的那个形态, 打本时漂泊者是另一个形态, 这队就整个没了(矩阵 can_field 不让上)。"""
    return entry.team_key, entry.rover_form if ROVER in entry.members else None


def _newest_versions(candidates, by_title=False):
    """同一作者同一支队同一类的轴只留最新版本(工坊同一条轴常有好几个版本; 本地版本更新的话留本地)。

    by_title: 说明第一行(标题)不一样的算不同的轴, 各留各的最新版。包名多半就是三个人的类名(导出窗口默认填的),
    同一作者同一队的几条不同的轴包名一样(楽山的绯洛穗 4R22居 1.0.0 / 启动5居循环4居 1.0.1 / 启动3居循环4居 1.1.1),
    只看包名会只剩版本号最大的那份。给手选的列表用这个; 自动排还是只看包名(挑的跟以前一样)。"""
    newest, rest = {}, []
    for candidate in candidates:
        entry = candidate.entry
        if not entry.runs_custom_code or not entry.name.strip():
            rest.append(candidate)
            continue
        key = (team_form_key(entry), name_key(entry.name), name_key(entry.author), entry.kind)
        if by_title:
            key += (name_key(entry.title),)
        if key not in newest or _local_key(candidate) > _local_key(newest[key]):
            newest[key] = candidate
    return rest + list(newest.values())


def _rank_key(candidate):
    entry = candidate.entry
    return (round(candidate.score, 6), entry.local_folder is not None, entry.timestamp,
            version_key(entry.version), entry.team_key)


def _axis_key(candidate):
    """同一支队的几份轴挑哪份: 先看类型, 轮椅 > 普通 > 进阶/椰果 > 内置代码 > 按定位凑(KIND_SCORES 的顺序);
    同类型再比分(说明写了这个本、本地有、作者样本的命座), 再比本地有 → 上传时间 → 版本号(同 _rank_key)。
    12-15 用户定: 配好了队优先用轮椅轴 —— 最保底最稳, 出分也不低; 进阶/椰果轴要反复重开才打得出好分。
    以前只比分, 类型差的那几十分会被这个本 +10、本地有 +5、样本命座不够 −5 抵掉(进阶和普通只差 10)。
    挑哪几支队还是按分(_rank_key), 不看这个。"""
    return (KIND_SCORES.get(candidate.entry.kind, 0),) + _rank_key(candidate)


def best_per_team(candidates):
    """每支队(同样三个人, 漂泊者同一个形态: team_form_key)只留一份代码: 轮椅轴优先, 同类型分高的(_axis_key)。"""
    best = {}
    for candidate in _newest_versions(candidates):
        key = team_form_key(candidate.entry)
        if key not in best or _axis_key(candidate) > _axis_key(best[key]):
            best[key] = candidate
    return list(best.values())


def slot_id(key):
    """位置键 → 存配置用的字符串: 'tower|left|4'、'matrix|stable|1'、'wastes|9|upper'。"""
    return '|'.join(str(part) for part in key)


def axis_id(entry):
    """一份轴的身份(记用户指定用): 不带版本号(工坊更新了照样认), 工坊和本地同一份算一个, 漂泊者形态算进去。
    自定义代码还带说明第一行(标题): 同一作者同一队包名一样的几条不同的轴要分得开(见 _newest_versions)。
    12-15 以前存的没有标题这一段, 认的时候按 _legacy_axis_id 认(见 _find_axis)。"""
    if not entry.runs_custom_code:
        return _legacy_axis_id(entry)
    form = entry.rover_form.name if entry.rover_form is not None else ''
    name = name_key(entry.name) or str(entry.local_folder or '')
    return '|'.join(('code', entry.team_key, name, name_key(entry.author), entry.kind, name_key(entry.title), form))


def _legacy_axis_id(entry):
    """不带标题的轴 id(12-15 以前存的就是这样): 同一作者同一队同一类同一个包名算一份。"""
    source = 'code' if entry.runs_custom_code else entry.source
    form = entry.rover_form.name if entry.rover_form is not None else ''
    name = name_key(entry.name) or str(entry.local_folder or '')
    return '|'.join((source, entry.team_key, name, name_key(entry.author), entry.kind, form))


def _find_axis(candidates, wanted):
    """存的轴 id → 候选(候选分高的在前; 找不到 None)。先认一模一样的; 以前存的不带标题、或者说明第一行后来改了的,
    认同一个包名的最新版 —— 跟以前列表里只有最新版时挑到的是同一份。"""
    for candidate in candidates:
        if axis_id(candidate.entry) == wanted:
            return candidate
    legacy = _without_title(wanted)
    for candidate in candidates:
        if not candidate.superseded and candidate.entry.runs_custom_code and _legacy_axis_id(candidate.entry) == legacy:
            return candidate
    return None


def _without_title(value):
    """自定义代码的轴 id 去掉标题那段(= _legacy_axis_id 的样子); 本来就不带标题的原样返回。"""
    parts = str(value or '').split('|')
    if len(parts) == 7 and parts[0] == 'code':
        del parts[5]
    return '|'.join(parts)


def current_axis_value(stored, candidate):
    """界面上这格选中的是下拉里哪一项: 以前存的不带标题的 id 换成排上的那份的 id, 下拉里才勾得上。"""
    if candidate is not None and candidate.entry.runs_custom_code and stored != axis_id(candidate.entry) \
            and _without_title(stored) == _legacy_axis_id(candidate.entry):
        return axis_id(candidate.entry)
    return stored


def rank_candidates(entries, roster, mode, options=None):
    """返回 (能用的队 每队一份 分高的在前, 不能用的轴 带原因)。按定位凑的不进「不能用」列表。"""
    ranked, excluded, _choices, _natives = _prepare(entries, roster, mode, options)
    return ranked, excluded


def _prepare(entries, roster, mode, options=None):
    """(每队自动用的一份 分高的在前, 不能用的轴, 所有能用的轴 同一队里轮椅轴优先、同类型分高的在前(_axis_key),
    内置代码的队 每队一份 分高的在前: 给选了「原代码」的位置)。

    「所有能用的轴」给用户手选: 标题一样的只留最新版, 标题不一样的都列; 自动排只认包名(挑的跟以前一样),
    列表里那些自动排不会挑的标 superseded。"""
    options = options or PlanOptions()
    usable, excluded, seen = [], [], set()
    for entry in entries:
        candidate = evaluate(entry, roster, mode, options)
        if candidate.usable:
            usable.append(candidate)
        elif entry.identity() not in seen:
            seen.add(entry.identity())
            excluded.append(candidate)
    if options.allow_generic:
        usable += [candidate for candidate in (evaluate(entry, roster, mode, options)
                                               for entry in generic_entries(roster)) if candidate.usable]
    _mark_standard(usable)
    pickable = _newest_versions(usable, by_title=True)
    usable = _newest_versions(usable)
    latest = {id(candidate) for candidate in usable}
    for candidate in pickable:
        candidate.superseded = id(candidate) not in latest
    ranked = best_per_team(usable)
    ranked.sort(key=_rank_key, reverse=True)
    natives = best_per_team([candidate for candidate in usable if not candidate.entry.runs_custom_code])
    natives.sort(key=_rank_key, reverse=True)
    return ranked, excluded, sorted(pickable, key=_axis_key, reverse=True), natives


# ---------------- 分配 ----------------

MISSING_PICK = '你指定的轴现在用不了(角色库或选项变了), 这一格先按自动排'
AXIS_GONE = '指定的轴现在用不了(选项或命座变了), 用这队自动用的那份'
# 存在 manual 里的「原代码」: 这个位置不用轴, 内置代码打; 没挑人时用谁程序挑(避开别的位置用掉的人和疲劳)
NATIVE_PICK = 'native'
OWN_TEAM_NAME = '自己挑的队'


def team_value(members, rover_form=None):
    """存「这格用谁」: 三个人的类名(排好序)用 + 连起来; 有漂泊者时后面跟 @形态, 如 'Hsin+Lily+Rover@ELECTRIC'。"""
    value = '+'.join(normalize_team(members))
    return f'{value}@{rover_form.name}' if rover_form is not None and ROVER in members else value


def parse_team_value(value):
    """存的「用谁」→ (三个人的类名 排好序, 漂泊者形态 或 None); 不像样的(不是三个不同的人、漂泊者没形态)返回 None。"""
    if not isinstance(value, str):
        return None
    names, _sep, form_name = value.partition('@')
    try:
        members = normalize_team([name for name in names.split('+') if name])
    except ValueError:
        return None
    if ROVER not in members:
        return members, None
    form = Elements.__members__.get(form_name)
    return (members, form) if form in ROVER_FORMS else None


def same_team(entry, members, rover_form=None):
    """这份代码是不是这三个人(有漂泊者的还要同一个形态)。"""
    return tuple(entry.members) == tuple(members) and (ROVER not in members or entry.rover_form == rover_form)


def axis_fits_team(value, members, rover_form=None):
    """存的轴 id(axis_id)是不是这三个人的: 换了人以后这格指定的轴还留不留。"""
    parts = str(value or '').split('|')
    if len(parts) < 6:
        return False
    form = rover_form.name if rover_form is not None and ROVER in members else ''
    return parts[1] == '__'.join(normalize_team(members)) and parts[-1] == form


def own_team_entry(members, rover_form=None):
    """自己挑的三个人没有现成的轴、也不是内置标准队: 内置代码打。"""
    return AxisEntry(members=tuple(members), source=SOURCE_GENERIC, kind=KIND_OWN, name=OWN_TEAM_NAME,
                     rover_form=rover_form if ROVER in members else None)


def _team_choice(team, wanted, choices, roster, mode, options):
    """挑了人的格子: (候选 或 None, 提示)。wanted = 这格存的轴: 空 = 这队自动用的那份(轮椅轴优先, 见 _axis_key);
    NATIVE_PICK = 内置代码; 轴 id = 那份(这队没有这份了就用自动用的那份, 提示一句)。这队一份能用的都没有时内置代码打(KIND_OWN)。"""
    members, form = team
    same = [candidate for candidate in choices if same_team(candidate.entry, members, form)]  # 轮椅轴优先, 同类型分高的在前
    notes = ()
    if _is_native_pick(wanted):
        same = [candidate for candidate in same if not candidate.entry.runs_custom_code]
    elif wanted:
        picked = _find_axis(same, wanted)
        if picked is not None:
            return picked, ()
        notes = (AXIS_GONE,)
    same = [candidate for candidate in same if not candidate.superseded]  # 没指定哪份: 自动用的那份(轮椅轴优先, 最新版)
    if same:
        return same[0], notes
    own = evaluate(own_team_entry(members, form), roster, mode, options)
    if own.usable:
        return own, notes
    return None, (f'你挑的人现在用不了({own.excluded}), 这一格先按自动排',)


def _manual_choices(options, choices, roster, mode):
    """这个玩法里用户指定的位置 → ({位置: 候选 / NATIVE_PICK / None(用不了)}, {位置: 提示})。
    挑了人的按 _team_choice; 没挑人、只指定了轴的: 轴定了队(用不了 → None); 只指定了「原代码」的 → NATIVE_PICK。"""
    prefix = f'{mode}|'
    axes = {slot: value for slot, value in (options.manual or {}).items() if value and slot.startswith(prefix)}
    teams = {slot: team for slot, team in ((slot, parse_team_value(value))
                                           for slot, value in (options.teams or {}).items()
                                           if slot.startswith(prefix)) if team is not None}
    picks, notes = {}, {}
    for slot in list(teams) + [slot for slot in axes if slot not in teams]:
        wanted = axes.get(slot)
        if slot in teams:
            if not wanted and _wastes_upper_slot(slot):
                wanted = NATIVE_PICK  # 海墟上半挑了人没指定轴: 协奏能量满, 自动 = 这队内置代码打
            picks[slot], note = _team_choice(teams[slot], wanted, choices, roster, mode, options)
            if note:
                notes[slot] = note
        elif _is_native_pick(wanted):
            picks[slot] = NATIVE_PICK
        else:
            picks[slot] = _find_axis(choices, wanted)
            if picks[slot] is None:
                notes[slot] = (MISSING_PICK,)
    return picks, notes


def _is_native_pick(value):
    return isinstance(value, str) and value == NATIVE_PICK


def _wastes_upper_slot(slot):
    """海墟某一层上半的位置('wastes|9|upper')。"""
    return slot.startswith(f'{MODE_WASTES}|') and slot.endswith(f'|{WASTES_UPPER}')


def _clash_issue(candidate, used_by, labels, spare=()):
    """和前面的队重了谁; used_by = {类名: 先用这人的位置}; spare = 重了也还有疲劳的人(矩阵的奶位有两点), 不算。"""
    clash = [name for name in candidate.order or candidate.members if name in used_by and name not in spare]
    if not clash:
        return ()
    form = candidate.entry.rover_form
    return (f'和{labels[used_by[clash[0]]]}重人: ' + '、'.join(member_zh(name, form) for name in clash),)

@dataclass
class TeamPick:
    slot: str  # 显示用:「深境之塔 4 层」「稳态协议 第 1 队」「上半」
    key: tuple  # (玩法, 塔/子模式/半场, 层号或队号)
    candidate: Candidate
    cost: int = 0  # 深塔这层每人扣的疲劳
    hints: tuple = ()  # 这个位置专有的提示
    manual: bool = False  # 用户指定的
    issues: tuple = ()  # 这样排有问题: 疲劳不够、和别的队重人、指定的轴用不了
    native_pick: bool = False  # 用户选了「原代码」, 队是程序在内置代码的队里挑的
    token: object = None  # 海墟: 带哪个信物(wastes_tokens.Token), 挑不出是 None

    @property
    def entry(self):
        return self.candidate.entry

    @property
    def order(self):
        return self.candidate.order

    @property
    def warnings(self):
        return self.candidate.warnings

    @property
    def all_hints(self):
        return self.candidate.hints + self.hints


@dataclass
class EmptySlot:
    """排不上队的位置。"""
    slot: str
    key: tuple
    reason: str


@dataclass
class CopiedRow:
    """深塔复写的层: 不用打, 但上期那几层用的人这期照样扣疲劳。"""
    slot: str  # 「残响之塔 1~3 层」
    key: tuple  # (玩法, 塔, 'copy', 第一层)
    members: tuple  # 扣疲劳的人; 空 = 没填
    cost: int  # 每人扣多少
    note: str = ''


@dataclass
class ModePlan:
    mode: str
    rows: list = field(default_factory=list)  # TeamPick / EmptySlot, 按显示顺序
    candidates: list = field(default_factory=list)  # 能用的队, 每队一份, 分高的在前
    excluded: list = field(default_factory=list)  # 不能用的轴和原因
    choices: list = field(default_factory=list)  # 所有能用的轴(分高的在前), 给用户自己挑

    @property
    def label(self):
        return MODE_LABELS.get(self.mode, self.mode)

    @property
    def picks(self):
        return [row for row in self.rows if isinstance(row, TeamPick)]

    @property
    def unfilled(self):
        return [row for row in self.rows if isinstance(row, EmptySlot)]

    @property
    def copied(self):
        return [row for row in self.rows if isinstance(row, CopiedRow)]

    def add_pick(self, slot, key, candidate, **extra):
        self.rows.append(TeamPick(slot, key, candidate, **extra))

    def add_empty(self, slot, key, reason):
        self.rows.append(EmptySlot(slot, key, reason))

    def entries_in_use(self):
        """排上了的各份代码(同一份只算一次), 下载/覆盖用。同作者同版本号的不同包(标题不一样)各算一份。"""
        seen, result = set(), []
        for pick in self.picks:
            identity = (pick.entry.team_key, pick.entry.source, pick.entry.identity(), name_key(pick.entry.title))
            if identity not in seen:
                seen.add(identity)
                result.append(pick.entry)
        return result


@dataclass(frozen=True)
class TowerFloor:
    tower: str
    floor: int
    cost: int

    @property
    def label(self):
        return f'{TOWER_LABELS.get(self.tower, self.tower)} {self.floor} 层'

    @property
    def key(self):
        return MODE_TOWER, self.tower, self.floor


def tower_floors(towers=TOWER_ORDER, costs=None):
    """要打的层, 按 残响之塔 1~4、回音之塔 1~4、深境之塔 1~4 的顺序。"""
    costs = TOWER_FLOOR_COSTS if costs is None else costs
    return [TowerFloor(tower, floor, cost)
            for tower in towers
            for floor, cost in sorted(costs.get(tower, {}).items())]


def _floor_difficulty(floor):
    # 深境之塔最难、扣得最多, 先给它挑; 同一座塔越高越难; 一样难的残响之塔先
    tower_rank = TOWER_ORDER.index(floor.tower) if floor.tower in TOWER_ORDER else len(TOWER_ORDER)
    return floor.tower == TOWER_MIDDLE, floor.cost, floor.floor, -tower_rank


def _floor_range_label(tower, floors):
    numbers = sorted(floor.floor for floor in floors)
    span = f'{numbers[0]}~{numbers[-1]}' if len(numbers) > 1 else f'{numbers[0]}'
    return f'{TOWER_LABELS.get(tower, tower)} {span} 层'


def _copy_teams_of(copy_teams, tower):
    """{层号: (类名, …)}; 层号写成字符串(界面存的 JSON)也认。"""
    raw = (copy_teams or {}).get(tower) or {}
    teams = {}
    for floor, members in raw.items():
        try:
            number = int(floor)
        except (TypeError, ValueError):
            continue
        members = tuple(name for name in (members or ()) if name)
        if members:
            teams[number] = members
    return teams


def plan_tower(entries, roster, options=None, floors=None, fatigue=None, held=None, budget=TOWER_FATIGUE):
    """深塔(深境区): 每层一支队。

    options.tower_copy: 残响、回音之塔复写到第几层。复写的层不用打, 但那几层用的人照样扣疲劳:
    填了复写的队(options.copy_teams, 一到三个人)就照填的扣; 没填的不扣, 计划里写明那几层的疲劳没算
    (实机看到复写的队常是另外的一两个人, 猜不出来, 不猜)。
    fatigue = 游戏里读到的剩余疲劳 {类名: 点数}(没给的人按 budget 算); 读到的已经扣过复写的, 不再扣。
    held = {TowerFloor: 这层现在的记录是谁打的}: 他们重打自己那层不再扣疲劳(只有全自动分析看)。
    """
    options = options or PlanOptions()
    candidates, excluded, choices, natives = _prepare(entries, roster, MODE_TOWER, options)
    manual, manual_notes = _manual_choices(options, choices, roster, MODE_TOWER)
    floors = tower_floors() if floors is None else list(floors)
    depth = options.tower_copy if options.tower_copy in COPY_LABELS else COPY_NONE
    copied = [floor for floor in floors if floor.tower in COPY_TOWERS and floor.floor <= depth]
    fight = [floor for floor in floors if floor not in copied]
    charge_copy = fatigue is None
    left = {name: budget for name in roster.owned_classes()}
    for name, value in (fatigue or {}).items():
        left[name] = int(value)

    known = {}  # 复写的层 -> 填了的队
    for tower in COPY_TOWERS:
        teams = _copy_teams_of(options.copy_teams, tower)
        for floor in (floor for floor in copied if floor.tower == tower and floor.floor in teams):
            known[floor] = teams[floor.floor]
            if charge_copy:
                for name in known[floor]:
                    if name in left:
                        left[name] -= floor.cost

    chosen, issues, picked, native_floors = {}, {}, set(), set()
    for floor in fight:  # 用户指定的先占疲劳(按显示顺序), 疲劳不够也照用, 只标出来
        slot = slot_id(floor.key)
        if slot not in manual:
            continue
        candidate = manual[slot]
        if _is_native_pick(candidate):
            native_floors.add(floor)  # 和自动的一起从难到易排, 只在内置代码的队里挑
            continue
        notes = manual_notes.get(slot, ())
        if candidate is None:
            issues[floor] = notes or (MISSING_PICK,)
            continue
        form = candidate.entry.rover_form
        short = {}  # 剩几点 -> 谁(按号位)
        for name in candidate.order or candidate.members:
            if left.get(name, 0) < floor.cost:
                short.setdefault(max(left.get(name, 0), 0), []).append(member_zh(name, form))
        for name in candidate.members:
            left[name] = left.get(name, 0) - floor.cost
        chosen[floor] = candidate
        picked.add(floor)
        if short:
            notes += ('疲劳不够: ' + ', '.join(f'{"、".join(names)}只剩 {have} 点'
                                           for have, names in sorted(short.items())),)
        if notes:
            issues[floor] = notes
    if options.tower_auto:
        from src.endgame.tower_model import assign  # tower_model 引用了这里, 用到时再引
        open_floors = [floor for floor in fight if floor not in chosen and floor not in native_floors]
        for floor, candidate in assign(candidates, open_floors, left, options.tower_effects, roster, held).items():
            for name in set(candidate.members) - set((held or {}).get(floor, ())):
                left[name] = left.get(name, 0) - floor.cost
            chosen[floor] = candidate
    owned = roster.owned_classes()
    for floor in sorted(fight, key=_floor_difficulty, reverse=True):
        if floor in chosen:
            continue
        for candidate in natives if floor in native_floors else candidates:
            if all(left.get(name, 0) >= floor.cost for name in candidate.members):
                for name in candidate.members:
                    left[name] -= floor.cost
                chosen[floor] = candidate
                break
        else:
            # 现成的队、按定位凑的都上不了: 疲劳还够的人凑一队(尽量多打几层; 没开按定位凑的不凑)
            ready = {name: 1 for name, value in left.items() if value >= floor.cost and name in owned}
            fill = fill_teams(ready, roster, MODE_TOWER, options, count=1) if options.allow_generic else []
            if fill:
                for name in fill[0].members:
                    left[name] -= floor.cost
                chosen[floor] = fill[0]

    hints = {}  # 只剩逆抗性的队能上的提示一下(和海墟「这半场的怪抗…」一样)
    for floor, candidate in chosen.items():
        effect = (options.tower_effects or {}).get(slot_id(floor.key))
        element = team_element(candidate.members, candidate.entry.rover_form)
        if effect is not None and element is not None and element in effect.resisted:
            hints[floor] = (f'这层的怪抗{ELEMENT_ZH.get(element, element)}',)

    plan = ModePlan(MODE_TOWER, candidates=candidates, excluded=excluded, choices=choices)
    for tower in TOWER_ORDER:
        tower_copied = [floor for floor in copied if floor.tower == tower]
        if tower_copied:
            _add_copied_rows(plan, tower, tower_copied, known, charge_copy)
        for floor in (floor for floor in fight if floor.tower == tower):
            if floor in chosen:
                plan.add_pick(floor.label, floor.key, chosen[floor], cost=floor.cost, manual=floor in picked,
                              issues=issues.get(floor, ()), native_pick=floor in native_floors,
                              hints=hints.get(floor, ()))
            else:
                kind = '内置代码的队' if floor in native_floors else '队'
                reason = f'没有三个人都还剩 {floor.cost} 点疲劳的{kind}'
                plan.add_empty(floor.label, floor.key, '; '.join(issues.get(floor, ()) + (reason,)))
    for floor in fight:
        if floor.tower not in TOWER_ORDER:
            plan.add_empty(floor.label, floor.key, '不认识的塔')
    return plan


def _add_copied_rows(plan, tower, tower_copied, known, charged=True):
    """复写的层: 几层是同一队(或都没填)就并成一行, 不然一层一行。"""
    def blank(floors):
        if not charged:
            return '没填复写的队(读到的疲劳已经扣过)'
        return f'没填复写的队, {"这几层" if len(floors) > 1 else "这层"}的疲劳没算'

    teams = [known.get(floor, ()) for floor in tower_copied]
    if all(team == teams[0] for team in teams):
        plan.rows.append(CopiedRow(_floor_range_label(tower, tower_copied), (MODE_TOWER, tower, 'copy', 1), teams[0],
                                   sum(floor.cost for floor in tower_copied),
                                   note='' if teams[0] else blank(tower_copied)))
        return
    for floor, team in zip(tower_copied, teams):
        plan.rows.append(CopiedRow(_floor_range_label(tower, [floor]), (MODE_TOWER, tower, 'copy', floor.floor),
                                   team, floor.cost, note='' if team else blank([floor])))


def _fits(candidate, left):
    return all(left.get(name, 0) > 0 for name in candidate.members)


def _spend(candidate, left, amount=1):
    for name in candidate.members:
        left[name] = left.get(name, 0) - amount


def best_packing(candidates, capacity, cap=None, count_first=False, offset=0.0, budget=PACK_BUDGET):
    """挑互不重人的几队, 总分最高。capacity = {类名: 还能上几次}; cap = 最多几队; count_first = 先比队数再比分;
    offset = 每队先减掉这么多分(减完不剩的不挑, 留给后面按定位凑)。分支定界, 最多试 budget 步, 超了用试过的里
    最好的(第一条路就是一队队挑最强的)。返回挑中的队(分高的在前)。"""
    left = {name: value for name, value in capacity.items() if value > 0}
    bonus = COUNT_WEIGHT if count_first else 0.0
    items = [(bonus + candidate.score - offset, candidate) for candidate in candidates]
    items = [item for item in items if item[0] > 0 and _fits(item[1], left)]
    items.sort(key=lambda item: (item[0], _rank_key(item[1])), reverse=True)
    limit = len(items) if cap is None else min(cap, len(items))
    best_value, best, chosen, steps = 0.0, [], [], 0

    def bound(start, slots):
        """从第 start 支往后最多还能加多少分: 前 slots 支加起来, 和每人最多分到的(一队的分三个人平分)加起来, 取小的。"""
        top, taken, share = 0.0, 0, {}
        for index in range(start, len(items)):
            weight, candidate = items[index]
            if not _fits(candidate, left):
                continue
            if taken < slots:
                top += weight
                taken += 1
            third = weight / 3
            for name in candidate.members:
                if third > share.get(name, 0.0):
                    share[name] = third
        return min(top, sum(value * left[name] for name, value in share.items()))

    def search(start, value):
        nonlocal best_value, best, steps
        steps += 1
        if value > best_value:
            best_value, best = value, list(chosen)
        if len(chosen) >= limit:
            return
        for index in range(start, len(items)):
            if steps > budget:
                return
            weight, candidate = items[index]
            if not _fits(candidate, left):
                continue
            if value + bound(index, limit - len(chosen)) <= best_value + 1e-6:
                return
            _spend(candidate, left)
            chosen.append(candidate)
            search(index + 1, value + weight)
            chosen.pop()
            _spend(candidate, left, -1)

    search(0, 0.0)
    return best


def _fill_units(left, roster, rover_form=None):
    """凑数能用的人: [(类名, 漂泊者形态, 定位, 分)], 分 = 命座加分 + 新角色加分; 漂泊者每个有的形态各算一个
    (rover_form 给了就只用这个形态: 打本时游戏里现在是哪个形态)。"""
    infos, rank, units = all_characters(), release_rank(), []
    for name in sorted(left, key=str.casefold):
        if name == ROVER:
            forms = [form for form in roster.owned_rover_forms() if rover_form is None or form == rover_form]
            roles = [(form, rover_role(form)) for form in forms]
        elif name in infos:
            roles = [(None, infos[name].role)]
        else:
            continue
        for form, role in roles:
            value = CHAIN_BONUS.get(role, CHAIN_BONUS[CharType.HEALER]) * (roster.chain(name, form) or 0)
            units.append((name, form, role, value + NEWNESS_BONUS * rank.get(name, 0.0)))
    units.sort(key=lambda unit: (-unit[3], unit[0].casefold()))
    return units


def fill_teams(capacity, roster, mode, options=None, count=None, rover_form=None):
    """凑数: capacity 里剩下的人({类名: 还能上几次})三个一队, 内置代码打。一轮轮给每队挑一个人(FILL_ROUNDS):
    先每队一个主C、再一个副C、最后一个辅助, 哪种没了挑下一种, 这样每队尽量有输出; 分高的人先上, 多出一两个人不上。
    count = 最多几队(None = 能凑几队凑几队)。返回 Candidate 列表(分高的在前)。
    rover_form 没给用 options 里的(打本时读到的现在的形态): 不然凑出别的形态的队, evaluate 又按现在的形态把它剔掉。"""
    options = options or PlanOptions()
    rover_form = rover_form if rover_form is not None else options.rover_form
    left = {name: value for name, value in capacity.items() if value > 0}
    units = _fill_units(left, roster, rover_form)
    size = sum(left[name] for name in {unit[0] for unit in units}) // 3
    teams = [[] for _ in range(size if count is None else min(size, count))]
    for preference in FILL_ROUNDS:
        for team in teams:
            names = {unit[0] for unit in team}
            pick = next((unit for role in preference for unit in units
                         if unit[2] == role and left[unit[0]] > 0 and unit[0] not in names), None)
            if pick is not None:
                team.append(pick)
                left[pick[0]] -= 1
    result = []
    for team in teams:
        if len(team) < 3:
            continue
        form = next((unit[1] for unit in team if unit[1] is not None), None)
        entry = AxisEntry(members=normalize_team([unit[0] for unit in team]), source=SOURCE_GENERIC, kind=KIND_FILL,
                          name='凑数', rover_form=form)
        candidate = evaluate(entry, roster, mode, options)
        if candidate.usable:
            result.append(candidate)
    result.sort(key=_rank_key, reverse=True)
    return result


def auto_teams(candidates, capacity, count=None, roster=None, mode=MODE_MATRIX, options=None, rover_form=None):
    """自动排的几队(分高的在前), capacity = {类名: 还能上几次}。
    count = None: 尽量多出队(矩阵奇点): 先在有轴的队、内置标准队里挑互不重人、总分最高的(比按定位凑强多少算多少),
    再一队队按定位凑, 还剩的人凑数。count = 几队(稳态、海墟、加删过队的): 在分最高的 PACK_POOL 支里挑出得了这么多队、
    总分最高的, 不够再往后补、再凑数。按定位凑、凑数都只在开了「没有现成的队时按定位凑」时用。"""
    options = options or PlanOptions()
    left = {name: value for name, value in capacity.items() if value > 0}
    fill = options.allow_generic and roster is not None
    if count is None:
        specials = [candidate for candidate in candidates if candidate.entry.kind != KIND_GENERIC]
        teams = best_packing(specials, left, count_first=not fill, offset=KIND_SCORES[KIND_GENERIC] if fill else 0.0)
        rest = [candidate for candidate in candidates if candidate.entry.kind == KIND_GENERIC]
    else:  # 能凑数的话队数凑得满, 只比分; 不能凑的先比能出几队
        teams = best_packing(candidates[:PACK_POOL], left, cap=count, count_first=not fill)
        rest = candidates[PACK_POOL:]
    for candidate in teams:
        _spend(candidate, left)
    for candidate in rest:
        if count is not None and len(teams) >= count:
            break
        if _fits(candidate, left):
            teams.append(candidate)
            _spend(candidate, left)
    if fill and (count is None or len(teams) < count):
        teams += fill_teams(left, roster, mode, options, None if count is None else count - len(teams), rover_form)
    teams.sort(key=_rank_key, reverse=True)
    return teams


def matrix_order(candidates):
    """奇点扩张的出场顺序(用户 12-11): 主C 命座低的先上垫分, 高命座的放后面(后面的队分更高); 命座一样的分低的先上
    (凑数、按定位凑的、替代队在标准队前面)。只排先后, 挑哪几队还是按分(auto_teams)。"""
    return sorted(candidates, key=lambda candidate: (candidate.core_chain, _rank_key(candidate)))


def _matrix_left(roster, groups, used):
    """矩阵排队用的人 {类名: 还能上几队}: 用人里勾了的人(没给角色库时取 groups 几组候选里出现的人),
    有两点疲劳的(characters.MATRIX_TWO_STAMINA, 奶位)两队、别人一队, 减掉 used = 已经排了几次(Counter)。"""
    names = roster.owned_classes() if roster is not None else {
        name for group in groups for candidate in group for name in candidate.members}
    left = {name: matrix_stamina(name) - used.get(name, 0) for name in names}
    return {name: value for name, value in left.items() if value > 0}


def _first_fitting(candidates, left):
    return next((candidate for candidate in candidates if _fits(candidate, left)), None)


def _people(roster, candidates, used=()):
    """排队用的人 {类名: 1}: 用人里勾了的人(没给角色库时取候选里出现的人), 去掉 used。"""
    names = roster.owned_classes() if roster is not None else {
        name for candidate in candidates for name in candidate.members}
    return {name: 1 for name in names if name not in used}


def _matrix_slot(sub, index):
    return f'{MATRIX_LABELS[sub]} 第 {index} 队', (MODE_MATRIX, sub, index)


def _matrix_manual(manual, keys, notes=None):
    """这些位置里用户指定的: (指定的队 {key: 候选}, 选了「原代码」的位置, 提示 {key: (…)}, 用掉几次 Counter{类名: 次数})。
    重人(超出疲劳: 奶位两次、别人一次)照放, 只在后一格标出来; 只和同一批位置比(稳态、奇点的疲劳分开算, 两边重人不算)。
    notes = _manual_choices 给的提示 {位置: (…)}(指定的轴没了、挑的人用不了), 放在这格提示的最前面。"""
    fixed, native_keys, issues, used_by, labels, uses = {}, set(), {}, {}, {}, Counter()
    notes = notes or {}
    for key in keys:
        slot = slot_id(key)
        if slot not in manual:
            continue
        candidate = manual[slot]
        if _is_native_pick(candidate):
            native_keys.add(key)  # 自动的排完, 用剩下的人在内置代码的队里挑
            continue
        if candidate is None:
            issues[key] = notes.get(slot) or (MISSING_PICK,)
            continue
        labels[key] = _matrix_slot(key[1], key[2])[0]
        spare = {name for name in candidate.members if uses[name] < matrix_stamina(name)}
        issues[key] = notes.get(slot, ()) + _clash_issue(candidate, used_by, labels, spare)
        for name in candidate.members:
            used_by.setdefault(name, key)
            uses[name] += 1
        fixed[key] = candidate
    return fixed, native_keys, issues, uses


def _plan_matrix_stable(plan, manual, candidates, natives, stable_teams, notes=None, roster=None, options=None):
    """稳态协议: 默认 3 支(加删过队的照定的队数)不超疲劳(奶位能上两队)、总分最高的组合, 强的先上(用户 12-11: 强队一队就能全通)。"""
    keys = [_matrix_slot(MATRIX_STABLE, index)[1] for index in range(1, stable_teams + 1)]
    fixed, native_keys, issues, used = _matrix_manual(manual, keys, notes)
    free = [key for key in keys if key not in fixed and key not in native_keys]
    left = _matrix_left(roster, (candidates, natives), used)
    pool = [candidate for candidate in candidates if _fits(candidate, left)]
    stable = auto_teams(pool, left, len(free), roster, MODE_MATRIX, options) if free else []
    auto = dict(zip(free, stable))
    for candidate in stable:
        _spend(candidate, left)
    for key in keys:
        if key in native_keys:
            candidate = _first_fitting(natives, left)
            if candidate is not None:
                auto[key] = candidate
                _spend(candidate, left)
    for key in keys:
        slot = _matrix_slot(MATRIX_STABLE, key[2])[0]
        candidate = fixed.get(key) or auto.get(key)
        if candidate is not None:
            plan.add_pick(slot, key, candidate, manual=key in fixed, issues=issues.get(key, ()),
                          native_pick=key in native_keys)
        else:
            reason = '凑不出不重人的内置代码的队' if key in native_keys else '凑不出不重人的队'
            plan.add_empty(slot, key, '; '.join(issues.get(key, ()) + (reason,)))


def _plan_matrix_singularity(plan, manual, candidates, natives, notes=None, count=None, roster=None, options=None):
    """奇点扩张: 每人排一次(奶位两次, characters.MATRIX_TWO_STAMINA), 尽量多出队(auto_teams),
    按出场顺序(matrix_order: 命座低的先上)放进没指定的位置;
    指定了的位置照放, 选了「原代码」的位置先在内置代码的队里挑。
    count = 用户定的队数(加过、删过队): 正好排这么多队(挑分最高的这么多队), 凑不出的位置空着; None = 能出几队出几队。"""
    prefix = slot_id((MODE_MATRIX, MATRIX_SINGULARITY, ''))
    wanted = sorted(int(slot[len(prefix):]) for slot in manual
                    if slot.startswith(prefix) and slot[len(prefix):].isdigit())
    if count is not None:
        wanted = [index for index in wanted if index <= count]
    keys = [_matrix_slot(MATRIX_SINGULARITY, index)[1] for index in wanted]
    fixed, native_keys, issues, used = _matrix_manual(manual, keys, notes)
    left = _matrix_left(roster, (candidates, natives), used)
    native_teams = {}
    for key in sorted(native_keys, key=lambda key: key[2]):
        candidate = _first_fitting(natives, left)
        if candidate is not None:
            native_teams[key] = candidate
            _spend(candidate, left)
    auto_count = None if count is None else max(0, count - len(fixed) - len(native_keys))
    pool = [candidate for candidate in candidates if _fits(candidate, left)]
    auto = matrix_order(auto_teams(pool, left, auto_count, roster, MODE_MATRIX, options)) if auto_count != 0 else []
    last = max(wanted, default=0) if count is None else count  # 排到这一队为止都要有一行(排不上写原因)
    index = 1
    while count is None or index <= count:
        slot, key = _matrix_slot(MATRIX_SINGULARITY, index)
        if key in fixed:
            plan.add_pick(slot, key, fixed[key], manual=True, issues=issues.get(key, ()))
        elif key in native_keys:
            if key in native_teams:
                plan.add_pick(slot, key, native_teams[key], issues=issues.get(key, ()), native_pick=True)
            else:
                plan.add_empty(slot, key, '; '.join(issues.get(key, ()) + ('剩下的人凑不出内置代码的队',)))
        elif auto:
            plan.add_pick(slot, key, auto.pop(0), issues=issues.get(key, ()))
        elif index <= last:
            plan.add_empty(slot, key, '; '.join(issues.get(key, ()) + ('剩下的人凑不出队',)))
        else:
            break
        index += 1


def plan_matrix(entries, roster, options=None, stable_teams=MATRIX_STABLE_TEAMS):
    """终焉矩阵: 稳态协议和奇点扩张的疲劳分开算, 各排各的(奶位两点疲劳)。稳态协议默认 3 支不超疲劳的最强组合;
    奇点扩张尽量多出队, 命座低的队先上、高命座的放后面(matrix_order); 稳态协议强的先上。
    用户可以给两个子模式加队、删队(options.matrix_teams 定了队数:
    高链队一队就能打通稳态, 用户 12-09 说的)。用户指定的队先放(重人也照放, 只标出来), 其余位置自动排。
    设成不打稳态协议(options.matrix_stable 关着, 稳态会复写)就只排奇点扩张。"""
    options = options or PlanOptions()
    counts = matrix_team_counts(options.matrix_teams)
    candidates, excluded, choices, natives = _prepare(entries, roster, MODE_MATRIX, options)
    manual, notes = _manual_choices(options, choices, roster, MODE_MATRIX)
    plan = ModePlan(MODE_MATRIX, candidates=candidates, excluded=excluded, choices=choices)
    if options.matrix_stable:
        _plan_matrix_stable(plan, manual, candidates, natives, counts.get(MATRIX_STABLE, stable_teams), notes,
                            roster, options)
    _plan_matrix_singularity(plan, manual, candidates, natives, notes, counts.get(MATRIX_SINGULARITY), roster,
                             options)
    return plan


MATRIX_MAX_TEAMS = 20  # 一个子模式最多排几队(防存坏的数)


def matrix_team_counts(raw):
    """存的矩阵队数 → {子模式: 1~20}(不像样的不要); 没定过的不在里面(稳态 3 队、奇点能凑几队凑几队)。"""
    counts = {}
    for sub, count in (raw if isinstance(raw, dict) else {}).items():
        if sub in MATRIX_LABELS and isinstance(count, int) and not isinstance(count, bool) \
                and 1 <= count <= MATRIX_MAX_TEAMS:
            counts[sub] = count
    return counts


@dataclass
class Pools:
    """打本时当场挑队用的候选(分高的在前): 每支队最好的一份、内置代码的队、用户指定用的 {位置: 候选},
    指定的位置的提示 {位置: (…)}(指定的轴没了改用这队分最高的、挑的人用不了)。"""
    ranked: list
    natives: list
    manual: dict
    notes: dict = field(default_factory=dict)
    roster: object = None  # 凑数用(剩下的人凑一队)
    options: object = None
    # 能用的椰果(进阶)轴(每份最新版, 分高的在前; 没开「允许进阶轴」就没有): 矩阵全自动分析拿来先凹分、轮椅轴保底
    advanced: list = field(default_factory=list)


def candidate_pools(entries, roster, mode, options=None):
    """和配队表同一套打分(同样的选项), 给打本任务当场挑队: 矩阵奇点要按编队页读到的疲劳现挑。"""
    options = options or PlanOptions()
    ranked, _excluded, choices, natives = _prepare(entries, roster, mode, options)
    manual, notes = _manual_choices(options, choices, roster, mode)
    advanced = sorted((candidate for candidate in choices
                       if candidate.entry.kind == KIND_ADVANCED and not candidate.superseded),
                      key=_rank_key, reverse=True)
    return Pools(ranked=ranked, natives=natives, manual=manual, notes=notes, roster=roster, options=options,
                 advanced=advanced)


def wastes_levels(options=None):
    """要排的层(打的顺序: 1 → 11 → 无尽湍渊): 页面上勾了的。"""
    options = options or PlanOptions()
    chosen = set(options.wastes_levels or ())
    return [level for level in WASTES_ALL_LEVELS if level in chosen]


def wastes_level_label(level):
    return '无尽湍渊' if level == WASTES_ENDLESS else f'{level} 层'


def wastes_slot(level, half):
    """(显示的位置名, 位置键): ('9 层 上半', ('wastes', 9, 'upper'))。"""
    return f'{wastes_level_label(level)} {WASTES_LABELS[half]}', (MODE_WASTES, level, half)


def _wastes_difficulty(level):
    """先排难的层(好信物先给它); 无尽湍渊信物不限次数, 最后排。"""
    return -1 if level == WASTES_ENDLESS else level


def wastes_resist_share(options, slot, element):
    """这一格有几成的怪抗这个属性: 「怪物特性」写了这个抗性的 1.0; 写「无」的(无尽湍渊)按放大镜里每只怪的属性数
    (怪抗自己的属性, options.wastes_monsters); 没读到 0。"""
    if element is None:
        return 0.0
    if element in (options.wastes_resist or {}).get(slot, ()):
        return 1.0
    monsters = (options.wastes_monsters or {}).get(slot, ())
    if not monsters:
        return 0.0
    return sum(monster.element == element for monster in monsters) / len(monsters)


def _wastes_resisted(candidate, slot, options):
    """这支队的主C算不算逆这一格的抗性(一半以上的怪抗他): 返回抗他的怪占几成, 不算返回 0。"""
    share = wastes_resist_share(options, slot, team_element(candidate.members, candidate.entry.rover_form))
    return share if share >= WASTES_MAJORITY else 0.0


def _wastes_tokens_for(pair, slots, supply, tokens, options, endless, model, honored=frozenset()):
    """一层两支队带的信物(各按自己的伤害构成挑, wastes_tokens.choose): 两种先后都试, 加分多的那种(一样多看两队一共多打
    多少)。返回 (加分, [(Token, 提示)], 用完的次数)。honored = 用户自己挑了信物、次数先留给他的格子(不再从 supply 里扣)。
    model = wastes_model.WastesModel(伤害构成、加分怎么算)。"""
    best = None
    for order in ((0, 1), (1, 0)):
        left = dict(supply)
        chosen = [(None, ''), (None, '')]
        for index in order:
            candidate = pair[index]
            if candidate is None:
                continue
            wanted = (options.wastes_tokens or {}).get(slots[index], wastes_tokens.AUTO)
            if slots[index] in honored:
                chosen[index] = (wastes_tokens.find_token(wanted, tokens), '')
                continue
            token, note = wastes_tokens.choose(model.damage(candidate), left, tokens, wanted, endless)
            wastes_tokens.spend(token, left, endless)
            chosen[index] = (token, note)
        carried = [(candidate, token) for candidate, (token, _note) in zip(pair, chosen) if candidate is not None]
        bonus = sum(model.token_bonus(candidate, token) for candidate, token in carried)
        gains = sum(math.log(model.gain(candidate, token)) for candidate, token in carried)
        key = (round(bonus, 6), round(gains, 6))
        if best is None or key > best[0]:
            best = (key, bonus, chosen, left)
    return best[1:]


def _wastes_pair(uppers, lowers, slots, supply, tokens, options, endless, model, honored=frozenset()):
    """同一层上下半两支不重人的队, 总分(这支队打这格值多少 + 信物加分, 见 wastes_model)最高的:
    (上半, 下半, 信物, 用完的次数) 或 None。"""
    uppers = sorted(uppers, key=lambda candidate: model.top(candidate, slots[0]), reverse=True)
    lowers = sorted(lowers, key=lambda candidate: model.top(candidate, slots[1]), reverse=True)
    best, best_value = None, None
    for upper in uppers:
        upper_top = model.top(upper, slots[0])
        if best_value is not None and lowers and upper_top + model.top(lowers[0], slots[1]) <= best_value:
            break
        for lower in lowers:
            if best_value is not None and upper_top + model.top(lower, slots[1]) <= best_value:
                break
            if not set(upper.members).isdisjoint(lower.members):
                continue
            bonus, chosen, left = _wastes_tokens_for((upper, lower), slots, supply, tokens, options, endless, model,
                                                     honored)
            value = model.value(upper, slots[0]) + model.value(lower, slots[1]) + bonus
            if best_value is None or value > best_value:
                best, best_value = (upper, lower, chosen, left), value
    return best


def _plan_wastes_level(level, manual, notes, candidates, natives, tokens, supply, roster, options, model,
                       honored=frozenset()):
    """排一层的上下半: {位置键: dict(candidate, manual, issues, hints, native_pick, token, token_note) 或 dict(reason)}。
    手选的照放(上下半重人照放, 下半标出来); 上半自动只在内置代码的队里挑, 下半选了「原代码」的也是。"""
    halves = WASTES_HALVES
    keys = [wastes_slot(level, half)[1] for half in halves]
    slots = [slot_id(key) for key in keys]
    fixed, issues, native_lower = {}, {}, False
    for index, slot in enumerate(slots):
        if slot not in manual:
            continue
        candidate = manual[slot]
        if _is_native_pick(candidate):
            native_lower = native_lower or halves[index] == WASTES_LOWER  # 上半本来就只排内置代码: 「原代码」= 自动
            continue
        if candidate is None:
            issues[index] = notes.get(slot) or (MISSING_PICK,)
            continue
        issues[index] = notes.get(slot, ())
        fixed[index] = candidate
    if 0 in fixed and 1 in fixed:
        clash = [name for name in fixed[1].order or fixed[1].members if name in fixed[0].members]
        if clash:
            form = fixed[1].entry.rover_form
            issues[1] = issues.get(1, ()) + (f'和上半重人: ' + '、'.join(member_zh(name, form) for name in clash),)
    def pool(items, index):
        """自动挑的候选: 全自动分析按这格值多少先排一遍再截(按配队表本来就按分排好了)。"""
        return model.pool(items, slots[index], PACK_POOL) if model.auto else items[:PACK_POOL]

    uppers = [fixed[0]] if 0 in fixed else pool(natives, 0)
    lowers = [fixed[1]] if 1 in fixed else pool(natives if native_lower else candidates, 1)
    endless = level == WASTES_ENDLESS
    if 0 in fixed and 1 in fixed:
        _bonus, chosen, left = _wastes_tokens_for((fixed[0], fixed[1]), slots, supply, tokens, options, endless,
                                                  model, honored)
        best = (fixed[0], fixed[1], chosen, left)
    else:
        best = _wastes_pair(uppers, lowers, slots, supply, tokens, options, endless, model, honored)
    if best is None:
        best = _wastes_single(uppers, lowers, fixed, slots, supply, tokens, roster, options, endless, native_lower,
                              model, honored)
    result = {}
    upper, lower, chosen, left = best
    supply.clear()
    supply.update(left)
    for index, candidate in enumerate((upper, lower)):
        key = keys[index]
        if candidate is None:
            reason = '凑不出不重人的内置代码的队' if index == 0 or native_lower else '凑不出两支不重人的队'
            result[key] = {'reason': '; '.join(issues.get(index, ()) + (reason,))}
            continue
        hints = ()
        if share := _wastes_resisted(candidate, slots[index], options):
            element = ELEMENT_ZH.get(team_element(candidate.members, candidate.entry.rover_form), '')
            hints += (f'这半场的怪抗{element}' if share >= 1 else f'这半场多数怪抗{element}',)
        token, token_note = chosen[index]
        result[key] = {'candidate': candidate, 'manual': index in fixed, 'issues': issues.get(index, ()),
                       'hints': hints + ((token_note,) if token_note else ()),
                       'native_pick': index == 1 and native_lower and index not in fixed, 'token': token}
    return result


def _wastes_single(uppers, lowers, fixed, slots, supply, tokens, roster, options, endless, native_lower, model,
                   honored=frozenset()):
    """凑不出两支不重人的(人少、手选的占了人): 先保住手选的, 再挑分高的一支, 另一半用剩下的人凑数(开着按定位凑时)。"""
    def disjoint(pool, other):
        return [candidate for candidate in pool if other is None or set(candidate.members).isdisjoint(other.members)]

    upper = fixed.get(0)
    lower = fixed.get(1)
    if upper is None and lower is None:
        top_upper = max(uppers, key=lambda candidate: model.value(candidate, slots[0]), default=None)
        top_lower = max(lowers, key=lambda candidate: model.value(candidate, slots[1]), default=None)
        if top_upper is not None and (top_lower is None or model.value(top_upper, slots[0])
                                      >= model.value(top_lower, slots[1])):
            upper = top_upper
        else:
            lower = top_lower
    if upper is None and 0 not in fixed:
        pool = disjoint(uppers, lower)
        upper = pool[0] if pool else None
    if lower is None and 1 not in fixed:
        pool = disjoint(lowers, upper)
        lower = pool[0] if pool else None
    for index in (0, 1):
        current = (upper, lower)[index]
        if current is not None or index in fixed or not options.allow_generic or roster is None:
            continue
        other = (upper, lower)[1 - index]
        capacity = _people(roster, [], other.members if other is not None else ())
        filled = fill_teams(capacity, roster, MODE_WASTES, options, 1)
        if filled:
            if index == 0:
                upper = filled[0]
            else:
                lower = filled[0]
    _bonus, chosen, left = _wastes_tokens_for((upper, lower), slots, supply, tokens, options, endless, model, honored)
    return upper, lower, chosen, left


def _wastes_reserve(levels, tokens, options):
    """用户自己挑的金色/紫色信物先留出次数(难的层先, 每个最多还剩的次数: 打本时读到的 options.wastes_uses, 没读到按 2 次):
    返回 (自动挑还能用的次数, 留到了的格子)。超出次数的那几格不留, 排的时候照常按次数挑(用完了提示换成别的)。"""
    start = {name: count for name, count in (options.wastes_uses or {}).items()
             if isinstance(count, int) and 0 <= count <= wastes_tokens.LIMITED_USES}
    used, honored = {}, set()
    for level in sorted(levels, key=_wastes_difficulty, reverse=True):
        if level == WASTES_ENDLESS:
            continue
        for half in WASTES_HALVES:
            slot = slot_id(wastes_slot(level, half)[1])
            token = wastes_tokens.find_token((options.wastes_tokens or {}).get(slot), tokens)
            if token is None or not token.limited \
                    or used.get(token.name, 0) >= start.get(token.name, wastes_tokens.LIMITED_USES):
                continue
            used[token.name] = used.get(token.name, 0) + 1
            honored.add(slot)
    for level in levels:  # 无尽湍渊不限次数: 挑了就照用
        if level == WASTES_ENDLESS:
            for half in WASTES_HALVES:
                slot = slot_id(wastes_slot(level, half)[1])
                if wastes_tokens.find_token((options.wastes_tokens or {}).get(slot), tokens) is not None:
                    honored.add(slot)
    supply = dict(start)
    supply.update({name: start.get(name, wastes_tokens.LIMITED_USES) - count for name, count in used.items()})
    return supply, frozenset(honored)


def plan_wastes(entries, roster, options=None):
    """冥歌海墟: 勾了的层(默认 9、10、11 层和无尽湍渊)每层上下半两支不重人的队; 层和层之间能再用同样的人。
    上半自动只用内置代码, 下半轴也能用; 每队带的信物一起挑(按这队的伤害构成): 难的层先挑, 金色、紫色每个一期 2 次,
    按这期还剩的次数算(打本时读到的 options.wastes_uses; 无尽湍渊不限)。一支队打一格值多少见 wastes_model。"""
    from src.endgame.wastes_model import WastesModel  # wastes_model 引用了这里, 用到时再引
    options = options or PlanOptions()
    candidates, excluded, choices, natives = _prepare(entries, roster, MODE_WASTES, options)
    manual, notes = _manual_choices(options, choices, roster, MODE_WASTES)
    tokens = wastes_tokens.catalog(options.wastes_gold)
    model = WastesModel(candidates, roster, options, tokens)
    levels = wastes_levels(options)
    supply, honored = _wastes_reserve(levels, tokens, options)
    rows = {}
    for level in sorted(levels, key=_wastes_difficulty, reverse=True):
        rows.update(_plan_wastes_level(level, manual, notes, candidates, natives, tokens, supply, roster, options,
                                       model, honored))
    plan = ModePlan(MODE_WASTES, candidates=candidates, excluded=excluded, choices=choices)
    for level in levels:
        for half in WASTES_HALVES:
            label, key = wastes_slot(level, half)
            row = rows[key]
            if 'candidate' in row:
                plan.add_pick(label, key, row['candidate'], hints=row['hints'], manual=row['manual'],
                              issues=row['issues'], native_pick=row['native_pick'], token=row['token'])
            else:
                plan.add_empty(label, key, row['reason'])
    return plan


PLANNERS = {MODE_TOWER: plan_tower, MODE_MATRIX: plan_matrix, MODE_WASTES: plan_wastes}


def plan_mode(mode, entries, roster, options=None):
    return PLANNERS[mode](entries, roster, options)


def has_picks(options, mode):
    """这个玩法里有没有用户指定的位置(挑了人或指定了轴)。"""
    options = options or PlanOptions()
    prefix = f'{mode}|'
    return any(slot.startswith(prefix) and value
               for picks in (options.manual or {}, options.teams or {}) for slot, value in picks.items())


def suggested_picks(mode, entries, roster, options=None, plan=None):
    """配队表「建议」那列: 不算用户指定的、程序自己会怎么排 {位置键: TeamPick}。
    plan = 同样选项排好的(这个玩法没指定过的话建议就是它, 不用再排一遍)。"""
    options = options or PlanOptions()
    if plan is None or has_picks(options, mode):
        plan = plan_mode(mode, entries, roster, replace(options, manual={}, teams={}))
    return {pick.key: pick for pick in plan.picks}
