import os
import sys
from pathlib import Path
from typing import IO, Optional, NamedTuple
from dataclasses import dataclass

import pydantic
from pydantic_core import ErrorDetails
from pydantic import BaseModel, Field
import json, types

"""
定义ds_chat_parser的不同类型的定义
"""

#文件内容校验类
class DsSearchResultsDict(BaseModel):
    url: Optional[str] = None
    title: Optional[str] = None
class DsFileInfoDict(BaseModel):
    file_id: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
class DsFragmentDict(BaseModel):
    type: str
    content: Optional[str] = None
    files: Optional[list[DsFileInfoDict]] = None
    results: Optional[list[DsSearchResultsDict]] = None
class DsMessageDict(BaseModel):
    model: str
    inserted_at: str
    fragments: list[DsFragmentDict]
class DsNodeDict(BaseModel):
    id: str
    parent: str | None
    children: list[str]
    message: DsMessageDict | None
class DsSessionDict(BaseModel):
    id: str
    title: str
    inserted_at: str
    updated_at: str
    mapping: dict[str, DsNodeDict]

#异常类
class ValidationFailedError(Exception):
    def __init__(self, message: str, errors: Optional[list[ErrorDetails]] = None) -> None:
        super().__init__(message)
        self.errors = errors
class FromDataError(Exception):
    def __init__(self, message):
        self.message = message

#定义解析数据类
@dataclass
class Fragment:
    type: str
    content: str | None = None
    files: list[DsFileInfoDict] | None = None
    results: list[DsSearchResultsDict] | None = None
    #以下为v3各类型片段的附加字段
    queries: list[str] | None = None
    url: str | None = None
    title: str | None = None
    snippet: str | None = None
    site_name: str | None = None
    published_at: str | None = None
    pattern: str | None = None
    style: str | None = None
    elapsed_secs: float | None = None

    @classmethod
    def from_json(cls, data):
        """两种版本的片段数据都能解析，对不上的键一律留空"""
        type_ = data.type
        content = getattr(data, "content", None)
        files = getattr(data, "files", None)
        results = getattr(data, "results", None)
        elapsed_secs = getattr(data, "elapsed_secs", None)
        if type_ in ("REQUEST", "RESPONSE", "THINK") and not content is None:
            return cls(type=type_, content=content, elapsed_secs=elapsed_secs)
        elif type_ == "FILE" and not files is None:
            return cls(type=type_, files=list(files))
        elif type_ in ("TOOL_SEARCH", "SEARCH", "TOOL_IMAGE_SEARCH", "READ_LINK") and not results is None:
            return cls(type=type_, results=list(results),
                       queries=getattr(data, "queries", None))
        elif type_ == "TOOL_OPEN":
            return cls(type=type_, url=getattr(data, "url", None), title=getattr(data, "title", None),
                       snippet=getattr(data, "snippet", None), site_name=getattr(data, "site_name", None),
                       published_at=getattr(data, "published_at", None))
        elif type_ == "CONTENT_RISK":
            return cls(type=type_, content=content, style=getattr(data, "style", None))
        elif type_ == "TOOL_FIND":
            return cls(type=type_, pattern=getattr(data, "pattern", None))
        else:
            return cls(type=type_)
@dataclass
class Message:
    node_id: str | int
    model: str | None
    time_stamp: str
    speaker: str
    fragments: list[Fragment]
    status: str | None = None  #v3才有，用于判断消息是否完整

    @classmethod
    def from_node(cls, node_data: DsNodeDict):
        node_id_ = node_data.id
        if node_data.message is None:
            raise FromDataError("Cannot get 'message' data")
        model_ = node_data.message.model
        time_stamp_ = node_data.message.inserted_at
        fragments_ = [Fragment.from_json(f) for f in node_data.message.fragments]
        speaker_ = "User" if any(f.type in ('REQUEST', 'FILE') for f in fragments_) else "AI"
        return cls(
            node_id=node_id_,
            model = model_,
            time_stamp = time_stamp_,
            speaker = speaker_,
            fragments = fragments_
        )

    @classmethod
    def from_message(cls, message_data):
        """v3的会话文件里没有节点树，发言人由 role 直接给出，也没有 model"""
        fragments_ = [Fragment.from_json(f) for f in message_data.fragments]
        speaker_ = "User" if message_data.role == "USER" else "AI"
        return cls(
            node_id=message_data.id,
            model = None,
            time_stamp = message_data.inserted_at,
            speaker = speaker_,
            fragments = fragments_,
            status = message_data.status
        )

#文件格式预检查方法
class PreCheck:
    @staticmethod
    def file_check(file: IO) -> list[dict]:
        """进行文件检查，返回已解析的数据"""
        if not file.name.endswith('.json'):
            raise ValidationFailedError("文件校验失败: The file extension is not .json.")

        head = file.read(1)
        if isinstance(head, bytes):
            head = head.decode('utf-8', errors='ignore')
        if head != '[':
            raise ValidationFailedError("文件校验失败: This file should be an array.")

        file.seek(0)
        try:
            file_content: list[dict] = json.load(file)
        except json.decoder.JSONDecodeError:
            raise ValidationFailedError("文件校验失败: The file cannot be parsed as JSON.")

        if not (isinstance(file_content, list) and len(file_content) > 0 and
                all(isinstance(item, dict) for item in file_content)):
            raise ValidationFailedError("文件校验失败: This file should be an array composed of objects.")

        return file_content

    @staticmethod
    def object_check(file: IO) -> dict:
        """对顶层为 {...} 的json文件进行检查，返回已解析的数据"""
        if not file.name.endswith('.json'):
            raise ValidationFailedError("文件校验失败: The file extension is not .json.")
        file.seek(0)
        try:
            file_content: dict = json.load(file)
        except json.decoder.JSONDecodeError:
            raise ValidationFailedError("文件校验失败: The file cannot be parsed as JSON.")

        if not (isinstance(file_content, dict) and len(file_content) > 0):
            raise ValidationFailedError("文件校验失败: This file should be an object.")

        return file_content

    @staticmethod
    def session_check(data: dict) -> DsSessionDict:
        try:
            validated = DsSessionDict(**data)
        except pydantic.ValidationError as e:
            raise ValidationFailedError("会话校验失败", e.errors())
        return validated

    @staticmethod
    def session_check_v3(data: dict):
        """校验v3的单份会话文件，v3的类型在 ds_types_v3.py 里，这里按需导入避免循环"""
        from .ds_types_v3 import DsSessionDictV3
        try:
            validated = DsSessionDictV3(**data)
        except pydantic.ValidationError as e:
            raise ValidationFailedError("会话校验失败", e.errors())
        return validated

    @staticmethod
    def session_index_check(data: dict):
        """校验 chat_session_index.json 中的单个会话条目"""
        from .ds_types_v3 import DsSessionIndexDictV3
        try:
            validated = DsSessionIndexDictV3(**data)
        except pydantic.ValidationError as e:
            raise ValidationFailedError("会话索引校验失败", e.errors())
        return validated

#配置项的数据字典格式
class SpeakersName(NamedTuple):
    """存储发言人代称的元组格式"""
    User: str
    AI: str
@dataclass
class ConfigDisplayItems:
    """存储配置的消息显示项的容器格式"""
    is_AI_search: bool
    is_AI_think: bool
    is_User_file: bool
    is_msg_time: bool
    #v3新增的显示项
    is_AI_open: bool = True
    is_AI_image_search: bool = True
    is_AI_risk: bool = True
    is_AI_find: bool = True
    #v3独有的消息筛选项，old版不生效
    is_filter_incomplete: bool = False  #过滤被中断的不完整消息
    is_show_editedMsg: bool = False  #包含同一节点的多条修改记录
    is_exp_AIMsg: bool = True  #导出AI消息
    is_exp_UserMsg: bool = True  #导出用户消息
@dataclass
class ExportConfig:
    file_suffix: str
    exp_path: str
    file_name: str
    merge_sessions: bool
    agree_replace_file: bool
    sessions: list[dict]  #所选会话的原始数据，导出时再读取校验
    display_items: ConfigDisplayItems
    speaker_name: SpeakersName  #键User为用户代称，键AI为AI代称
    indent_text: str
#打包信号的容器
class Signals:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)
