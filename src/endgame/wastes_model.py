"""冥歌海墟一支队打一格值多少、带的信物加多少(planner.plan_wastes 用; 按配队表、全自动分析两种算法)。
信物两种打法都按伤害构成挑(wastes_tokens.token_gain), 这里只管挑队时怎么算分。

按配队表(原来的排法): 队的分照配队表(Candidate.score), 一半以上的怪抗主C 属性扣 WASTES_RESIST_PENALTY; 带上金色信物的加
WASTES_GOLD_BONUS(差不多的两支先挑它)。

全自动分析(照深塔 12-17 的规矩, tower_model): 主C不逆这半场怪的抗性 → 主C命座高的先上 → 命座一样挑新角色;
信物、海域特性只有主C 0 链的队要认真看, 链越高越无所谓(buff_weight)。单位 = 主C一链, 乘 CORE_CHAIN_WEIGHT 换回配队的分:
  TeamFit.base(主C几链 + 配队原来的分、下位替代/凑的扣分、越新越高)
  - RESISTED: 一半以上的怪抗主C的属性(「怪物特性」写了这个抗性 = 全抗; 比满链和 0 链差得还多)
  + buff_weight(链) x (海域特性、带的信物、和怪同属性的人 让这队比一支「什么都不沾」的队多打多少; 多 20% 算一链)
无尽湍渊这种「怪物特性」写「无」的半场: 怪各是各的属性(放大镜里看, 怪抗自己的属性), 按抗这个属性的怪占几成算
(planner.wastes_resist_share)。用户 12-21: 抗冰的怪多就别上冰队, 抗暗的只有一只上暗队问题不大 —— 过半的照逆抗性扣
RESISTED, 少数几只抗主C的只算少打的那点伤害(和抗性同属性的队友一样, 算进 side)。
跟「什么都不沾」的队比: 敌人受到伤害提升、船长印章这种谁带都一样的不算进去, 不然低链的队平白多出一两链。
层和层之间人能重用(没有疲劳), 所以还是一层层挑上下半(planner._wastes_pair), 只是一支队值多少换成这里算的。
"""
import math

from src.endgame import wastes_tokens
from src.endgame.axis_catalog import KIND_FILL, KIND_GENERIC
from src.endgame.damage_profile import CharDamage, Member, TeamDamage
from src.endgame.matrix_model import lead_of
from src.endgame.planner import (
    CORE_CHAIN_WEIGHT, WASTES_GOLD_BONUS, WASTES_MAJORITY, WASTES_RESIST_PENALTY, team_element, wastes_resist_share,
)
from src.endgame.tower_buffs import floor_gain, parse_buffs
from src.endgame.tower_model import BUFF_CHAIN, RESISTED, SIDE_RESIST, TeamFit, buff_weight

# 「怪物特性」的抗性是那个属性抗性 +20%(nanoka 上每期写的「导电抗性增加20%」): 本来 10%, 变 30%
RESIST_SHARE = 0.7 / 0.9  # 和这抗性同属性的队友打的伤害剩这么多
# 无尽湍渊放大镜里的怪: 怪抗自己的属性 40%(同深塔 tower_model.SIDE_RESIST), 打它的伤害剩 SIDE_RESIST
NEUTRAL = TeamDamage((Member('', 1.0, None, None, CharDamage((('', 1.0),))),))  # 什么都不沾的队: 谁带都一样的才算给它
MADE_UP = (KIND_GENERIC, KIND_FILL)  # 按定位凑的、凑数的(几千支): 先按不带信物的分挑出前一截, 再和现成的队一起排


def pick_damage(candidate, roster=None):
    """一支队的伤害构成(打本时挑信物、写日志用; 和排配队时算的一样)。"""
    return TeamFit(candidate, roster).damage


class WastesModel:
    """一次排配队用一个(缓存每支队的伤害构成、每个信物给它乘多少)。auto = 全自动分析。"""

    def __init__(self, candidates, roster, options, tokens):
        self.auto = bool(options.tower_auto)
        self.roster, self.options, self.tokens = roster, options, tokens
        self._fits, self._gains, self._sea, self._values, self._ceilings = {}, {}, {}, {}, {}
        self._wanted = {}  # 谁 -> 哪几个主C的标准队要他(用了别的主C也等着用的队友扣一丁点, 同深塔)
        if self.auto:
            for candidate in candidates:
                if candidate.standard:
                    lead = lead_of(candidate.members, roster, candidate.entry.rover_form)
                    for name in candidate.members:
                        self._wanted.setdefault(name, set()).add(lead)
        self.neutral_token = max((wastes_tokens.token_gain(token, NEUTRAL) for token in tokens if token.rank > 0),
                                 default=1.0)

    def fit(self, candidate):
        fit = self._fits.get(id(candidate))
        if fit is None:
            fit = self._fits[id(candidate)] = TeamFit(candidate, self.roster)
            fit.shared = sum(len(self._wanted.get(name, set()) - {fit.lead})
                             for name in candidate.members if name != fit.lead)
        return fit

    def damage(self, candidate):
        """这队的伤害构成(damage_profile.TeamDamage, 双模态的人按这支队用的模态)。"""
        return self.fit(candidate).damage

    def gain(self, candidate, token):
        """带 token 让这队伤害乘多少。"""
        if token is None:
            return 1.0
        key = (id(candidate), token.name)
        if key not in self._gains:
            self._gains[key] = wastes_tokens.token_gain(token, self.damage(candidate))
        return self._gains[key]

    def share(self, slot, element):
        """这一格有几成的怪抗这个属性(planner.wastes_resist_share)。"""
        return wastes_resist_share(self.options, slot, element)

    def value(self, candidate, slot):
        """这支队打这一格值多少(配队的分, 不算信物)。"""
        key = (id(candidate), slot)
        if key not in self._values:
            self._values[key] = self._value(candidate, slot)
        return self._values[key]

    def _value(self, candidate, slot):
        if not self.auto:
            share = self.share(slot, team_element(candidate.members, candidate.entry.rover_form))
            return candidate.score - (WASTES_RESIST_PENALTY if share >= WASTES_MAJORITY else 0)
        fit = self.fit(candidate)
        value = fit.base - (RESISTED if self.share(slot, fit.element) >= WASTES_MAJORITY else 0.0)
        extra = self.side(fit, slot) * self.sea(fit, slot)
        return CORE_CHAIN_WEIGHT * (value + buff_weight(candidate.core_chain) * math.log(extra) / BUFF_CHAIN)

    def side(self, fit, slot):
        """和怪同属性的人打的伤害少了, 这队的伤害剩多少。主C被一半以上的怪抗另扣 RESISTED, 不在这里算;
        「怪物特性」写的抗性(+20%)全场都抗, 剩 RESIST_SHARE; 放大镜里的怪(无尽湍渊)抗自己的属性(40%),
        按抗的怪占几成算, 剩 SIDE_RESIST。"""
        featured = (self.options.wastes_resist or {}).get(slot, ())
        if not featured and not (self.options.wastes_monsters or {}).get(slot):
            return 1.0
        lost = 0.0
        for member in fit.damage.members:
            share = self.share(slot, member.element)
            if not share or (member.lead and share >= WASTES_MAJORITY):
                continue
            kept = RESIST_SHARE if member.element in featured else SIDE_RESIST
            lost += member.weight * share * (1 - kept)
        return 1 - lost

    def sea(self, fit, slot):
        """这一层的海域特性让这队比什么都不沾的队多打多少(没读到 1.0)。"""
        text = (self.options.wastes_features or {}).get(slot, '')
        if not text:
            return 1.0
        if text not in self._sea:
            buffs = parse_buffs(text)
            self._sea[text] = (buffs, floor_gain(buffs, NEUTRAL))
        buffs, neutral = self._sea[text]
        return floor_gain(buffs, fit.damage) / neutral

    def token_bonus(self, candidate, token):
        """这支队带 token 加多少分。"""
        if not self.auto:
            return WASTES_GOLD_BONUS if token is not None and token.tier == wastes_tokens.GOLD else 0
        return self._bonus(candidate, self.gain(candidate, token))

    def _bonus(self, candidate, gain):
        return CORE_CHAIN_WEIGHT * buff_weight(candidate.core_chain) * math.log(gain / self.neutral_token) / BUFF_CHAIN

    def ceiling(self, candidate):
        """不管次数, 带信物最多加多少分(排上下半时先估个上限)。"""
        if not self.auto:
            return WASTES_GOLD_BONUS
        if id(candidate) not in self._ceilings:
            best = max((self.gain(candidate, token) for token in self.tokens if token.rank > 0), default=1.0)
            self._ceilings[id(candidate)] = self._bonus(candidate, best)
        return self._ceilings[id(candidate)]

    def top(self, candidate, slot):
        """value + ceiling: 这支队打这一格最多值多少。"""
        return self.value(candidate, slot) + self.ceiling(candidate)

    def pool(self, candidates, slot, size):
        """全自动分析这一格自动挑的候选(最多 size 支): 现成的队都算上信物排; 按定位凑的先按不带信物的分挑出前 size 支
        (几千支挨个算信物太慢, 同深塔: 凑的只按 base 排), 再一起排。"""
        made_up = sorted((candidate for candidate in candidates if candidate.entry.kind in MADE_UP),
                         key=lambda candidate: self.value(candidate, slot), reverse=True)[:size]
        ready = [candidate for candidate in candidates if candidate.entry.kind not in MADE_UP]
        return sorted(ready + made_up, key=lambda candidate: self.top(candidate, slot), reverse=True)[:size]
