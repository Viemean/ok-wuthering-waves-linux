"""分享队伍代码时作者填的配置: 场景、号位、样本(链数/武器/精炼)、共效、说明。

存在 team.json 的 "details" 里, 角色按号位排(第一个是 1 号位):

    "details": {
      "version": 1,
      "scenes": ["matrix", "tower"],
      "any_slot": false,
      "members": [
        {"char": "Danjin", "chain": 0, "weapon": "other", "weapon_name": "…", "refine": 5, "er": 125},
        {"char": "Rover", "form": "havoc", "chain": 6, "weapon": "any", "refine": null, "er": 140},
        {"char": "ShoreKeeper", "chain": 0, "weapon": "signature", "weapon_name": "", "refine": 1, "er": null}
      ],
      "notes": "第一行是工坊列表里那一行\\n其余是实测、提醒"
    }

description 里再按作者界面语言拼一份同样内容的文字: 旧版 coco-ww、工坊网页和自动打本的说明解析都只认 description。
这里不碰 Qt, 翻译和角色名由调用方传进来(compose_description / card_html 的 tr、name)。
"""
import html
import json
import re
from pathlib import Path

from ok import Logger
from src.endgame.characters import FOUR_STARS, ROVER, ROVER_FORM_BY_TEAMMATE, ROVER_FORM_ZH, zh_name

logger = Logger.get_logger(__name__)

DETAILS_KEY = "details"
DETAILS_VERSION = 1

SCENE_MATRIX, SCENE_TOWER, SCENE_WASTES, SCENE_FARM, SCENE_GENERAL = "matrix", "tower", "wastes", "farm4c", "general"
SCENES = (SCENE_MATRIX, SCENE_TOWER, SCENE_WASTES, SCENE_FARM, SCENE_GENERAL)
# 英文是翻译的原文(界面用 translate_ui 翻), 中文写在 CharacterCodeTab 的兜底表里
SCENE_TEXT = {
    SCENE_MATRIX: "Matrix", SCENE_TOWER: "Tower", SCENE_WASTES: "Wastes",
    SCENE_FARM: "4C farming", SCENE_GENERAL: "General",
}
SCENE_ZH = {SCENE_MATRIX: "矩阵", SCENE_TOWER: "深塔", SCENE_WASTES: "海墟", SCENE_FARM: "刷4C", SCENE_GENERAL: "通用"}

ROVER_FORMS = ("spectro", "aero", "havoc", "electro")
ROVER_FORM_TEXT = {
    "spectro": "Spectro Rover", "aero": "Aero Rover", "havoc": "Havoc Rover", "electro": "Electro Rover",
}
ROVER_FORM_SHORT = {"spectro": "光", "aero": "风", "havoc": "暗", "electro": "雷"}

WEAPON_SIGNATURE, WEAPON_OTHER, WEAPON_ANY = "signature", "other", "any"
WEAPONS = (WEAPON_SIGNATURE, WEAPON_OTHER, WEAPON_ANY)

MAX_CHAIN = 6
MAX_REFINE = 5
MAX_ER = 500
MAX_NOTES = 4000
MAX_WEAPON_NAME = 40

EXPORT_DRAFTS_FILE = "team_export.json"


class DetailsError(ValueError):
    """填的东西不全或不对; args[0] 是给界面翻译用的英文原文, field 指向出错的那一项。"""

    def __init__(self, message, field=None, member=None):
        super().__init__(message)
        self.field = field
        self.member = member


def has_signature(class_name):
    """四星没有专武可选。"""
    return class_name not in FOUR_STARS


def rover_form_from_element(element):
    """Elements -> "havoc" 这种写法; 认不出 None。"""
    from src.char.BaseChar import Elements
    return {
        Elements.SPECTRO: "spectro", Elements.WIND: "aero", Elements.HAVOC: "havoc", Elements.ELECTRIC: "electro",
    }.get(element)


def rover_form_element(form):
    from src.char.BaseChar import Elements
    return {
        "spectro": Elements.SPECTRO, "aero": Elements.WIND, "havoc": Elements.HAVOC, "electro": Elements.ELECTRIC,
    }.get(form)


def guess_rover_form(team):
    """队里有漂泊者时按队友猜形态(心→雷主、卡提/夏空→风主、菲比/赞妮→光主), 猜不出 None。"""
    for mate in team:
        if mate in ROVER_FORM_BY_TEAMMATE:
            return rover_form_from_element(ROVER_FORM_BY_TEAMMATE[mate])
    return None


def _int(value, low, high, message, field, member):
    if isinstance(value, bool):
        raise DetailsError(message, field, member)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise DetailsError(message, field, member) from None
    if number != value and not (isinstance(value, str) and value.strip().isdigit()):
        raise DetailsError(message, field, member)
    if not low <= number <= high:
        raise DetailsError(message, field, member)
    return number


def clean_details(raw, team):
    """校验并整理 details; 不全或不对就抛 DetailsError。team 是三个类名(任意顺序)。"""
    if not isinstance(raw, dict):
        raise DetailsError("Team details are missing")
    team = {str(name) for name in team}
    scenes = raw.get("scenes")
    if not isinstance(scenes, (list, tuple)):
        raise DetailsError("Pick at least one scene", "scenes")
    scenes = [scene for scene in SCENES if scene in set(scenes)]
    if SCENE_GENERAL in scenes:
        scenes = [SCENE_GENERAL]
    if not scenes:
        raise DetailsError("Pick at least one scene", "scenes")

    members = raw.get("members")
    if not isinstance(members, (list, tuple)) or len(members) != 3:
        raise DetailsError("Team details must list the 3 characters", "members")
    cleaned = []
    for member in members:
        if not isinstance(member, dict):
            raise DetailsError("Team details must list the 3 characters", "members")
        name = str(member.get("char") or "")
        if name not in team or any(item["char"] == name for item in cleaned):
            raise DetailsError("Team details must list the 3 characters", "members")
        item = {"char": name}
        if name == ROVER:
            form = member.get("form")
            if form not in ROVER_FORMS:
                raise DetailsError("Pick the Rover form", "form", name)
            item["form"] = form
        item["chain"] = _int(member.get("chain"), 0, MAX_CHAIN, "Chain must be 0 to 6", "chain", name)
        weapon = member.get("weapon")
        if weapon not in WEAPONS or (weapon == WEAPON_SIGNATURE and not has_signature(name)):
            raise DetailsError("Pick a weapon", "weapon", name)
        item["weapon"] = weapon
        weapon_name = str(member.get("weapon_name") or "").strip()
        if weapon == WEAPON_OTHER:
            if not weapon_name:
                raise DetailsError("Enter the weapon name", "weapon_name", name)
            if len(weapon_name) > MAX_WEAPON_NAME:
                raise DetailsError("The weapon name is too long", "weapon_name", name)
        item["weapon_name"] = weapon_name if weapon == WEAPON_OTHER else ""
        if weapon == WEAPON_ANY:
            item["refine"] = None
        else:
            item["refine"] = _int(member.get("refine"), 1, MAX_REFINE, "Rank must be 1 to 5", "refine", name)
        er = member.get("er")
        if er is None or (isinstance(er, str) and not er.strip()):
            item["er"] = None
        else:
            item["er"] = _int(er, 1, MAX_ER, "Energy Regen must be a number", "er", name)
        cleaned.append(item)

    notes = str(raw.get("notes") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not notes:
        raise DetailsError("Write the notes", "notes")
    if len(notes) > MAX_NOTES:
        raise DetailsError("The notes are too long", "notes")
    return {
        "version": DETAILS_VERSION,
        "scenes": scenes,
        "any_slot": bool(raw.get("any_slot")),
        "members": cleaned,
        "notes": notes,
    }


def read_details(manifest, team=None):
    """team.json / 工坊索引里的 details, 不对就当没有(None)。team 不给时按 details 自己列的人认。"""
    if not isinstance(manifest, dict):
        return None
    raw = manifest.get(DETAILS_KEY)
    if not isinstance(raw, dict):
        return None
    if team is None:
        members = raw.get("members")
        if not isinstance(members, (list, tuple)):
            return None
        team = [member.get("char") for member in members if isinstance(member, dict)]
    try:
        return clean_details(raw, team)
    except DetailsError as e:
        logger.debug(f"ignore bad team details: {e}")
        return None


# ---------------- 拼说明 ----------------

def _identity(message):
    return message


def zh_member_name(member):
    """中文名, 漂泊者按形态写「暗主」。"""
    if member.get("char") == ROVER and member.get("form") in ROVER_FORMS:
        return ROVER_FORM_ZH[rover_form_element(member["form"])]
    return zh_name(member.get("char"))


def _notes_lines(details):
    return [line.rstrip() for line in details["notes"].split("\n")]


def summary_line(details):
    """说明第一行(工坊列表里显示的那一行)。"""
    for line in _notes_lines(details):
        if line.strip():
            return line.strip()
    return ""


def weapon_text(member, tr=_identity):
    weapon = member["weapon"]
    if weapon == WEAPON_ANY:
        return tr("Any weapon")
    if weapon == WEAPON_SIGNATURE:
        return tr("Signature R{refine}").format(refine=member["refine"])
    return tr("{weapon} R{refine}").format(weapon=member["weapon_name"], refine=member["refine"])


def er_text(member, tr=_identity):
    return str(member["er"]) if member["er"] is not None else tr("No requirement")


def detail_lines(details, tr=_identity, name=zh_member_name):
    """场景/样本/位置/共效/武器 这几行(不含说明)。"""
    members = details["members"]
    names = [name(member) for member in members]
    lines = [
        tr("Scene: {value}").format(value="/".join(tr(SCENE_TEXT[scene]) for scene in details["scenes"])),
        tr("Sample: {value}").format(value=" ".join(
            tr("C{chain}R{refine} {name}").format(
                chain=member["chain"],
                refine=member["refine"] if member["weapon"] == WEAPON_SIGNATURE else 0,
                name=names[index])
            for index, member in enumerate(members))),
    ]
    if details["any_slot"]:
        slots = tr("Any order")
    else:
        slots = " ".join(tr("Slot {slot} {name}").format(slot=index + 1, name=names[index])
                         for index in range(len(members)))
    lines.append(tr("Slots: {value}").format(value=slots))
    # 共效只列有要求的人, 三个都不要求写一句「不要求」
    needs = [tr("{name} {value}").format(name=names[index], value=member["er"])
             for index, member in enumerate(members) if member["er"] is not None]
    lines.append(tr("Energy Regen: {value}").format(value=" ".join(needs) if needs else tr("No requirement")))
    others = [(names[index], member) for index, member in enumerate(members) if member["weapon"] == WEAPON_OTHER]
    if others:
        lines.append(tr("Weapons: {value}").format(value=" / ".join(
            f"{who} {weapon_text(member, tr)}" for who, member in others)))
    return lines


def compose_description(details, tr=_identity, name=zh_member_name):
    """写进 description 的文字: 说明第一行 + 配置几行 + 说明其余部分。"""
    notes = _notes_lines(details)
    first = next((index for index, line in enumerate(notes) if line.strip()), 0)
    lines = [notes[first].strip()] + detail_lines(details, tr, name)
    rest = [line for line in notes[first + 1:]]
    while rest and not rest[0].strip():
        rest.pop(0)
    return "\n".join(lines + rest).strip()


def card_html(details, tr=_identity, name=zh_member_name, head_uri=None, muted="#8A8A94", notes_limit=None):
    """悬停提示、导入确认、导出预览共用的卡片(Qt 富文本)。head_uri(类名) -> 头像图片地址, 没有就不放图。
    notes_limit: 说明第一行以下最多显示几个字, 超出的用「…」截掉(自动打本的悬停用, 免得一大片); None 全显示。"""
    members = details["members"]
    esc = html.escape
    cells = []
    for index, member in enumerate(members):
        who = esc(name(member))
        slot = "" if details["any_slot"] else esc(tr("Slot {slot}").format(slot=index + 1)) + " "
        image = head_uri(member["char"]) if head_uri else None
        head = f"<img src='{esc(image)}' width='44' height='44'><br>" if image else ""
        stats = esc(tr("C{chain}").format(chain=member["chain"])) + " · " + esc(
            tr("ER {value}").format(value=er_text(member, tr)))
        cells.append(
            "<td align='center' style='padding:4px 10px;'>"
            f"{head}<b>{slot}{who}</b><br>"
            f"<span style='color:{muted};'>{stats}</span><br>"
            f"<span style='color:{muted};'>{esc(weapon_text(member, tr))}</span></td>")
    scenes = "/".join(tr(SCENE_TEXT[scene]) for scene in details["scenes"])
    rest = _notes_lines(details)
    first = next((index for index, line in enumerate(rest) if line.strip()), 0)
    rest = [line for line in rest[first + 1:]]
    while rest and not rest[0].strip():
        rest.pop(0)
    if rest and notes_limit:
        text = "\n".join(rest)
        if len(text) > notes_limit:
            rest = (text[:notes_limit].rstrip() + "…").split("\n")
    parts = [
        f"<p style='margin:0;'><b>{esc(summary_line(details))}</b></p>",
        f"<p style='margin:4px 0 0 0;color:{muted};'>{esc(tr('Scene: {value}').format(value=scenes))}"
        + (f" · {esc(tr('Any order'))}" if details["any_slot"] else "") + "</p>",
        f"<table cellspacing='0' style='margin-top:6px;'><tr>{''.join(cells)}</tr></table>",
    ]
    if rest:
        parts.append("<p style='margin:6px 0 0 0;'>" + "<br>".join(esc(line) for line in rest) + "</p>")
    return "<div>" + "".join(parts) + "</div>"


# ---------------- 旧说明 ----------------

# 「样本：61爱00琳11莫」「位置：一号位…」「共效：…」「场景/定位：【矩阵/深塔】」, 冒号可以没有或写成「为」
_LEGACY_LINE = re.compile(r"^\s*(样本|位置|共效|场景|定位)\s*(?:为|[:：])?\s*(.*)$")
_SCENE_WORDS = (
    (SCENE_MATRIX, ("矩阵", "矩陣")),
    (SCENE_TOWER, ("深塔",)),
    (SCENE_WASTES, ("海墟",)),
    (SCENE_FARM, ("4C", "4c", "速刷", "刷声骸")),
    (SCENE_GENERAL, ("通用", "全场景")),
)
_ER_RE = re.compile(r"([^\d\s，,。、/（()）:：]{1,6}?)\s*(\d{2,3})(?!\d)")
_PAREN_RE = re.compile(r"[（(]([^（()）]*)[）)]")
# 样本里一个人: 「61心」「21雷（带千古）」「60卜灵（1阶奇幻」(括号没关也认到行尾)
_SAMPLE_MEMBER_RE = re.compile(r"(?<!\d)(\d)(\d)?\s*([^\d\s，,。、/（()）]{1,6})\s*(?:[（(]([^（()）]*)(?:[）)]|$))?")
_MID_SAMPLE_RE = re.compile(r"样本\s*(?:为|[:：])?\s*(.*)$")
# 括号里这些话说的不是武器(声骸、套装、链数、共效、上不上场、参考值)
_NOT_WEAPON_WORDS = ("套", "声骸", "首位", "链", "最好", "上场", "模板", "共效", "类", "参考", "测试", "也可以")
_REFINE_IN_REMARK_RE = re.compile(r"精\s*(\d)|(\d)\s*阶")


def _weapon_from_remark(remark, refine_digit):
    """样本里人名后面括号写的武器(「带精5奇幻变奏」「千古」「血誓盟约」) -> (武器名, 精炼); 不像武器返回 None。

    精炼先看括号里的「精5 / 5阶」, 没写就用样本第二位数字(「21雷（带千古）」= 千古 1 精), 都没有是 None(要人补)。
    """
    text = str(remark or "").split("/")[0].strip()
    if not text:
        return None
    match = _REFINE_IN_REMARK_RE.search(text)
    refine = int(match.group(1) or match.group(2)) if match else None
    name = _REFINE_IN_REMARK_RE.sub("", text)
    for word in ("带", "武器", "仅供参考", "仅为参考"):
        name = name.replace(word, "")
    name = name.strip(" 　:：,，")
    if not name or len(name) > 12 or any(word in name for word in _NOT_WEAPON_WORDS) or re.search(r"\d", name):
        return None
    if refine is None and refine_digit:
        refine = refine_digit
    if refine is not None and not 1 <= refine <= MAX_REFINE:
        refine = None
    return name, refine


def legacy_scenes(text):
    found = [scene for scene, words in _SCENE_WORDS if any(word in text for word in words)]
    return [SCENE_GENERAL] if SCENE_GENERAL in found else found


_ANY_SLOT_WORDS = ("不限", "随意", "任意", "都可以", "无所谓")


def parse_legacy_description(description, team):
    """旧格式说明 -> 能认出来的部分(预填和批量补用, 不保证全):
    {"scenes", "members", "any_slot", "slot_known", "notes", "remarks", "slot_line"}。

    members 按认出来的号位排, 认不出号位时按 team 的顺序; 每人只放认出来的字段。
    remarks 是样本/共效行里括号里的话(「轻云套」「仅供参考」), 不往 details 里放, 交给人决定。
    """
    from src.endgame.axis_catalog import parse_positions
    from src.endgame.characters import match_member

    team = list(team)
    text = str(description or "").replace("\r\n", "\n").replace("\r", "\n")
    notes, scenes, remarks = [], [], []
    chains, refines, ers, weapons = {}, {}, {}, {}
    slot_line = ""
    sample_seen = False

    def read_sample(value):
        for chain, refine, token, remark in _SAMPLE_MEMBER_RE.findall(value):
            who = match_member(token, team)
            if not who or who in chains:
                if remark.strip():
                    remarks.append(remark.strip())
                continue
            chains[who] = int(chain)
            if refine:
                refines[who] = int(refine)
            weapon = _weapon_from_remark(remark, int(refine) if refine else None)
            if weapon:
                weapons[who] = weapon
            elif remark.strip():
                remarks.append(remark.strip())

    for line in text.split("\n"):
        match = _LEGACY_LINE.match(line)
        if not match:
            notes.append(line)
            continue
        key, value = match.group(1), match.group(2)
        if key != "样本":
            remarks.extend(part.strip() for part in _PAREN_RE.findall(value) if part.strip())
        if key in ("场景", "定位"):
            scenes = scenes or legacy_scenes(value)
        elif key == "位置":
            slot_line = value
        elif key == "样本":
            sample_seen = True
            read_sample(value)
        elif key == "共效":
            for token, number in _ER_RE.findall(_PAREN_RE.sub(" ", value)):
                who = match_member(token.strip(), team)
                if who and who not in ers:
                    ers[who] = int(number)
    if not sample_seen:
        # 「实机已跑通 样本为01清01达00莫（精5异响）…」写在一行中间的
        for line in notes:
            found = _MID_SAMPLE_RE.search(line)
            if found:
                read_sample(found.group(1))
                break
    order = list(parse_positions("位置：" + slot_line, team)) if slot_line else []
    if not slot_line:
        # 没有「位置：」行, 号位写在别处(「一号位绯雪 二号位釉瑚 三号位赤霞」)
        order = list(parse_positions(text, team))
        order = order if len(order) == 3 else []
    # 写了「位置：不限/随意」才算位置不限; 没写位置行的不知道, 号位交给人选(slot_known=False)
    any_slot = bool(slot_line) and any(word in slot_line for word in _ANY_SLOT_WORDS)
    slot_known = any_slot or len(order) == 3
    if len(order) != 3:
        order = order + [name for name in team if name not in order]
    members = []
    for name in order:
        member = {"char": name}
        if name in chains and 0 <= chains[name] <= MAX_CHAIN:
            member["chain"] = chains[name]
        refine = refines.get(name)
        if name in weapons:
            member["weapon"], member["weapon_name"] = WEAPON_OTHER, weapons[name][0]
            member["refine"] = weapons[name][1]
        elif refine == 0:
            # 「00琳」第二位 0 = 没专武, 用的什么武器说明里没写
            member["weapon"] = WEAPON_ANY
        elif refine is not None and has_signature(name) and 1 <= refine <= MAX_REFINE:
            member["weapon"], member["refine"] = WEAPON_SIGNATURE, refine
        if name in ers:
            member["er"] = ers[name]
        if name == ROVER:
            form = _legacy_rover_form(text) or guess_rover_form(team)
            if form:
                member["form"] = form
        members.append(member)
    while notes and not notes[-1].strip():
        notes.pop()
    remarks = list(dict.fromkeys(remarks))
    if remarks:
        # 括号里的备注(套装、声骸、参考值)结构里放不下, 留在说明末尾, 不丢
        notes.append("备注：" + "；".join(remarks))
    return {
        "scenes": scenes,
        "members": members,
        "any_slot": any_slot,
        "slot_known": slot_known,
        "notes": "\n".join(notes).strip(),
        "remarks": remarks,
        "slot_line": slot_line,
    }


def _legacy_rover_form(text):
    found = [(text.find(word), form) for form, short in ROVER_FORM_SHORT.items()
             for word in (f"{short}主", f"{short}漂") if word in text]
    return min(found)[1] if found else None


# ---------------- 导出时记住上次填的 ----------------

def _drafts_path():
    from ok.util.config import Config
    return Path(Config.config_folder) / EXPORT_DRAFTS_FILE


def load_export_drafts(path=None):
    path = Path(path) if path else _drafts_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        logger.warning(f"team export drafts unreadable: {path} {e}")
        return {}
    return payload if isinstance(payload, dict) else {}


def save_export_draft(team_key, values, path=None):
    """导出成功后记下这次填的(作者全局记一份, 其余按队伍记), 下次导出同一队时预填。"""
    path = Path(path) if path else _drafts_path()
    drafts = load_export_drafts(path)
    teams = drafts.get("teams") if isinstance(drafts.get("teams"), dict) else {}
    teams[team_key] = {
        "name": values.get("name", ""),
        "version": values.get("version", ""),
        DETAILS_KEY: values.get(DETAILS_KEY),
    }
    drafts["teams"] = teams
    if values.get("author"):
        drafts["author"] = values["author"]
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return path


def bump_version(version):
    """1.2.3 -> 1.2.4; 认不出就原样返回。"""
    match = re.fullmatch(r"(\d+(?:\.\d+)*?)\.(\d+)", str(version or "").strip())
    if not match:
        return str(version or "").strip()
    return f"{match.group(1)}.{int(match.group(2)) + 1}"
