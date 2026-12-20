import os
import sys
from pathlib import Path
from typing import IO, Optional, NamedTuple, Iterator
from dataclasses import dataclass

import pydantic
from pydantic_core import ErrorDetails
from pydantic import BaseModel, Field
import json, types

from .ds_types import DsSearchResultsDict, ValidationFailedError, PreCheck

"""
定义ds_chat_parser的不同类型定义，校验并解析v3版本文件
"""

#region 新版(v3)的类型定义
class DsFileInfoDictV3(BaseModel):
    """v3的FILE片段条目，id对应旧版的file_id"""
    file_id: Optional[str] = Field(default=None, alias="id")
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    token_usage: Optional[int] = None
    inserted_at: Optional[str] = None
    export_path: Optional[str] = None
    is_image: Optional[bool] = None
    width: Optional[int] = None
    height: Optional[int] = None
class DsFragmentDictV3(BaseModel):
    """v3的消息片段"""
    type: str
    content: Optional[str] = None
    files: Optional[list[DsFileInfoDictV3]] = None
    results: Optional[list[DsSearchResultsDict]] = None
    queries: Optional[list[str]] = None
    status: Optional[str] = None
    stage_id: Optional[int] = None
    elapsed_secs: Optional[float] = None
    #以下为各类型片段各自的字段
    url: Optional[str] = None
    title: Optional[str] = None
    snippet: Optional[str] = None
    site_name: Optional[str] = None
    published_at: Optional[str] = None
    pattern: Optional[str] = None
    style: Optional[str] = None
class DsMessageDictV3(BaseModel):
    """v3的消息，没有节点树，靠 id 与 parent_id 表示层级"""
    id: int
    parent_id: Optional[int] = None
    role: str
    status: str
    inserted_at: str
    fragments: list[DsFragmentDictV3]
class DsSessionIndexDictV3(BaseModel):
    """chat_session_index.json 中的会话条目"""
    id: str
    title: Optional[str] = None
    pinned: bool = False
    message_count: int = 0
    inserted_at: Optional[str] = None
    updated_at: Optional[str] = None
class DsSessionDictV3(BaseModel):
    """v3的单份会话文件 chat_sessions/<id>.json"""
    id: str
    title: str
    pinned: bool = False
    current_message_id: Optional[int] = None
    inserted_at: str
    updated_at: str
    messages: list[DsMessageDictV3]

    @classmethod
    def from_data(cls, data: dict) -> "DsSessionDictV3":
        """校验并返回会话，校验失败抛 ValidationFailedError"""
        return PreCheck.session_check_v3(data)

    @classmethod
    def parse_index(cls, data: dict) -> DsSessionIndexDictV3:
        """校验并返回会话索引条目，校验失败抛 ValidationFailedError"""
        return PreCheck.session_index_check(data)

    def iter_messages(self, signals) -> Iterator:
        """按数组顺序遍历会话的消息"""
        from .ds_types import Message
        for message in self.messages:
            if signals.stop:
                return
            yield Message.from_message(message)
#endregion
