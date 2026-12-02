# DS Chat Parser

将从 DeepSeek 官方网页导出的会话文件解析为清晰易读的文本文件。

## 📌 项目简介

DS Chat Parser 是一款图形化桌面工具，用于解析 DeepSeek 官方导出的 JSON 格式会话记录，并将其转换为结构清晰、易于阅读的文本文件。适用于聊天记录备份、分享、打印或迁移至其他 AI 对话场景。

## ✨ 主要功能

- **灵活导出策略**：支持将会话合并为单个文件，或每个会话单独导出为一个文件
- **自定义导出内容**：可选择是否包含 AI 思考链、AI 搜索资料、用户引用文件、消息时间戳等
- **自定义缩进风格**：支持无缩进、双空格、加号、减号等多种缩进方式
- **自定义发言人代称**：可将 "User" / "AI" 替换为自定义名称
- **图形化界面**：基于 PySide6 构建，操作直观，无需命令行

## 🖼️ 效果预览
<img width="561" height="757" alt="屏幕截图 2026-12-02 161035" src="https://github.com/user-attachments/assets/a6b99091-27ca-4b1c-9330-bc54883cb19f" />

你可以在 Release 页面下载后直接运行体验。
## 📦 下载与使用

### 获取程序

请前往 [Releases](https://github.com/Polaris-light/DS_Chat_Parser/releases) 页面下载最新版本：
- 推荐下载 `ds_chat_parser_v1.0.0.zip`，解压后双击 `ds_chat_parser.exe` 即可运行
- 压缩包内附 `使用说明.txt`，首次使用时建议阅读

### 使用步骤

1. 双击 ds_chat_parser.exe 启动程序
2. 在窗口虚线框内拖入或点击导入 DeepSeek 导出的 zip压缩包(无需解压)
3. 选择对应的文件版本(2026/11/13之前的选旧版，之后的选新版)
4. 勾选需要导出的会话，并选择保存路径
5. 按需调整配置（包含内容、发言人代称等）
6. 点击“导出”按钮，程序自动处理

### 如何获取 聊天记录压缩包？
1. 打开deepseek官方手机端或网页端
2. 打开边栏 → 点击左下角"..." → 系统设置 → 数据管理 
3. 点击"导出所有历史对话" → 导出（或重新导出）
4. 点击"下载"获取 zip 文件

## 🛠️ 从源码构建（可选）

如果你希望自行构建或二次开发，请确保已安装 Python 3.13.14+ 和 Poetry/pip，然后执行：

```bash
# 克隆仓库
git clone https://github.com/Polaris-light/DS_Chat_Parser.git
cd DS_Chat_Parser

# 安装依赖（推荐使用虚拟环境）
pip install -r requirements.txt

# 运行程序
python main.py
