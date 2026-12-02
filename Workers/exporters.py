import sys, shutil, re
from datetime import datetime as dtime
from pathlib import Path
from collections.abc import Iterator
from typing import IO, Optional, Union, TYPE_CHECKING

from PySide6.QtCore import Signal

sys.path.append(str(Path(__file__).parent.parent))
from ds_type_defs import *

class ExpKit:
    @staticmethod
    def handle_indent(indent_text: str) -> str:
        """把词义转换为缩进符"""
        match indent_text:
            case "无缩进":
                return ""
            case "双空格":
                return "  "
            case "加号":
                return "+ "
            case "减号":
                return "- "
            case _:
                return "  "
    @staticmethod
    def handle_filename(name: str|tuple[str]) -> str:
        """处理文件名"""
        match name:
            case str():
                file_name = name
            case ("按导出时间", ) | ():
                file_name = f"DsSessions_{dtime.now().strftime("%Y%m%d_%H%M%S")}"
            case _:
                file_name = str(name[0])
        file_name = f"{file_name}"
        return file_name

    @staticmethod
    def precheck(raw_sessions: list[dict], zip_version: str, signals: Signals) -> Iterator:
        """执行预检查， 并返回一个迭代器"""
        if zip_version == "v3":
            for raw_session in raw_sessions:
                try:
                    yield DsSessionDictV3.from_data(raw_session)
                except ValidationFailedError as e:
                    signals.tips.emit("文件格式错误", f"会话 {raw_session.get('title') or '未知'} 无效，已跳过: {e}")
                    continue
            return

        invalid_session = 0
        for raw_session in raw_sessions:
            try:
                session = PreCheck.session_check(raw_session)
            except ValidationFailedError:
                invalid_session += 1
                continue
            yield session
        if invalid_session > 0:
            signals.tips.emit("文件格式错误", f"所选的会话中包含{invalid_session}个无效的会话，导出时已跳过")
        return
    @staticmethod
    def parse_messages(session, zip_version: str, signals: Signals) -> Iterator[Message]:
        """包含所有可解析节点的迭代器"""
        if zip_version == "v3":
            yield from session.iter_messages(signals)
            return

        mapping = session.mapping
        node_ids = sorted(int(k) for k in mapping.keys() if k.isdigit())
        for node_id in node_ids:
            if signals.stop:
                return
            message = mapping.get(str(node_id))
            if not message:
                continue
            try:
                msg = Message.from_node(node_data=message)
            except FromDataError:
                continue
            yield msg


# noinspection PyShadowingNames
class Formatter:
    @staticmethod
    def export_txt(sessions: list[dict] , config: ExportConfig, signals: tuple[Signal], zip_version: str) -> None:
        indent_text: str = ExpKit.handle_indent(config.indent_text)
        indent_level: int = 0
        def indent() -> str:
            """直接返回当前的缩进层级，省去每次运算"""
            return str(indent_text * indent_level)

        def export_session_old(f: IO, session) -> None:
            """解析并导出旧版的单个会话"""
            nonlocal indent_level
            def speaker(node: Message) -> str:
                """直接返回说话者代称"""
                if node.speaker == "User":
                    return config.speaker_name.User
                elif node.speaker == "AI":
                    return config.speaker_name.AI
                else:
                    return f"未知发言人[{node.speaker}]"
            nodes = ExpKit.parse_messages(session, zip_version, signals)
            for idx , node in enumerate(nodes):
                signals.progess.emit(idx, len(session.mapping))
                #按发言人筛选
                if node.speaker == "User" and not config.display_items.is_exp_UserMsg:
                    continue
                if node.speaker == "AI" and not config.display_items.is_exp_AIMsg:
                    continue
                if config.display_items.is_msg_time:  #显示消息的时间戳
                    f.write(f"{indent()}{node.time_stamp}\n")
                f.write(f"{indent()}{speaker(node)}: \n")
                indent_level += 1
                for fragment in node.fragments:  #消息片段
                    if signals.stop:
                        signals.error.emit("中止导出", "已中止导出")
                        return
                    match fragment.type:
                        case "THINK":  #AI的思考内容
                            if not config.display_items.is_AI_think:
                                continue
                            f.write(f"{indent()}思考中: \n")
                            indent_level += 1
                            f.write(f"{indent()}<think>\n{indent()}{fragment.content}\n{indent()}</think>\n\n")
                            indent_level -= 1

                        case "FILE":  #用户引用的文件信息
                            if not config.display_items.is_User_file:
                                continue
                            f.write(f"{indent()}文件: [\n")
                            indent_level += 1
                            for file_info in fragment.files:
                                file_id = file_info.file_id or "未知"
                                file_name = file_info.file_name or "未知"
                                file_size = file_info.file_size or "未知"

                                f.write(f"{indent()}文件id: {file_id} | 文件名: {file_name} | 文件大小: {file_size}\n")
                            indent_level -= 1
                            f.write(f"{indent()}]\n\n")


                        case "REQUEST" | "RESPONSE":  #用户/AI的普通消息
                            f.write(f"{indent()}{fragment.content}\n")

                        case "TOOL_SEARCH" | "SEARCH":  #AI搜索资料
                            if not config.display_items.is_AI_search:
                                continue
                            f.write(f"{indent()}搜索资料: \n")
                            indent_level += 1
                            for found_info in fragment.results:
                                if found_info.url is not None and found_info.title is not None:
                                    f.write(f"{indent()}{found_info.title}: {found_info.url}\n")
                            indent_level -= 1

                        case _:  #未识别的片段类型
                            f.write(f"{indent()}[未识别的片段: {fragment.type}]\n")
                indent_level -= 1
                f.write(f"\n")

        def export_session_v3(f: IO, session) -> None:
            """解析并导出v3的单个会话，用新版自己的字段"""
            nonlocal indent_level
            def speaker(raw_message) -> str:
                """v3直接给出 role，不需要靠片段推断"""
                return config.speaker_name.User if raw_message["role"] == "USER" else config.speaker_name.AI

            def quoted(text: str) -> str:
                """长文本缩进后逐行写出，避免多行内容顶到左边"""
                return "\n".join(f"{indent()}{line}" for line in str(text).splitlines())

            #v3的消息是平铺数组，靠 parent_id 串成树；同一父节点下可能挂多条回答，故需回溯主干
            messages = session["messages"]
            by_id: dict = {raw_message["id"]: raw_message for raw_message in messages}
            children_count: dict = {}  #每个消息下挂几条回答
            for raw_message in messages:
                parent = raw_message.get("parent_id")
                if parent is not None:
                    children_count[parent] = children_count.get(parent, 0) + 1
            #顺着 current_message_id 往上回溯，得到当前保留的那条链
            trunk_ids: set = set()
            cursor = session.get("current_message_id")
            while cursor is not None and cursor in by_id and cursor not in trunk_ids:
                trunk_ids.add(cursor)
                cursor = by_id[cursor].get("parent_id")

            if config.display_items.is_show_editedMsg:  #勾选时按原数组顺序全导，并把同父的多条回答编号
                ordered = messages
            else:  #只导主干上的消息，保持对话顺序
                ordered = [raw_message for raw_message in messages if raw_message["id"] in trunk_ids]

            for idx, raw_message in enumerate(ordered):
                if signals.stop:
                    signals.error.emit("中止导出", "已中止导出")
                    return
                signals.progess.emit(idx, len(ordered))
                #按发言人筛选
                is_user = raw_message["role"] == "USER"
                if is_user and not config.display_items.is_exp_UserMsg:
                    continue
                if not is_user and not config.display_items.is_exp_AIMsg:
                    continue
                #过滤被中断的不完整消息
                if config.display_items.is_filter_incomplete and raw_message.get("status") == "INCOMPLETE":
                    continue
                if config.display_items.is_msg_time:  #显示消息的时间戳
                    f.write(f"{indent()}{raw_message['inserted_at']}\n")
                f.write(f"{indent()}{speaker(raw_message)}: \n")
                if config.display_items.is_show_editedMsg:
                    siblings_ = children_count.get(raw_message.get("parent_id"), 0)
                    if siblings_ > 1:
                        pos_ = sorted(
                            raw_message_b["id"] for raw_message_b in messages
                            if raw_message_b.get("parent_id") == raw_message.get("parent_id")
                        )
                        rank_ = pos_.index(raw_message["id"]) + 1
                        f.write(f"{indent()}(修改消息 <{rank_}/{siblings_}>)\n")
                indent_level += 1
                for fragment in raw_message["fragments"]:  #消息片段
                    match fragment["type"]:
                        case "THINK":  #AI的思考内容
                            if not config.display_items.is_AI_think:
                                continue
                            f.write(f"{indent()}思考中: \n")
                            indent_level += 1
                            f.write(f"{indent()}<think>\n{quoted(fragment.get('content') or '')}\n{indent()}</think>\n")
                            f.write(f"\n")
                            indent_level -= 1

                        case "FILE":  #用户引用的文件，v3带导出路径和图片尺寸
                            if not config.display_items.is_User_file:
                                continue
                            f.write(f"{indent()}文件: [\n")
                            indent_level += 1
                            for file_info in fragment.get("files") or []:
                                line = f"文件名: {file_info.get('file_name') or '未知'}"
                                if file_info.get("file_size") is not None:
                                    line += f" | 文件大小: {file_info['file_size']}"
                                if file_info.get("token_usage") is not None:
                                    line += f" | Token: {file_info['token_usage']}"
                                if file_info.get("is_image"):
                                    line += f" | 图片: {file_info.get('width') or '未知'}x{file_info.get('height') or '未知'}"
                                f.write(f"{indent()}{line}\n")
                                if file_info.get("export_path"):
                                    f.write(f"{indent()}路径: {file_info['export_path']}\n")
                            indent_level -= 1
                            f.write(f"{indent()}]\n\n")

                        case "REQUEST" | "RESPONSE":  #用户/AI的普通消息
                            f.write(f"{quoted(fragment.get('content') or '')}\n")

                        case "TOOL_SEARCH":  #AI的搜索过程，v3把搜索词单独放在 queries 里
                            if not config.display_items.is_AI_search:
                                continue
                            f.write(f"{indent()}搜索资料: \n")
                            indent_level += 1
                            for query in fragment.get("queries") or []:
                                f.write(f"{indent()}搜索词: {query}\n")
                            for found_info in fragment.get("results") or []:
                                if found_info.get("title") and found_info.get("url"):
                                    f.write(f"{indent()}{found_info['title']}: {found_info['url']}\n")
                                    if found_info.get("site_name"):
                                        f.write(f"{indent()}站点: {found_info['site_name']}\n")
                            indent_level -= 1
                            f.write(f"\n")

                        case "TOOL_OPEN":  #AI打开的网页
                            if not config.display_items.is_AI_open:
                                continue
                            f.write(f"{indent()}打开网页: {fragment.get('title') or '未知'} | {fragment.get('url') or '未知'}\n")
                            indent_level += 1
                            if fragment.get("site_name"):
                                f.write(f"{indent()}站点: {fragment['site_name']}\n")
                            if fragment.get("published_at"):
                                f.write(f"{indent()}发布时间: {fragment['published_at']}\n")
                            if fragment.get("snippet"):
                                f.write(f"{indent()}摘要: {quoted(fragment['snippet'])}\n")
                            indent_level -= 1
                            f.write(f"\n")

                        case "READ_LINK":  #AI读取过的网页
                            if not config.display_items.is_AI_open:
                                continue
                            f.write(f"{indent()}读取网页: \n")
                            indent_level += 1
                            for found_info in fragment.get("results") or []:
                                if found_info.get("title") and found_info.get("url"):
                                    f.write(f"{indent()}{found_info['title']}: {found_info['url']}\n")
                            indent_level -= 1
                            f.write(f"\n")

                        case "TOOL_IMAGE_SEARCH":  #AI的图片搜索
                            if not config.display_items.is_AI_image_search:
                                continue
                            f.write(f"{indent()}图片搜索: \n")
                            indent_level += 1
                            for found_info in fragment.get("results") or []:
                                if found_info.get("title") and found_info.get("url"):
                                    f.write(f"{indent()}{found_info['title']}: {found_info['url']}\n")
                            indent_level -= 1
                            f.write(f"\n")

                        case "TOOL_FIND":  #AI在网页内查找
                            if not config.display_items.is_AI_find:
                                continue
                            f.write(f"{indent()}网页内查找: {fragment.get('pattern') or '未知'}\n\n")

                        case "CONTENT_RISK":  #内容风险提示
                            if not config.display_items.is_AI_risk:
                                continue
                            f.write(f"{indent()}[内容提示({fragment.get('style') or '未知'}): {fragment.get('content') or ''}]\n\n")

                        case _:  #未识别的片段类型
                            f.write(f"{indent()}[未识别的片段: {fragment.get('type')}]\n")
                indent_level -= 1
                f.write(f"\n")

        exp_path = Path(config.exp_path) / config.file_name
        if config.merge_sessions:  #合并会话, 即所有会话放在一个文件里
            if exp_path.with_suffix(f'.{config.file_suffix}').is_file() and not config.agree_replace_file:
                raise RuntimeError(f"文件夹已存在且未获得覆盖授权: {exp_path}")

            with open(Path(config.exp_path) / f"{config.file_name}.{config.file_suffix}",
                      "w", encoding="utf-8") as f:
                for session in ExpKit.precheck(sessions, zip_version, signals):
                    if len(sessions) > 1:
                        f.write(f"\n\n\n{indent()}会话 {session.title}: \n\n\n")
                        indent_level += 1
                    if zip_version == "v3":
                        export_session_v3(f=f, session=session.model_dump())
                    else:
                        export_session_old(f=f, session=session)
                    indent_level = 0

        else:  #不合并会话，即每个会话为一个文件
            if exp_path.is_dir():  #如果文件夹已存在则进行删除
                if not config.agree_replace_file:
                    raise RuntimeError(f"文件夹已存在且未获得覆盖授权: {exp_path}")
                shutil.rmtree(exp_path)

            exp_path.mkdir(parents=True, exist_ok=True)
            for session in ExpKit.precheck(sessions, zip_version, signals):
                file_title = re.sub(r'[\\/*?:"<>|]', '_', session.title)
                file_name = f"{config.file_name}[{file_title}].{config.file_suffix}"
                with open(exp_path / file_name, "w", encoding="utf-8") as f:
                    if zip_version == "v3":
                        export_session_v3(f=f, session=session.model_dump())
                    else:
                        export_session_old(f=f, session=session)
                    indent_level = 0
        signals.exp_finished.emit()
