"""CourseBrain —— TaskMate 课程资料第二大脑。

分层：
    core/           领域模型与端口（不依赖任何外部库）
    infrastructure/ 技术实现（数据库、解析、检索、LLM 客户端）
    application/    业务用例（入库、问答、卡片、DDL）
    agent/          大模型决策层（Function Calling）
    mcp/            MCP 工具暴露
    ui/             Streamlit 表现层
"""

__version__ = "0.1.0"
