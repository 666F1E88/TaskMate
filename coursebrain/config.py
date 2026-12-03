"""统一配置：路径、模型、阈值、运行模式。

单一事实来源。所有模块从这里读配置，禁止在别处硬编码路径或模型名。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv() -> None:
    """极简 .env 加载器（纯标准库）。只在环境变量未设置时填入，不覆盖外部配置。"""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("COURSE_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class Settings:
    """不可变配置对象，避免运行中被意外修改。"""

    course_db: str
    todo_db: str
    base_url: str
    api_key: str
    model: str
    top_k: int
    min_score: float
    min_term_cover: float
    max_file_mb: int
    history_turns: int
    no_hit_message: str
    use_mock: bool
    demo_mode: bool

    @property
    def mode_label(self) -> str:
        """当前运行方式。"""
        if self.demo_mode:
            return "本地检索"
        return f"已接入模型（{self.model}）"


def load_settings() -> Settings:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    mock_flag = os.environ.get("USE_MOCK_LLM", "").strip().lower()
    if mock_flag in ("1", "true", "yes"):
        use_mock = True
    else:
        # 没有 key 时只能用本地检索与抽取，不调用模型。
        use_mock = not bool(api_key)

    return Settings(
        course_db=os.environ.get("COURSE_DB_PATH", str(DATA_DIR / "course_brain.db")),
        todo_db=os.environ.get("TODO_DB_PATH", str(DATA_DIR / "todos.db")),
        base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        api_key=api_key,
        model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        top_k=int(os.environ.get("TOP_K", "4")),
        min_score=float(os.environ.get("MIN_SCORE", "0.6")),
        min_term_cover=float(os.environ.get("MIN_TERM_COVER", "0.25")),
        max_file_mb=int(os.environ.get("MAX_FILE_MB", "10")),
        history_turns=int(os.environ.get("HISTORY_TURNS", "20")),
        no_hit_message="资料里没提到这个",
        use_mock=use_mock,
        demo_mode=use_mock,
    )


settings = load_settings()

# 运行时可调参数的白名单：后台「系统配置」只允许改这几项。
RUNTIME_KEYS = {
    "min_score": float,
    "min_term_cover": float,
    "top_k": int,
    "max_file_mb": int,
    "model": str,
}


def update_runtime(**overrides) -> None:
    """原地更新全局 settings（冻结 dataclass 用 object.__setattr__ 绕过）。

    各模块都是 `from ..config import settings` 持有同一对象并在调用时读属性，
    所以原地改立即全站生效，不用重启。
    """
    for key, value in overrides.items():
        if key in RUNTIME_KEYS and hasattr(settings, key):
            object.__setattr__(settings, key, RUNTIME_KEYS[key](value))


def apply_db_overrides(db) -> None:
    """启动时把 admin_config 里保存的运行参数覆盖到 settings。"""
    for key, cast in RUNTIME_KEYS.items():
        raw = db.get_config(f"runtime_{key}", "")
        if raw:
            try:
                update_runtime(**{key: cast(raw)})
            except (ValueError, TypeError):
                pass
