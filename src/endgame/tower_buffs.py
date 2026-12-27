"""深塔每层的深境干扰: 把右边那段说明拆开, 算一支队在这层的伤害乘多少(floor_gain, 1.0 = 没影响)。

写法和矩阵的增幅回路差不多, 「条件 + 加给谁 + 哪类伤害 + 提升多少」借 matrix_cards 拆; 深塔多这几样
(nanoka 上 1~45 期 137 条原文都过了一遍):
- 「敌方X抗性降低10%, Y抗性提升10%」: 按每个人自己的属性算。
- 「敌方全属性抗性提升15%。处于异常效应状态或谐度·偏移时移除」「受到的导电伤害不受该效果影响」: 队里有人做得到就当没有,
  做不到的少打。
- 除了「最终提升」还有普通的伤害加成、攻击、暴击伤害、加深: 按练好的面板折成最终伤害算几成(bonus_worth)。
「无视防御」「战斗开始 60 秒后越来越痛」「角色受到治疗时」这些哪支队上都一样, 不算。

只给全自动分析挑队用(tower_model), 主C 0 链的队才认真看它, 粗估就够。
"""
import re
from dataclasses import dataclass, replace

from src.char.BaseChar import Elements
from src.endgame.damage_profile import ANOMALIES, ELEMENT_WORDS, OFF_STATES, RUPTURE, STEADY, STRAIN, member_share
from src.endgame.matrix_cards import (
    _CONDITIONS, ENEMY_ANOMALY, SELF, SHIELD, TEAM, _target_share, _targets, member_uptime, normalize, parse_sentence,
)

ELEMENTS = '|'.join(ELEMENT_WORDS)
BASE_DAMAGE = 0.9  # 怪对别的属性 10% 抗性, 打进去九成: 抗性变 10% = 伤害变 0.1 / 0.9
WARD_UPTIME = 0.95  # 「处于异常效应状态时移除」: 上异常的队大部分时间没有它

# 「角色施放变奏技能时」: 哪支队都做得到, 按持续时间粗估占多少时间
CAST_UPTIME = {'施放变奏技能': 0.85, '施放共鸣技能': 0.8, '施放共鸣解放': 0.7, '施放声骸技能': 0.8, '施放谐度破坏': 0.5}
HIT_TYPES = {f'打{word}伤害': word for word in ('普攻', '重击', '共鸣技能', '共鸣解放', '声骸技能')}
HIT_FULL = 0.3  # 这类伤害占自己三成以上的, 「造成普攻伤害时」这种就算一直有
_TOWER_CONDITIONS = _CONDITIONS + (
    (ENEMY_ANOMALY, re.compile(r'敌人(?:身上)?(?:拥有|处于|带有)异常效应(?:状态)?时')),
    (SHIELD, re.compile(r'(?:获得任意|拥有)护盾(?:时|后)')),
    *((when, re.compile(rf'造成{word}伤害(?:时|后)')) for when, word in HIT_TYPES.items()),
    *((when, re.compile(rf'(?:施放|释放){when[2:]}技?(?:时|后)')) for when in CAST_UPTIME),
)

RES_RE = re.compile(rf'((?:(?:{ELEMENTS})抗性[和与及、，]?)+)(降低|提升|减少|增加)(\d{{1,2}})%')
RES_DOWN = ('降低', '减少')
WARD_RE = re.compile(r'全属性抗性提升(\d{1,2})%')
# 谁上都一样的: 不拆(不然「战斗开始60秒后」会当成没认出的条件)
SAME_FOR_ALL_RE = re.compile(r'战斗开始|无视目标|无视敌人|受到治疗|共鸣效率|额外施放范围攻击|角色处于后台')
# 换成矩阵卡的说法(normalize 以后再换)
_DIALECT = (
    (re.compile(r'敌方'), '敌人'),
    (re.compile(r'声骸(?=伤害|最终)'), '声骸技能'),
    (re.compile(r'对处于([^，。]*?)(?:状态)?下?的敌人造成伤害时'), r'敌人处于\1时'),
    (re.compile(r'状态下(?=时)'), ''),
    (re.compile(r'(附加[^，。]*?)(?:状态)?后(?=，)'), r'\1时'),
)


@dataclass(frozen=True)
class FloorBuffs:
    """一层的干扰拆开: res 哪些属性的抗性变多少((属性, -0.1), …); ward 全属性抗性提升多少(0 = 没有),
    ward_off 队里有人会上这些(异常效应名、「震谐偏移」、「护盾」、「震谐」伤害)就移除, ward_free 这些属性、类型的伤害
    不受它影响; effects 别的加成(Effect, amount 已经折成最终伤害)。"""
    res: tuple = ()
    ward: float = 0.0
    ward_off: tuple = ()
    ward_free: tuple = ()
    effects: tuple = ()


def bonus_worth(clause):
    """这一段写的是哪种加成, 折成最终伤害算几成: 伤害加成、攻击、暴击伤害都是和练度自带的相加, 没写的多。"""
    if '最终' in clause or '倍率' in clause:
        return 1.0
    if '加深' in clause or '受到' in clause:
        return 0.75
    if '暴击伤害' in clause:
        return 0.35
    if '暴击' in clause:
        return 0.7
    return 0.45 if '攻击' in clause or '伤害' in clause else 0.0


def _ward_words(sentence):
    """「处于异常效应状态或谐度·偏移时移除」-> 会上这些的队不吃全抗提升。"""
    found = list(ANOMALIES) if '异常效应' in sentence else [name for name in ANOMALIES if name in sentence]
    if '谐度偏移' in sentence:
        found += OFF_STATES
    found += [a + b for a, b in re.findall(r'(震谐|集谐|骇破|恒谐)(偏移|干涉)', sentence)]
    found += [word for word in (RUPTURE, STRAIN, STEADY) if re.search(rf'{word}伤害', sentence)]
    if '护盾' in sentence:
        found.append(SHIELD)
    return tuple(dict.fromkeys(found))


def parse_buffs(text):
    """「深境干扰」那段字(不带后面的挑战目标) -> FloorBuffs。"""
    text = normalize(text)
    for pattern, word in _DIALECT:
        text = pattern.sub(word, text)
    res = {ELEMENT_WORDS[word]: int(amount) / 100 * (-1 if change in RES_DOWN else 1)
           for words, change, amount in RES_RE.findall(text) for word in re.findall(ELEMENTS, words)}
    effects, ward, ward_off, ward_free = [], 0.0, (), ()
    # 「移除」「不受该效果影响」只认全抗提升那句和紧跟着它的几句; 隔了别的加成以后再出现的说的是别的(以前整段后面都当它的)
    about_ward = False
    for sentence in RES_RE.sub('。', text).split('。'):  # 抗性那条后面常没有句号
        if not sentence or SAME_FOR_ALL_RE.search(sentence):
            continue
        match = WARD_RE.search(sentence)
        if match:
            ward, about_ward = int(match[1]) / 100, True
        if about_ward and '不受' in sentence:
            ward_free += _targets(sentence)
            ward_off += (SHIELD,) if '护盾' in sentence else ()
        elif about_ward and '移除' in sentence:
            ward_off += _ward_words(sentence)
        elif not match:
            about_ward = False
            effects += parse_sentence(sentence, _TOWER_CONDITIONS, bonus_worth)[0]
    return FloorBuffs(tuple(res.items()), ward, ward_off, ward_free, tuple(
        replace(effect, who=SELF) if effect.when in HIT_TYPES and not re.search('全队|队伍中', effect.text) else effect
        for effect in effects))


def _uptime(effect, member, team):
    if effect.when in CAST_UPTIME:
        return CAST_UPTIME[effect.when]
    if effect.when in HIT_TYPES:
        return min(1.0, member.damage.share(HIT_TYPES[effect.when]) / HIT_FULL)
    return member_uptime(effect, member, team)


def _ward_lifted(buffs, team):
    """这队能不能把「全属性抗性提升」去掉。"""
    for member in team.members:
        damage = member.damage
        if set(buffs.ward_off) & set(damage.applies) or any(
                damage.share(kind) > 0 for kind in (RUPTURE, STRAIN, STEADY) if kind in buffs.ward_off):
            return True
        if SHIELD in buffs.ward_off and (damage.team_shield or damage.shield >= 0.5):
            return True
    return False


def member_gain(buffs, member, team):
    """这个人在这层打的伤害乘多少。"""
    gain = 1.0
    for effect in buffs.effects:
        uptime = max(_uptime(effect, other, team) for other in team.members) if effect.who == TEAM \
            else _uptime(effect, member, team)
        gain += effect.amount * uptime * _target_share(member, effect.targets)
    for element, change in buffs.res:
        if member.element == element:
            gain *= 1 - change / BASE_DAMAGE
    if buffs.ward:
        hurt = 1 - WARD_UPTIME if _ward_lifted(buffs, team) else 1.0
        free = min(1.0, sum(member_share(member, word) for word in buffs.ward_free))
        gain *= 1 - buffs.ward / BASE_DAMAGE * hurt * (1 - free)
    return gain


def floor_gain(buffs, team):
    """这层的干扰让这队(damage_profile.TeamDamage)的伤害乘多少。"""
    return sum(member.weight * member_gain(buffs, member, team) for member in team.members)
