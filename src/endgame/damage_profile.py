"""角色伤害构成标签: 每个角色自己打出来的伤害大概怎么分、会给怪附加什么状态、带什么机制(护盾/同奏/协同攻击)。

增幅回路(matrix_cards)按它算一支队吃到每张卡多少; 出分模型(matrix_model.team_systems)按它认队伍的体系。

来源(12-15 整理): nanoka.cc 鸣潮数据库(4.0.3 数据)——
- 游戏自己的角色标签(「战斗风格」: 主力输出 / 共鸣技能伤害 / 重击伤害 / 霜渐 / 震谐响应 / 集谐响应 / 同奏 …);
- 每段技能伤害的类型和倍率(技能说明里「此次伤害为共鸣技能伤害」「视为声骸技能伤害」那种改了类型的都按改后的算)。
  数据里伤害类型的编号: 0 普攻 1 重击 2 共鸣解放 3 变奏 4 共鸣技能 5 声骸技能 7 延奏 12 震谐 14 骇破 15 恒谐;
再按常见打法估成占比(加起来 1, 粗估: 差一两成不影响选卡; 换卡重打的记录会再修正)。
新角色: 去 nanoka 看他的标签和每段伤害写的类型, 照着补一行(不补就按定位用一份通用的, 日志里会提)。
限定五星的副C、辅助再看共鸣链, 有给全队的增伤就在 TEAM_CHAINS 补一行(不补按 TEAM_CHAIN_DEFAULT)。
"""
from dataclasses import dataclass

from src.char.BaseChar import CharType, Elements
from src.endgame.characters import ROVER, char_info, mode_by_team, rover_role

# ---- 伤害类别(卡上写的就是这些字) ----
BASIC, HEAVY, SKILL, LIB, INTRO, OUTRO, ECHO = '普攻', '重击', '共鸣技能', '共鸣解放', '变奏', '延奏', '声骸技能'
RUPTURE, STRAIN, STEADY = '震谐', '骇破', '恒谐'  # 谐度破坏几种「响应」打出来的伤害
DAMAGE_TYPES = (BASIC, HEAVY, SKILL, LIB, INTRO, OUTRO, ECHO, RUPTURE, STRAIN, STEADY)
# 异常效应(给怪附加的负面状态, 每种都有自己的效应伤害; 效应伤害的类别写成「霜渐效应」)
FROST, FUSION_BURST, ELECTRO_FLARE, AERO_EROSION, SPECTRO_FRAZZLE, HAVOC_BANE = '霜渐', '聚爆', '电磁', '风蚀', '光噪', '虚湮'
ANOMALIES = (FROST, FUSION_BURST, ELECTRO_FLARE, AERO_EROSION, SPECTRO_FRAZZLE, HAVOC_BANE)
# 谐度破坏: 给怪附加「X·偏移」(谐度·偏移 = 随便哪种偏移), 莫宁上的是「X·干涉」(技能说明里写的)
CONVERGE = '集谐'
TUNES = (RUPTURE, CONVERGE, STRAIN, STEADY)
RUPTURE_OFF, CONVERGE_OFF, STRAIN_OFF, STEADY_OFF = (f'{kind}偏移' for kind in TUNES)
RUPTURE_INT, CONVERGE_INT = f'{RUPTURE}干涉', f'{CONVERGE}干涉'
OFF_STATES = (RUPTURE_OFF, CONVERGE_OFF, STRAIN_OFF, STEADY_OFF)
# 同奏: 今汐/锁暝/心(同奏模态)放完技能会「获得同奏」, 切到「拥有响应同奏的能力」的人(锁暝、心)就是响应同奏
SYNC = '同奏'
SYNC_RESPOND = '响应同奏'
COORD = '协同攻击'


def effect_damage(anomaly):
    """异常效应自己的伤害记成的类别: 霜渐 -> 霜渐效应。"""
    return f'{anomaly}效应'


@dataclass(frozen=True)
class CharDamage:
    """一个角色: shares 自己打的伤害按类别分((类别, 占比), …, 加起来 1); applies 会给怪附加的(异常效应名、「震谐偏移」这种);
    shield 自己打伤害的时候身上有护盾的时间占比; team_shield 会给全队上盾; traits 同奏/响应同奏/协同攻击。"""
    shares: tuple
    applies: tuple = ()
    shield: float = 0.0
    team_shield: bool = False
    traits: tuple = ()

    def share(self, category):
        return dict(self.shares).get(category, 0.0)


def _d(shares, applies=(), shield=0.0, team_shield=False, traits=()):
    total = sum(shares.values()) or 1.0
    return CharDamage(tuple((key, value / total) for key, value in shares.items()), tuple(applies), shield,
                      team_shield, tuple(traits))


F, BU, EL, AE, SF, HB = (effect_damage(name) for name in ANOMALIES)

# 标签后面的注释: nanoka 上的官方标签(去掉「主力输出/快速协奏/生存治疗」和给队友的「X伤害加深」)
PROFILES = {
    # ---- 冷凝 ----
    'Sanhua': _d({SKILL: .40, LIB: .28, HEAVY: .10, INTRO: .10, BASIC: .05, ECHO: .07}),
    'Baizhi': _d({BASIC: .45, INTRO: .15, LIB: .10, SKILL: .10, ECHO: .20}, traits=(COORD,)),  # 协同攻击
    'Lingyang': _d({BASIC: .55, SKILL: .20, LIB: .10, HEAVY: .05, INTRO: .03, ECHO: .07}),  # 狮子状态的普攻
    'Zhezhi': _d({BASIC: .55, SKILL: .20, HEAVY: .08, LIB: .05, INTRO: .05, ECHO: .07}, traits=(COORD,)),  # 普攻伤害/协同攻击
    'Youhu': _d({SKILL: .50, LIB: .20, INTRO: .15, BASIC: .05, ECHO: .10}, traits=(COORD,)),  # 共鸣技能伤害
    'Carlotta': _d({SKILL: .74, OUTRO: .08, INTRO: .04, BASIC: .05, HEAVY: .02, ECHO: .07}),  # 共鸣技能伤害(解放也算技能)
    'Hiyuki': _d({LIB: .64, F: .18, BASIC: .04, SKILL: .05, INTRO: .02, ECHO: .07}, (FROST,)),  # 共鸣解放伤害/霜渐(霜冻效应)
    'Lucilla': _d({BASIC: .55, SKILL: .10, INTRO: .10, F: .15, ECHO: .10}, (FROST,)),  # 普攻伤害/霜渐/声骸技能伤害(两种模态)
    'Suisui': _d({BASIC: .52, HEAVY: .15, SKILL: .08, INTRO: .05, ECHO: .12, F: .08}, (FROST,)),  # 霜渐(加各种异常层数上限)
    # ---- 热熔 ----
    'Chixia': _d({SKILL: .50, LIB: .25, BASIC: .12, INTRO: .04, ECHO: .09}),
    'Encore': _d({BASIC: .55, LIB: .20, SKILL: .10, INTRO: .05, HEAVY: .03, ECHO: .07}),  # 普攻伤害
    'Mortefi': _d({LIB: .60, SKILL: .15, INTRO: .10, BASIC: .05, HEAVY: .03, ECHO: .07}, traits=(COORD,)),  # 共鸣解放伤害/协同攻击
    'Changli': _d({SKILL: .55, LIB: .25, BASIC: .07, INTRO: .04, HEAVY: .02, ECHO: .07}),  # 共鸣技能伤害
    'Brant': _d({BASIC: .65, SKILL: .10, LIB: .10, INTRO: .05, HEAVY: .03, ECHO: .07}, team_shield=True),  # 普攻伤害, 全队护盾
    'Lupa': _d({LIB: .60, SKILL: .13, BASIC: .10, INTRO: .05, ECHO: .12}),  # 共鸣解放伤害
    'Galbrena': _d({HEAVY: .52, ECHO: .37, OUTRO: .04, INTRO: .02, SKILL: .03, BASIC: .02}),  # 重击伤害(倍率里声骸技能类占 1/3)
    'Mornye': _d({LIB: .35, RUPTURE: .30, HEAVY: .10, SKILL: .10, BASIC: .05, INTRO: .03, ECHO: .07},
                 (RUPTURE_INT, CONVERGE_INT)),  # 震谐响应/集谐响应/偏谐值累积效率(上的是干涉)
    'Aemeath': _d({LIB: .58, BU: .07, RUPTURE: .10, BASIC: .07, SKILL: .04, INTRO: .04, ECHO: .10},
                  (FUSION_BURST, RUPTURE_OFF)),  # 共鸣解放伤害/聚爆/震谐响应(两种模态, 见 MODE_PROFILES)
    'Denia': _d({LIB: .70, BU: .10, BASIC: .05, INTRO: .05, ECHO: .10},
                (FUSION_BURST, CONVERGE_OFF)),  # 共鸣解放伤害/聚爆/谐度破坏增幅/集谐响应
    'Anna': _d({BASIC: .52, LIB: .19, SKILL: .08, INTRO: .03, ECHO: .08, STEADY: .10},
             (STEADY_OFF, RUPTURE_OFF)),  # 普攻伤害(月蚀、永夜都算普攻)/震谐响应/恒谐响应/谐度破坏增幅(两种模态, 见 MODE_PROFILES)
    'JingRan': _d({HEAVY: .76, BASIC: .08, SKILL: .05, INTRO: .03, ECHO: .08}, shield=0.7),  # 重击伤害, 打伤害时自己上盾
    # ---- 导电 ----
    'Calcharo': _d({LIB: .55, HEAVY: .12, SKILL: .10, BASIC: .10, INTRO: .06, ECHO: .07}),  # 共鸣解放伤害
    'Yinlin': _d({SKILL: .55, LIB: .20, HEAVY: .10, INTRO: .05, BASIC: .03, ECHO: .07}, traits=(COORD,)),  # 共鸣技能伤害/协同攻击
    'Yuanwu': _d({SKILL: .40, LIB: .25, BASIC: .15, INTRO: .10, ECHO: .10}, traits=(COORD,)),  # 协同攻击
    'Xiangliyao': _d({LIB: .65, SKILL: .12, BASIC: .10, INTRO: .05, ECHO: .08}),  # 共鸣解放伤害
    'Augusta': _d({HEAVY: .70, SKILL: .10, BASIC: .05, INTRO: .05, ECHO: .10}, shield=0.3),  # 重击伤害, 变奏时自己上盾
    'Douling': _d({LIB: .30, BASIC: .30, HEAVY: .10, INTRO: .15, ECHO: .12, EL: .03}, (ELECTRO_FLARE,)),  # 电磁
    'Rebecca': _d({BASIC: .60, STRAIN: .25, SKILL: .04, INTRO: .04, ECHO: .07},
                  (STRAIN_OFF,)),  # 普攻伤害/谐度破坏增幅/骇破响应
    'Hsin': _d({SKILL: .75, BASIC: .08, INTRO: .05, ECHO: .07, HEAVY: .05},
               traits=(SYNC, SYNC_RESPOND, COORD)),  # 共鸣技能伤害/协同攻击/电磁/同奏(两种模态, 见 MODE_PROFILES)
    'Suoming': _d({BASIC: .70, LIB: .12, SKILL: .04, INTRO: .03, ECHO: .08, HEAVY: .03},
                  traits=(SYNC, SYNC_RESPOND, COORD)),  # 普攻伤害/同奏
    'Lumi': _d({BASIC: .60, SKILL: .15, LIB: .12, INTRO: .05, ECHO: .08}),  # 普攻伤害
    # ---- 气动 ----
    'Yangyang': _d({SKILL: .35, BASIC: .30, LIB: .15, INTRO: .10, ECHO: .10}),
    'Aalto': _d({BASIC: .45, SKILL: .20, LIB: .15, INTRO: .10, ECHO: .10}),
    'Jiyan': _d({HEAVY: .75, BASIC: .05, SKILL: .05, INTRO: .04, OUTRO: .03, ECHO: .08}),  # 重击伤害
    'Jianxin': _d({HEAVY: .40, SKILL: .25, LIB: .15, BASIC: .05, INTRO: .05, ECHO: .10}, shield=0.4),  # 重击伤害, 自己上盾
    'Ciaccona': _d({LIB: .45, BASIC: .20, HEAVY: .10, INTRO: .10, AE: .05, ECHO: .10}, (AERO_EROSION,),
                   shield=0.15),  # 风蚀
    'Cartethyia': _d({BASIC: .45, LIB: .22, AE: .13, SKILL: .05, INTRO: .03, ECHO: .12}, (AERO_EROSION,)),  # 风蚀
    'Iuno': _d({LIB: .60, SKILL: .15, BASIC: .10, INTRO: .05, ECHO: .10}, shield=0.3),  # 共鸣解放伤害, 自己上盾
    'Qiuyuan': _d({HEAVY: .47, ECHO: .46, BASIC: .05, SKILL: .02}),  # 重击伤害(解放万钧一断等都算声骸技能)
    'Xigelika': _d({ECHO: .82, BASIC: .05, OUTRO: .05, INTRO: .03, SKILL: .02, HEAVY: .03}),  # 声骸技能伤害
    'Qingxiao': _d({BASIC: .35, HEAVY: .30, LIB: .15, SKILL: .05, INTRO: .03, OUTRO: .05, ECHO: .07},
                   (CONVERGE_OFF,)),  # 集谐响应
    # ---- 衍射 ----
    'Verina': _d({BASIC: .45, SKILL: .15, LIB: .10, INTRO: .10, ECHO: .20}, traits=(COORD,)),  # 协同攻击
    'ShoreKeeper': _d({BASIC: .45, SKILL: .10, LIB: .10, INTRO: .10, ECHO: .25}),
    'Phoebe': _d({LIB: .40, HEAVY: .25, SF: .10, BASIC: .05, SKILL: .05, INTRO: .05, OUTRO: .03, ECHO: .07},
                 (SPECTRO_FRAZZLE,)),  # 光噪
    'Zani': _d({HEAVY: .50, LIB: .20, SKILL: .12, BASIC: .05, INTRO: .03, SF: .03, ECHO: .07},
               (SPECTRO_FRAZZLE,)),  # 重击伤害/光噪
    'Linnai': _d({BASIC: .60, RUPTURE: .25, SKILL: .05, INTRO: .02, LIB: .02, ECHO: .06},
                 (RUPTURE_OFF, CONVERGE_OFF)),  # 普攻伤害/震谐响应/谐度破坏增幅/集谐响应(震谐、集谐两种模态)
    'Luhesi': _d({BASIC: .83, SKILL: .04, INTRO: .03, HEAVY: .03, ECHO: .07}, (CONVERGE_OFF,)),  # 普攻伤害/集谐响应
    'Lucy': _d({HEAVY: .55, STRAIN: .30, BASIC: .03, SKILL: .02, INTRO: .03, ECHO: .07},
               (STRAIN_OFF,)),  # 重击伤害/骇破响应
    'Lily': _d({BASIC: .40, HEAVY: .15, SKILL: .10, INTRO: .15, ECHO: .20}, shield=0.15),  # 给能响应同奏的队友加攻击
    'Jinhsi': _d({SKILL: .75, LIB: .08, BASIC: .05, INTRO: .04, ECHO: .08}, traits=(SYNC,)),  # 共鸣技能伤害/同奏(只给, 不会响应)
    # ---- 湮灭 ----
    'Taoqi': _d({LIB: .40, BASIC: .25, SKILL: .10, INTRO: .13, ECHO: .12}, shield=0.3),  # 共鸣解放伤害, 自己上盾
    'Danjin': _d({HEAVY: .45, SKILL: .30, LIB: .10, BASIC: .05, INTRO: .03, ECHO: .07}),
    'Camellya': _d({BASIC: .70, LIB: .08, INTRO: .06, OUTRO: .06, ECHO: .10}),  # 普攻伤害
    'Roccia': _d({HEAVY: .80, BASIC: .07, INTRO: .05, ECHO: .08}),  # 重击伤害(解放也算重击)
    'Cantarella': _d({BASIC: .65, SKILL: .10, INTRO: .08, HEAVY: .05, ECHO: .12}, traits=(COORD,)),  # 普攻伤害/协同攻击
    'Phrolova': _d({SKILL: .50, ECHO: .37, LIB: .03, BASIC: .03, INTRO: .04, HEAVY: .03}),  # 共鸣技能伤害(赫卡忒算声骸技能)
    'Chisa': _d({LIB: .60, BASIC: .15, SKILL: .05, INTRO: .05, HB: .03, ECHO: .12}, (HAVOC_BANE,),
                team_shield=True),  # 共鸣解放伤害/虚湮, 全队护盾
    'YangYangSp': _d({HEAVY: .65, BASIC: .10, INTRO: .05, OUTRO: .03, HB: .08, ECHO: .09}, (HAVOC_BANE,)),  # 重击伤害/虚湮
}

# 双模态角色: 按这支队用的模态取(characters.DUAL_MODES、MODE_RULES); 模态定不下来用 PROFILES 里那份
MODE_PROFILES = {
    ('Aemeath', '聚爆'): _d({LIB: .62, BU: .13, BASIC: .07, SKILL: .04, INTRO: .04, ECHO: .10}, (FUSION_BURST,)),
    ('Aemeath', '震谐'): _d({LIB: .55, RUPTURE: .20, BASIC: .07, SKILL: .04, INTRO: .04, ECHO: .10}, (RUPTURE_OFF,)),
    ('Hsin', '同奏'): PROFILES['Hsin'],
    ('Hsin', '电磁'): _d({SKILL: .67, EL: .08, BASIC: .08, INTRO: .05, ECHO: .07, HEAVY: .05}, (ELECTRO_FLARE,),
                       traits=(COORD,)),
    ('Lucilla', '霜渐'): PROFILES['Lucilla'],
    ('Lucilla', '声骸'): _d({ECHO: .72, SKILL: .12, INTRO: .10, BASIC: .06}),
    ('Denia', '聚爆'): _d({LIB: .70, BU: .10, BASIC: .05, INTRO: .05, ECHO: .10}, (FUSION_BURST,)),
    ('Denia', '集谐'): _d({LIB: .80, BASIC: .05, INTRO: .05, ECHO: .10}, (CONVERGE_OFF,)),
    ('Linnai', '震谐'): _d({BASIC: .60, RUPTURE: .25, SKILL: .05, INTRO: .02, LIB: .02, ECHO: .06}, (RUPTURE_OFF,)),
    ('Anna', '恒谐'): _d({BASIC: .55, LIB: .20, SKILL: .08, INTRO: .03, ECHO: .08, STEADY: .06}, (STEADY_OFF,)),
    ('Anna', '震谐'): _d({BASIC: .48, LIB: .17, SKILL: .07, INTRO: .02, ECHO: .08, RUPTURE: .18}, (RUPTURE_OFF,)),
    ('Linnai', '集谐'): _d({BASIC: .85, SKILL: .05, INTRO: .02, LIB: .02, ECHO: .06}, (CONVERGE_OFF,)),
}

ROVER_PROFILES = {
    Elements.SPECTRO: _d({LIB: .30, SKILL: .25, HEAVY: .15, BASIC: .15, INTRO: .05, ECHO: .10}, (SPECTRO_FRAZZLE,)),
    Elements.WIND: _d({SKILL: .55, LIB: .20, BASIC: .10, INTRO: .05, AE: .03, ECHO: .07}, (AERO_EROSION,)),
    Elements.HAVOC: _d({BASIC: .35, SKILL: .25, LIB: .20, HEAVY: .10, INTRO: .03, ECHO: .07}),
    Elements.ELECTRIC: _d({SKILL: .65, LIB: .15, BASIC: .08, INTRO: .04, ECHO: .08}, (ELECTRO_FLARE,)),
}

# 没打标签的人按定位用这份(新角色还没补的时候)
GENERIC = {
    CharType.MAIN_DPS: _d({SKILL: .30, LIB: .25, BASIC: .20, HEAVY: .10, INTRO: .05, ECHO: .10}),
    CharType.SUB_DPS: _d({SKILL: .30, LIB: .30, BASIC: .20, INTRO: .10, ECHO: .10}),
    CharType.HEALER: _d({BASIC: .40, SKILL: .20, LIB: .15, INTRO: .10, ECHO: .15}),
}

# ---- 队友的共鸣链(出分模型估一队的实力用; 用户 12-16 要的: 队友链数也要算, 特别是限定五星) ----
# 四星、常驻五星、漂泊者几链都不算(planner.counted_chain)。12-16 把 20 个限定五星副C、辅助的共鸣链原文(nanoka)过了一遍:
# 给全队的增伤多半在 2 链, 副C的 3、6 链加自己的伤害, 辅助别的链多是治疗、回能。分两块记。
# ① 给全队的: {几链: 全队多打多少}, 按主C练好以后的面板折成最终伤害: 伤害加成 40% ≈ 18%, 伤害加深 25% ≈ 15%,
#    攻击 40% ≈ 17%, 暴伤 50% ≈ 15%; 只加一类伤害、只给下一个登场的人的再打折。{} = 只加自己的
TEAM_CHAINS = {
    'Zhezhi': {4: .08}, 'Lucilla': {2: .10}, 'Suisui': {2: .15},
    'Anna': {2: .12, 6: .13}, ('Anna', '恒谐'): {2: .06, 6: .13},
    'Brant': {}, 'Lupa': {2: .18, 3: .10}, 'Mornye': {2: .11}, 'Denia': {2: .20}, ('Denia', '集谐'): {2: .12},
    'Yinlin': {4: .07}, 'Rebecca': {2: .15}, 'Suoming': {2: .09, 6: .06},
    'Ciaccona': {2: .17}, 'Iuno': {2: .25}, 'Qiuyuan': {2: .12},
    'ShoreKeeper': {2: .17}, 'Phoebe': {2: .11}, 'Linnai': {2: .11}, 'Lily': {2: .13},
    'Roccia': {2: .17}, 'Cantarella': {}, 'Chisa': {2: .22, 6: .04},
}
TEAM_CHAIN_DEFAULT = {2: .15}  # 表里没有的副C、辅助
# ② 自己多打的: 0~6 链打的是 0 链的几倍(同一份原文粗估); 当队友的主C照副C的算
OWN_CHAINS = {
    CharType.SUB_DPS: (1.0, 1.15, 1.35, 2.0, 2.15, 2.4, 3.6),
    CharType.HEALER: (1.0, 1.1, 1.2, 1.35, 1.4, 1.6, 3.2),
}


def team_chain(name, chain, role=None, mode=None):
    """这个队友 chain 链时共鸣链给全队的增伤(1.0 = 没有); mode = 他用的共鸣模态。"""
    gains = TEAM_CHAINS.get((name, mode), TEAM_CHAINS.get(name))
    if gains is None:
        gains = TEAM_CHAIN_DEFAULT if role in OWN_CHAINS else {}
    factor = 1.0
    for need, gain in gains.items():
        if chain >= need:
            factor *= 1 + gain
    return factor


def own_chain(role, chain):
    """队友 chain 链时自己打的是 0 链的几倍。"""
    table = OWN_CHAINS.get(role, OWN_CHAINS[CharType.SUB_DPS])
    return table[min(len(table) - 1, max(0, int(chain or 0)))]


# 一队里各人打的伤害占多少(和 matrix_model.boost_factor 一样): 挑大梁的主C 0.7、别的输出位 0.2、辅助 0.1, 再归一
LEAD_WEIGHT, DPS_WEIGHT, SUPPORT_WEIGHT = 0.7, 0.2, 0.1


def has_profile(name, rover_form=None):
    return (name == ROVER and rover_form in ROVER_PROFILES) or name in PROFILES


def role_of(name, rover_form=None):
    if name == ROVER:
        return rover_role(rover_form)
    info = char_info(name)
    return info.role if info is not None else CharType.MAIN_DPS


def element_of(name, rover_form=None):
    if name == ROVER:
        return rover_form
    info = char_info(name)
    return info.element if info is not None else None


def char_damage(name, rover_form=None, modes=None, members=()):
    """这个人的伤害构成(CharDamage)。双模态按 modes, 没给的按队友定; 漂泊者按形态; 没标签的按定位用通用的。"""
    mode = (modes or {}).get(name) or mode_by_team(name, members, rover_form)[0]
    if (name, mode) in MODE_PROFILES:
        return MODE_PROFILES[(name, mode)]
    if name == ROVER:
        return ROVER_PROFILES.get(rover_form) or GENERIC[CharType.MAIN_DPS]
    return PROFILES.get(name) or GENERIC.get(role_of(name, rover_form), GENERIC[CharType.MAIN_DPS])


@dataclass(frozen=True)
class Member:
    name: str
    weight: float  # 这人打的伤害占全队多少
    role: object
    element: object
    damage: CharDamage
    lead: bool = False


@dataclass(frozen=True)
class TeamDamage:
    """一支队的伤害构成: 各人(Member)按 weight 加起来。"""
    members: tuple

    def share(self, category=''):
        """全队伤害里这一类占多少: '' 全部; 伤害类型/「霜渐效应」; 属性(热熔…)按人的属性算。"""
        if not category:
            return 1.0
        return sum(member.weight * member_share(member, category) for member in self.members)

    def describe(self, top=4):
        """「共鸣技能 52% / 共鸣解放 21% / 普攻 9% / 声骸技能 7%」"""
        totals = {}
        for member in self.members:
            for category, value in member.damage.shares:
                totals[category] = totals.get(category, 0.0) + member.weight * value
        ranked = sorted(totals.items(), key=lambda item: -item[1])[:top]
        return ' / '.join(f'{category} {value:.0%}' for category, value in ranked if value >= 0.005)

    def applies(self):
        """队里会附加的东西(异常效应、谐度、偏移种类), 按出现顺序不重复。"""
        return tuple(dict.fromkeys(kind for member in self.members for kind in member.damage.applies))

    def traits(self):
        found = [kind for member in self.members for kind in member.damage.traits]
        if any(member.damage.team_shield or member.damage.shield for member in self.members):
            found.append('护盾')
        return tuple(dict.fromkeys(found))


ELEMENT_WORDS = {'冷凝': Elements.ICE, '热熔': Elements.FIRE, '导电': Elements.ELECTRIC, '气动': Elements.WIND,
                 '衍射': Elements.SPECTRO, '湮灭': Elements.HAVOC}


def member_share(member, category):
    element = ELEMENT_WORDS.get(category)
    if element is not None:
        return 1.0 if member.element == element else 0.0
    return member.damage.share(category)


def team_damage(members, rover_form=None, modes=None, lead=None):
    """一支队的伤害构成。lead = 挑大梁的主C(matrix_model.lead_of 挑的); None 时取第一个主C定位的人。"""
    members = tuple(members)
    roles = {name: role_of(name, rover_form) for name in members}
    if lead is None or lead not in members:
        lead = next((name for name in members if roles[name] == CharType.MAIN_DPS), None)
        if lead is None:
            lead = next((name for name in members if roles[name] == CharType.SUB_DPS), None)
    raw = {}
    for name in members:
        if name == lead:
            raw[name] = LEAD_WEIGHT
        elif roles[name] in (CharType.MAIN_DPS, CharType.SUB_DPS):
            raw[name] = DPS_WEIGHT
        else:
            raw[name] = SUPPORT_WEIGHT
    total = sum(raw.values()) or 1.0
    return TeamDamage(tuple(Member(name, raw[name] / total, roles[name], element_of(name, rover_form),
                                   char_damage(name, rover_form, modes, members), name == lead)
                            for name in members))


def missing_profiles(members, rover_form=None):
    """队里没打标签的人(按通用的算)。"""
    return [name for name in members if not has_profile(name, rover_form)]
