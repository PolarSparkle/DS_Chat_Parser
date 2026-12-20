import json, sys, zipfile
from typing import Any, IO
from collections.abc import Iterator
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from ds_type_defs import *
from ds_type_defs.ds_types_v3 import DsSessionDictV3, DsSessionIndexDictV3

"""
压缩包内文件的读取
只负责从压缩包里取出数据，校验交给各自的类型去做
"""

CONVERSATION_NAME: str = "conversations.json"           #旧版整份会话文件
SESSION_INDEX_NAME_V3: str = "chat_session_index.json"  #v3会话索引


def find_member(zf: zipfile.ZipFile, name: str) -> str | None:
    """在压缩包内按文件名查找成员，有多份时取层级最浅的"""
    members = [n for n in zf.namelist() if n.rsplit('/', 1)[-1] == name]
    if not members:
        return None
    return min(members, key=lambda n: n.count('/'))


def read_json_member(zf: zipfile.ZipFile, name: str) -> Any:
    """读取压缩包内指定名字的json（顶层为数组），找不到或格式不对时抛 ValidationFailedError"""
    member = find_member(zf, name)
    if member is None:
        raise ValidationFailedError(f"压缩包内未找到 {name}")
    with zf.open(member) as f:
        return PreCheck.file_check(f)


def read_json_object(zf: zipfile.ZipFile, name: str) -> dict:
    """读取压缩包内指定名字的json（顶层为对象），找不到或格式不对时抛 ValidationFailedError"""
    member = find_member(zf, name)
    if member is None:
        raise ValidationFailedError(f"压缩包内未找到 {name}")
    with zf.open(member) as f:
        return PreCheck.object_check(f)


#region 两版各自的读取入口
def read_index_v3(zf: zipfile.ZipFile) -> tuple[list[DsSessionIndexDictV3], int]:
    """读取v3的会话索引并逐条校验，校验不过的条目跳过，不拖累整份索引
    返回 (可用会话列表, 被跳过的条目数)"""
    data = read_json_member(zf, SESSION_INDEX_NAME_V3)
    sessions: list[DsSessionIndexDictV3] = []
    skipped = 0
    for raw in data:
        try:
            sessions.append(DsSessionDictV3.parse_index(raw))
        except ValidationFailedError:
            skipped += 1
    if not sessions:
        raise ValidationFailedError("会话索引校验失败: 没有任何可用的会话条目")
    return sessions, skipped


def read_sessions_old(zf: zipfile.ZipFile) -> list[DsSessionDict]:
    """读取旧版的 conversations.json 并逐个会话校验"""
    data = read_json_member(zf, CONVERSATION_NAME)
    return [PreCheck.session_check(raw) for raw in data]


def read_session_v3(zf: zipfile.ZipFile, session_id: str) -> DsSessionDictV3:
    """按会话id读取v3压缩包内的 chat_sessions/<id>.json"""
    data = read_json_object(zf, f"{session_id}.json")
    return DsSessionDictV3.from_data(data)
#endregion
