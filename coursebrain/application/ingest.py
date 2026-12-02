"""用例 1：资料入库（主线 1）。真实解析 → 脱敏 → SHA256 去重 → 落库。"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..core.models import Material
from ..infrastructure.database import Database
from ..infrastructure.parser import parse_file


@dataclass
class IngestResult:
    ok: bool
    material: Material | None
    page_count: int
    ddl_count: int
    masked_count: int
    error: str = ""
    duplicated: bool = False


class IngestUseCase:
    def __init__(self, db: Database):
        self.db = db

    def execute(self, user_id: int, file_path: str) -> IngestResult:
        path = Path(file_path)
        parsed = parse_file(path)
        if not parsed.ok:
            return IngestResult(False, None, 0, 0, 0, parsed.error)

        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        dup = self.db.find_by_hash(user_id, sha)
        if dup is not None:
            mat = next((m for m in self.db.materials_of(user_id) if m.material_id == dup), None)
            # 去重命中也要返回原资料的真实统计，不能显示 0
            ddl_count = sum(1 for p in self.db.pages_of(user_id, dup) if p.is_ddl)
            return IngestResult(True, mat, mat.page_count if mat else 0, ddl_count, 0,
                                "相同文件已存在，未重复入库", duplicated=True)

        mid = self.db.add_material(user_id, path.name, path.suffix.lower(),
                                   path.stat().st_size, parsed.pages, sha)
        mat = next(m for m in self.db.materials_of(user_id) if m.material_id == mid)
        return IngestResult(True, mat, len(parsed.pages),
                            sum(1 for p in parsed.pages if p.is_ddl), parsed.masked_count)
