import json, sys, zipfile
from typing import Any, Union
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from dataclasses import dataclass
from pydantic import BaseModel

from ds_type_defs import *
from .exporters import Formatter
from . import ds_reader

#JSON解析线程
class JsonParser(QThread):
    #共有信号
    error = Signal(str, str)
    progress = Signal(int, int)  #当前索引，总数
    tips = Signal(str, str)
    #解析信号
    s_info = Signal(str, dict)
    finished = Signal()
    #导出信号
    exp_finished = Signal()

    TYPE_NAME: dict = {"FILE":"文件", "THINK":"思考", "TOOL_SEARCH":"搜索资料", "SEARCH":"搜索资料" }

    def __init__(self, method, par: dict[str, Any]) -> None:
        super().__init__()
        self.par: dict = par
        self.method: str = method
        self.stop: bool = False


    def stop_thread(self) -> None:
        self.stop = True

    def run(self) -> None:
        """任务分发"""
        zf = self.load_session()
        if zf is None:
            return
        zip_version: str = self.par.get('zip_version')
        with zf:
            if self.method == 'ls':
                if zip_version == "v3":
                    self.list_session_v3(zf)
                else:
                    self.list_session(zf)
            elif self.method == 'exp':
                sessions: list[dict] | None = self.par.get('sessions')
                config: ExportConfig | None = self.par.get('config')
                # self.error.emit("测试中", "导出函数已停用")
                if sessions is not None and config is not None:
                    self.export(sessions, config, zf)

    def load_session(self) -> zipfile.ZipFile | None:
        """解包压缩包，返回打开的 ZipFile 对象（调用方负责 close），失败返回 None"""
        path = self.par['file_list'][0]
        if not zipfile.is_zipfile(path):
            self.error.emit("文件错误", f"{path} 不是有效的压缩包")
            return None
        return zipfile.ZipFile(path)

    #region list_session方法
    def list_session_v3(self, zf: zipfile.ZipFile) -> None:
        """读取压缩包内的 chat_session_index.json 并列出所有会话"""
        try:
            data, skipped = ds_reader.read_index_v3(zf)
        except ValidationFailedError as e:
            self.error.emit("文件错误", str(e))
            return
        if skipped:
            self.tips.emit("部分会话已跳过", f"有 {skipped} 个会话索引条目校验失败，已跳过")
        session_len = len(data)
        progress = 0
        for session in data:
            if self.stop:
                self.error.emit("中断任务", "已取消解析")
                return
            progress += 1
            self.s_info.emit(f'{session.title or "无标题"}', session.model_dump())
            self.progress.emit(progress, session_len)
        self.finished.emit()

    def list_session(self, zf: zipfile.ZipFile) -> None:
        """旧版本文件的解析操作
        读取压缩包内的 conversations.json 并列出所有会话"""
        try:
            data = ds_reader.read_sessions_old(zf)
        except ValidationFailedError as e:
            self.error.emit("文件错误", str(e))
            return
        session_len = len(data)
        progress = 0
        for session in data:
            if self.stop:
                self.error.emit("中断任务", "已取消解析")
                return
            progress += 1
            self.s_info.emit(f'{session.title}', session.model_dump())
            self.progress.emit(progress, session_len)
        self.finished.emit()
    #endregion ls

    def export(self, sessions: list[dict], config: ExportConfig, zf: zipfile.ZipFile) -> None:
        """-----检查导出格式，分发任务-----"""
        signals:Signals = Signals(error= self.error,
                                  stop= self.stop,
                                  progess= self.progress,
                                  tips= self.tips,
                                  exp_finished= self.exp_finished)  #打包所需信号
        zip_version: str | None = self.par.get('zip_version')  #导出用的版本来自本次传参
        #版本必须带着走，否则无法确定用哪套校验
        if zip_version is None:
            self.error.emit("导出失败", "未知文件版本，请先解析一次会话列表")
            self.exp_finished.emit()
            return
        #v3的会话列表里只有索引条目，导出前要按会话id回压缩包读取会话内容
        if zip_version == "v3":
            raw_sessions: list[dict] = []
            for index in sessions:
                try:
                    session = ds_reader.read_session_v3(zf, index["id"])
                except ValidationFailedError as e:
                    self.tips.emit("文件格式错误", f"会话 {index.get('title') or '未知'} 无效，已跳过: {e}")
                    continue
                raw_sessions.append(session.model_dump())
            sessions = raw_sessions
            if not sessions:
                self.error.emit("导出失败", "所选会话全部无效，已中止导出")
                self.exp_finished.emit()
                return
        #检查后缀以执行不同的导出
        match config.file_suffix:
            case "txt":
                Formatter.export_txt(sessions, config, signals, zip_version)
            case _:  #临时占位
                Formatter.export_txt(sessions, config, signals, zip_version)
            # case "json":
            #     Formatter.export_json(sessions, config, signals)
            # case "md":
            #     Formatter.export_md(sessions, config, signals)
