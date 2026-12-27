"""角色信息: 类名、中文名、定位、元素, 以及工坊说明里会出现的别名。

类名、定位、元素都取框架登记的(src/char/CharFactory.py 的 char_dict), 这里只补中文名和别名。
中文名不走界面翻译: 单测和打本任务里 og.app 可能还没有, 而且要拿它去解析工坊说明里的「位置：一号位守岸人」。

漂泊者在框架里四种形态是同一个类(Rover, 战斗时按协奏环颜色认形态), 配队要分开:
光主/风主/暗主/雷主 各有各的共鸣链、各配各的轴(心雷穗是雷主, 卡夏风是风主, 赞菲光是光主)。
"""
from dataclasses import dataclass, field
from functools import lru_cache

from src.char.BaseChar import CharType, Elements

# 简体中文名(游戏内), 新角色登记进 CharFactory 时这里补一行; 没补的显示英文名
ZH_NAMES = {
    'Aalto': '秋水', 'Yangyang': '秧秧', 'YangYangSp': '秧秧·玄翎', 'Yinlin': '吟霖', 'Verina': '维里奈',
    'ShoreKeeper': '守岸人', 'Suisui': '穗穗', 'Taoqi': '桃祈', 'Rover': '漂泊者', 'Encore': '安可',
    'Jianxin': '鉴心', 'Sanhua': '散华', 'Jinhsi': '今汐', 'Yuanwu': '渊武', 'Changli': '长离',
    'Chixia': '炽霞', 'Danjin': '丹瑾', 'Baizhi': '白芷', 'Calcharo': '卡卡罗', 'Jiyan': '忌炎',
    'Lingyang': '凌阳', 'Mortefi': '莫特斐', 'Zhezhi': '折枝', 'Xiangliyao': '相里要', 'Camellya': '椿',
    'Youhu': '釉瑚', 'Carlotta': '珂莱塔', 'Roccia': '洛可可', 'Phoebe': '菲比', 'Brant': '布兰特',
    'Cantarella': '坎特蕾拉', 'Zani': '赞妮', 'Ciaccona': '夏空', 'Cartethyia': '卡提希娅', 'Lupa': '露帕',
    'Phrolova': '弗洛洛', 'Augusta': '奥古斯塔', 'Iuno': '尤诺', 'Galbrena': '嘉贝莉娜', 'Qiuyuan': '仇远',
    'Chisa': '千咲', 'Denia': '达妮娅', 'Douling': '卜灵', 'Linnai': '琳奈', 'Mornye': '莫宁',
    'Aemeath': '爱弥斯', 'Xigelika': '西格莉卡', 'Luhesi': '陆·赫斯', 'Hiyuki': '绯雪', 'Lucilla': '洛瑟菈',
    'Lucy': '露西', 'Lumi': '灯灯', 'Rebecca': '丽贝卡', 'Qingxiao': '清宵', 'JingRan': '景燃',
    'Hsin': '心', 'Suoming': '锁暝', 'Lily': '莉莉', 'Anna': '安娜',
}

# 工坊说明里的其它写法(异体字、简称、漂泊者的各形态)。中文名本身不用再写
EXTRA_ALIASES = {
    'Suoming': ('锁瞑',),
    'Lucilla': ('洛瑟拉', '洛瑟莉'),
    'ShoreKeeper': ('守岸',),
    'Rover': ('雷主', '风主', '光主', '暗主', '漂泊'),
    'YangYangSp': ('秧秧玄翎', '玄翎'),
    'Luhesi': ('陆赫斯',),
    'Xigelika': ('西格',),
    'Cartethyia': ('卡提',),
    'Carlotta': ('柯莱塔',),
    'Zani': ('赞尼',),
    'Galbrena': ('嘉贝',),
    'Brant': ('船长',),
    'Chixia': ('赤霞',),
    'Qingxiao': ('清霄',),
    'Denia': ('达尼娅',),
    'Aemeath': ('小爱',),
}

# 队名里的单字简称(「心锁守」「爱琳莫」「柯折卜」), 只在已知队员里用来认人, 避免「露」这种两个人都能叫的。
# 一个人可以有几种叫法(漂泊者按形态叫「心雷穗」「卡夏风」「赞菲光」), 用 short_names() 取
SHORT_NAMES = {
    'Hsin': '心', 'Suoming': '锁', 'ShoreKeeper': '守', 'Verina': '维', 'Suisui': '穗', 'Douling': '卜',
    'Rover': ('雷', '风', '光', '暗'), 'Jinhsi': '汐', 'Lily': '莉', 'Chisa': '千', 'Aemeath': '爱', 'Denia': '达',
    'Linnai': '琳', 'Mornye': '莫', 'Hiyuki': '绯', 'Lucilla': '洛', 'Cartethyia': '卡', 'Ciaccona': '夏',
    'Galbrena': '嘉', 'Lupa': '露', 'Lucy': '露', 'Rebecca': '丽', 'Cantarella': '坎', 'Phrolova': '弗',
    'Carlotta': '柯', 'Zhezhi': '折', 'Zani': '赞', 'Phoebe': '菲', 'Xigelika': '西', 'Qiuyuan': '仇',
    'JingRan': '景', 'Iuno': '月', 'Augusta': '日', 'Qingxiao': '清', 'YangYangSp': '秧', 'Sanhua': '散',
    'Camellya': '椿', 'Changli': '长', 'Youhu': '釉', 'Chixia': '炽', 'Brant': '布', 'Jiyan': '忌',
    'Mortefi': '莫', 'Baizhi': '白', 'Encore': '安', 'Anna': ('娜', '安'),
}

ELEMENT_ZH = {
    Elements.SPECTRO: '衍射', Elements.ELECTRIC: '导电', Elements.FIRE: '热熔',
    Elements.ICE: '冷凝', Elements.WIND: '气动', Elements.HAVOC: '湮灭',
}
ROLE_ZH = {CharType.MAIN_DPS: '主C', CharType.SUB_DPS: '副C', CharType.HEALER: '辅助'}

ROVER = 'Rover'

# 命座不算「高命座」的人(配队排先后时不看他们几链): 四星、常驻五星(歪出来的)、漂泊者(剧情送链)。
# 他们 6 链很常见, 说明不了队强(12-11 用户的角色库: 6 链的除了心、爱弥斯、绯雪全是这几类)。
# 12-11 网上核对过: 卜灵、灯灯、釉瑚是四星, 丽贝卡、莉莉是限定五星, 常驻池到 3.8 还是这五个; 以后出了四星在这里补
# 四星单独一份: 导出队伍时他们没有专武可选
FOUR_STARS = frozenset({
    'Aalto', 'Baizhi', 'Chixia', 'Danjin', 'Douling', 'Lumi', 'Mortefi', 'Sanhua', 'Taoqi', 'Yangyang', 'Youhu',
    'Yuanwu',
})
CHEAP_CHAINS = FOUR_STARS | frozenset({
    # 常驻五星
    'Calcharo', 'Encore', 'Jianxin', 'Lingyang', 'Verina',
    'Rover',
})
# 角色新旧看框架的登记顺序(planner.release_rank); 登记的位置和上线先后对不上的, 在这里写他排在谁后面。
# 12-17 照 nanoka 上游戏头像的编号核对的(秧秧·玄翎登记在秧秧后面, 以前被当成最老的角色)
RELEASE_AFTER = {
    'ShoreKeeper': 'Xiangliyao', 'Lumi': 'Camellya', 'Denia': 'Aemeath', 'YangYangSp': 'Rebecca',
    'Suisui': 'YangYangSp',
}
# 终焉矩阵里有两点疲劳的人(能上两队; 用户 12-11 说的奶位), 别人一点。稳态、奇点各算各的
MATRIX_TWO_STAMINA = frozenset({'Baizhi', 'Verina', 'ShoreKeeper', 'Mornye', 'Suisui', 'Lily'})


def matrix_stamina(name):
    """这人在矩阵里能上几队。"""
    return 2 if name in MATRIX_TWO_STAMINA else 1


# 漂泊者的四种形态, 也是角色库里格子的顺序: 光 风 暗 雷
ROVER_FORMS = (Elements.SPECTRO, Elements.WIND, Elements.HAVOC, Elements.ELECTRIC)
ROVER_FORM_ZH = {Elements.SPECTRO: '光主', Elements.WIND: '风主', Elements.HAVOC: '暗主', Elements.ELECTRIC: '雷主'}
# 工坊名字/说明里形态的写法
ROVER_FORM_WORDS = {
    Elements.SPECTRO: ('衍射漂泊者', '光主', '光漂'),
    Elements.WIND: ('气动漂泊者', '风主', '风漂'),
    Elements.HAVOC: ('湮灭漂泊者', '暗主', '暗漂'),
    Elements.ELECTRIC: ('导电漂泊者', '雷主', '雷漂'),
}
# 名字说明里都没写形态时按队友猜(内置标准队也靠它): 心的队是雷主, 卡提/夏空的队是风主, 菲比/赞妮的队是光主
ROVER_FORM_BY_TEAMMATE = {
    'Hsin': Elements.ELECTRIC,
    'Cartethyia': Elements.WIND,
    'Ciaccona': Elements.WIND,
    'Phoebe': Elements.SPECTRO,
    'Zani': Elements.SPECTRO,
}


# 有两种共鸣模态的角色(编队卡片上带 ✦): 模态名照游戏里「共鸣模态·同奏」的写法, 顺序 = 切换面板上左右两个图标
# (12-16 实机一个个切过, 照游戏弹的「已切换为共鸣模态·X」核对的; 达妮娅没有这个角色, 照技能说明里写的先后,
# 另外四个的先后都和左右对得上)
DUAL_MODES = {
    'Hsin': ('同奏', '电磁'),
    'Aemeath': ('震谐', '聚爆'),
    'Lucilla': ('霜渐', '声骸'),
    'Denia': ('聚爆', '集谐'),
    'Linnai': ('震谐', '集谐'),
    'Anna': ('恒谐', '震谐'),  # 12-22 在大世界编队页核对的: 右边那个图标和爱弥斯、琳奈的震谐是同一个
}
# 这支队用哪个模态: 轴的名字/说明/校正表写了的照写的(手法是照那个模态写的), 没写的按队友定——两种模态各要队友给不同的
# 东西, 队里有谁就用哪种。从上往下第一条队里有这些人的算: 写类名的是这个人(漂泊者连形态一起写), 写属性的是「这个属性的
# 主C」, 写 MAIN_DPS 的是随便哪个主C, None = 不管队友是谁; 一条都对不上就不切(照游戏里现在的)。第三项是为什么(日志里写,
# 前面接那几个队友的名字)。
# 依据是技能原文(nanoka 4.0.3, 12-16), 我们队伍代码注释里写明模态的 6 支队都和这张表一致
MODE_RULES = {
    'Hsin': (
        ('同奏', ('Suoming', 'Jinhsi'), '能获得同奏, 心才响应得了'),
        ('电磁', ('Douling', (ROVER, Elements.ELECTRIC)), '给怪挂电磁'),
        ('电磁', ('Suisui', 'Chisa'), '加电磁层数上限'),
        ('同奏', ('Lily',), '只给能响应同奏的人加攻击'),
    ),
    'Aemeath': (
        ('聚爆', ('Denia',), '给怪挂聚爆、加深聚爆'),
        ('震谐', ('Linnai', 'Mornye'), '能响应震谐'),
        ('聚爆', ('Chisa', 'Suisui'), '加聚爆层数上限'),
    ),
    'Lucilla': (
        ('声骸', ('Xigelika', 'Galbrena', 'Qiuyuan', 'Phrolova'), '靠声骸技能打伤害, 她给声骸技能加成、加深'),
        ('霜渐', (Elements.ICE, 'Suisui'), '是冷凝, 她降冷凝抗性、加深霜渐'),
    ),
    'Denia': (
        ('集谐', ('Luhesi', 'Qingxiao'), '能挂集谐, 吃她的全伤害加深'),
        ('聚爆', (Elements.FIRE,), '是热熔, 她给全队热熔加成、加深聚爆'),
        ('集谐', (CharType.MAIN_DPS,), '不是热熔, 用给下一个人全伤害加深的'),
    ),
    'Linnai': (
        ('集谐', ('Luhesi', 'Qingxiao'), '能响应集谐'),
        ('震谐', None, '没有要集谐的主C, 震谐她自己就能响应'),
    ),
    # 4.0 技能原文 + 攻略: 恒谐延奏多给 25% 普攻加深; 震谐延奏对能挂震谐·偏移的人给到 40% 全伤害加深
    'Anna': (
        ('恒谐', ('Suoming', 'Camellya'), '打普攻伤害, 吃恒谐延奏的普攻加深'),
        ('震谐', ('Aemeath', 'Linnai', 'Mornye'), '能响应震谐, 给安娜回嗜血'),
    ),
}


def mode_by_team(name, members, rover_form=None):
    """轴没写模态的双模态角色按队友定用哪个(MODE_RULES) -> (模态, 为什么); 定不下来 (None, '')。"""
    if rover_form is None:
        rover_form = ROVER_FORM_BY_TEAMMATE.get(name)
    for mode, partners, why in MODE_RULES.get(name, ()):
        if partners is None:
            return mode, why
        mates = [mate for mate in members if mate != name and _is_partner(mate, partners, rover_form)]
        if mates:
            return mode, '、'.join(member_zh(mate, rover_form) for mate in mates) + why
    return None, ''


def _is_partner(mate, partners, rover_form):
    if mate == ROVER:
        key, role, element = (ROVER, rover_form), rover_role(rover_form), rover_form
    else:
        info = char_info(mate)
        key, role, element = mate, info and info.role, info and info.element
    return key in partners or (role == CharType.MAIN_DPS and (role in partners or element in partners))


def team_modes(members, written=None, rover_form=None):
    """这支队里双模态角色各用哪个模态 {类名: 模态}: written(轴里写的)有的照写的, 没有的按队友定; 定不下来的不放。"""
    modes = {}
    for name in members:
        mode = (written or {}).get(name) or mode_by_team(name, members, rover_form)[0]
        if mode and name in DUAL_MODES:
            modes[name] = mode
    return modes


def rover_role(form):
    """漂泊者的定位跟着形态走, 和框架 Rover.get_char_type 一致: 雷主(和还没认出形态时)当副C, 其余当主C。"""
    return CharType.MAIN_DPS if form in (Elements.SPECTRO, Elements.HAVOC, Elements.WIND) else CharType.SUB_DPS


def short_names(class_name):
    names = SHORT_NAMES.get(class_name, ())
    return (names,) if isinstance(names, str) else tuple(names)


@dataclass(frozen=True)
class CharInfo:
    class_name: str
    display_name: str  # 英文显示名, 工坊索引里写的就是它
    zh_name: str
    role: CharType
    element: Elements | None
    aliases: tuple = field(default=())

    @property
    def role_zh(self):
        return ROLE_ZH.get(self.role, '')

    @property
    def element_zh(self):
        return ELEMENT_ZH.get(self.element, '') if self.element is not None else ''


@lru_cache(maxsize=1)
def _build():
    from src.char.CharFactory import char_dict
    from src.char.CustomCharLoader import get_english_char_name
    infos = {}
    for info in char_dict.values():
        cls_name = info['cls'].__name__
        if cls_name in infos:
            continue
        ring = info.get('ring_index', -1)
        element = Elements(ring) if isinstance(ring, int) and ring in Elements._value2member_map_ else None
        zh = ZH_NAMES.get(cls_name) or get_english_char_name(cls_name)
        aliases = tuple(dict.fromkeys((zh, *EXTRA_ALIASES.get(cls_name, ()))))
        infos[cls_name] = CharInfo(
            class_name=cls_name,
            display_name=get_english_char_name(cls_name),
            zh_name=zh,
            role=info.get('char_type', CharType.MAIN_DPS),
            element=element,
            aliases=aliases,
        )
    return infos


def all_characters():
    """{类名: CharInfo}, 框架登记过的全部角色(每人一条)。"""
    return dict(_build())


def char_info(class_name):
    return _build().get(class_name)


def zh_name(class_name):
    info = char_info(class_name)
    return info.zh_name if info else str(class_name)


def member_zh(class_name, rover_form=None, modes=None):
    """显示用的名字; 漂泊者知道形态时写「雷主」, 双模态角色知道用哪个模态时写「心(电磁)」。"""
    if class_name == ROVER and rover_form in ROVER_FORM_ZH:
        return ROVER_FORM_ZH[rover_form]
    mode = (modes or {}).get(class_name)
    return f'{zh_name(class_name)}({mode})' if mode else zh_name(class_name)


def team_zh(members, rover_form=None, modes=None):
    return '/'.join(member_zh(name, rover_form, modes) for name in members)


@lru_cache(maxsize=1)
def _display_lookup():
    lookup = {}
    for cls_name, info in _build().items():
        lookup[cls_name.casefold()] = cls_name
        lookup[info.display_name.casefold()] = cls_name
    return lookup


def class_from_display(name):
    """工坊索引的英文显示名(或类名) -> 框架类名; 认不出返回 None。"""
    return _display_lookup().get(str(name or '').strip().casefold())


def match_member(token, members):
    """一小段文字(「莫宁」「锁瞑」「心」) 在 members 里是谁; 认不出返回 None。

    先比完整名字和别名(取最长的那个, 「秧秧·玄翎」不会被「秧秧」抢走), 都不像再比单字简称。
    """
    token = str(token or '').strip()
    if not token:
        return None
    best, best_len = None, 0
    for name in members:
        info = char_info(name)
        if info is None:
            continue
        for alias in info.aliases:
            if alias and token.startswith(alias) and len(alias) > best_len:
                best, best_len = name, len(alias)
    if best is not None:
        return best
    hits = [name for name in members if short_names(name) and token.startswith(short_names(name))]
    return hits[0] if len(hits) == 1 else None
