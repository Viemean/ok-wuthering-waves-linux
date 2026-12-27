"""队伍工坊: 从 GitHub 仓库读索引、下载队伍 zip。只联网和解析, 不碰界面, 后台线程和打本任务都能直接用。

工坊就是 WORKSHOP_REPO 这个仓库: codes/ 放队伍 zip, teams.json 是仓库里的 Actions 生成的索引。
原来写在「角色代码」页(src/gui/CharacterCodeTab.py)里, 自动打本也要用, 挪到这里; 那边按原名字导入。
"""
import json
import re
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request

from ok import Logger
from src.char.CustomCharLoader import get_english_char_name, inspect_team_archive, normalize_team
from src.net_ssl import open_url

WORKSHOP_REPO = "Viemean/ok-ww-char-code"
WORKSHOP_BRANCH = "main"
# 同一份仓库内容的几个入口, 按顺序试。第一个是 GitHub 自己的, 内容最新(几分钟内), 国内常连不上;
# 后面的 jsDelivr 是尽力而为的备用: 国内能连, 但分支内容最长缓存 12 小时, 它自己回源失败时也会报 404/503。
WORKSHOP_BASE_URLS = (
    f"https://raw.githubusercontent.com/{WORKSHOP_REPO}/{WORKSHOP_BRANCH}/",
    f"https://cdn.jsdelivr.net/gh/{WORKSHOP_REPO}@{WORKSHOP_BRANCH}/",
    f"https://fastly.jsdelivr.net/gh/{WORKSHOP_REPO}@{WORKSHOP_BRANCH}/",
)
WORKSHOP_TIMEOUT = 8
WORKSHOP_USER_AGENT = "ok-ww"
logger = Logger.get_logger(__name__)


def _tr(message):
    """界面语言的译文(ok 的翻译表里有这几句报错); 程序没起来(单测)时原样返回。"""
    from ok import og
    if og.app:
        translated = og.app.tr(message)
        if translated:
            return translated
    return message


def workshop_team_slug(team):
    names = sorted((
        re.sub(r"[^A-Za-z0-9-]+", "_", get_english_char_name(name)).strip("_")
        for name in normalize_team(team)
    ), key=str.casefold)
    return "_".join(names)


def fetch_workshop_file(path, max_bytes):
    """从工坊仓库取一个文件(path 相对仓库根), 几个入口挨个试; 仓库里没有这个文件返回 None。"""
    last_error = None
    quoted = quote(path, safe="/_-.")
    for index, base in enumerate(WORKSHOP_BASE_URLS):
        url = base + quoted
        logger.info(f"char code workshop request: {url}")
        try:
            with open_url(Request(url, headers={"User-Agent": WORKSHOP_USER_AGENT}),
                          timeout=WORKSHOP_TIMEOUT) as response:
                content = response.read(max_bytes + 1)
        except HTTPError as error:
            # 只有 GitHub 自己说 404 才算仓库里没这个文件; 备用入口的 404 多半是它回源失败
            if error.code == 404 and index == 0:
                return None
            logger.warning(f"char code workshop {base} failed: {error}")
            last_error = error
            continue
        except OSError as error:
            # 连不上、超时、证书问题: 换下一个入口
            logger.warning(f"char code workshop {base} failed: {error}")
            last_error = error
            continue
        if len(content) > max_bytes:
            raise ValueError(_tr("Workshop response is too large."))
        return content
    raise ValueError(f"工坊连不上({last_error})。GitHub 和 jsDelivr 都试过了, 检查网络或开代理后再试。")


def parse_workshop_index(payload):
    """teams.json 的内容 -> 一条条代码(每条带上 team / members), 新的在前。"""
    if not isinstance(payload, dict) or not isinstance(payload.get("teams"), list):
        raise ValueError(_tr("Workshop response is invalid."))
    all_codes = []
    for team_entry in payload["teams"]:
        if not isinstance(team_entry, dict):
            continue
        team_str = team_entry.get("team", "")
        members = team_entry.get("members", [])
        codes = team_entry.get("codes", [])
        for code in codes:
            if not isinstance(code, dict):
                continue
            item = dict(code)
            if "team" not in item or not item["team"]:
                item["team"] = team_str
            if "members" not in item or not item["members"]:
                item["members"] = members
            all_codes.append(item)

    return sorted(all_codes, key=lambda code: int(code.get("timestamp") or 0), reverse=True)


def fetch_all_workshop_teams():
    content = fetch_workshop_file("teams.json", 5_000_000)
    if content is None:
        return []
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(_tr("Workshop returned invalid JSON.")) from error
    return parse_workshop_index(payload)


def fetch_workshop_codes(team):
    expected_members = sorted((get_english_char_name(name) for name in normalize_team(team)), key=str.casefold)
    content = fetch_workshop_file(f"teams/{workshop_team_slug(team)}.json", 2_000_000)
    if content is None:
        return []
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(_tr("Workshop returned invalid JSON.")) from error
    if not isinstance(payload, dict) or not isinstance(payload.get("codes"), list):
        raise ValueError(_tr("Workshop response is invalid."))
    members = payload.get("members")
    if members is not None and sorted(members, key=str.casefold) != expected_members:
        raise ValueError(_tr("Workshop returned a different team."))
    codes = [code for code in payload["codes"] if isinstance(code, dict)]
    return sorted(codes, key=lambda code: int(code.get("timestamp") or 0), reverse=True)


def workshop_code_members(code):
    """工坊索引里一条代码的队伍成员(英文显示名, 小写排序), 用来和本地队伍对上号。"""
    members = code.get("members")
    if not isinstance(members, list) or not members:
        members = str(code.get("team") or "").split(",")
    return sorted(str(member).strip().casefold() for member in members if str(member).strip())


def team_workshop_members(team):
    return sorted(get_english_char_name(name).casefold() for name in normalize_team(team))


def download_workshop_archive(code):
    """下载索引里一条代码的 zip 并拆开校验, 返回 inspect_team_archive 的结果。只做联网和解析, 可以放后台线程。

    只认索引里的文件名, 一律从工坊仓库的 codes/ 下载; 索引里写的下载地址不用,
    这样索引是旧的、或者是从别的仓库抄来的, 也不会被带去别的站点下载。"""
    filename = Path(str(code.get("filename") or "")).name
    if not filename.lower().endswith(".zip"):
        raise ValueError(_tr("Workshop download URL is invalid."))
    content = fetch_workshop_file(f"codes/{filename}", 20_000_000)
    if content is None:
        raise ValueError(f"工坊里找不到 {filename}, 可能刚被删掉或改名, 关掉工坊重新打开再试。")
    with tempfile.TemporaryDirectory() as temp_dir:
        archive_path = Path(temp_dir) / filename
        archive_path.write_bytes(content)
        return inspect_team_archive(archive_path)
