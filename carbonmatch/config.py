"""Central configuration for CarbonMatchAI (Section 9.10).

All thresholds, model choices, generic material names, and source endpoints
live here and are overridable by environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def _env_float(name: str, default: float) -> float:
    val = os.getenv(name)
    return float(val) if val is not None else default


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    return int(val) if val is not None else default


@dataclass
class Config:
    # Environment mode: "dev" forces local SQLite & local uploads; "prod" uses configured remote services
    app_env: str = field(
        default_factory=lambda: os.getenv("APP_ENV", "dev").strip().lower() or "dev"
    )

    @property
    def is_dev(self) -> bool:
        return self.app_env in {"dev", "development", "local"}

    # Model settings (Section 8.2)
    model_interpret: str = field(
        default_factory=lambda: os.getenv("CARBONMATCH_MODEL_INTERPRET", "claude-haiku-5-5")
    )
    model_match: str = field(
        default_factory=lambda: os.getenv("CARBONMATCH_MODEL_MATCH", "claude-sonnet-5-5")
    )
    model_infer: str = field(
        default_factory=lambda: os.getenv("CARBONMATCH_MODEL_INFER", "claude-opus-5-5")
    )
    model_verify: str = field(
        default_factory=lambda: os.getenv("CARBONMATCH_MODEL_VERIFY", "claude-haiku-5-5")
    )

    # Budgets & control rules (Section 5.7, Table 15)
    max_turns_per_agent: int = field(
        default_factory=lambda: _env_int("CARBONMATCH_MAX_TURNS", 8)
    )
    max_project_tokens: int = field(
        default_factory=lambda: _env_int("CARBONMATCH_MAX_PROJECT_TOKENS", 500_000)
    )
    max_consecutive_tool_failures: int = field(
        default_factory=lambda: _env_int("CARBONMATCH_MAX_TOOL_FAILURES", 2)
    )
    confidence_threshold: float = field(
        default_factory=lambda: _env_float("CARBONMATCH_CONFIDENCE_THRESHOLD", 0.70)
    )
    interpretation_confidence_threshold: float = field(
        default_factory=lambda: _env_float("CARBONMATCH_INTERPRET_CONFIDENCE", 0.65)
    )

    # Intake limits (Section 6.1)
    max_ifc_size_mb: int = field(
        default_factory=lambda: _env_int("CARBONMATCH_MAX_IFC_MB", 500)
    )

    # Generic material names treated as missing (Section 6.8)
    generic_material_names: tuple[str, ...] = (
        "default",
        "finish",
        "material",
        "generic",
        "none",
        "unknown",
        "tbd",
        "<unnamed>",
    )

    # Required life cycle modules (Section 3.1)
    default_modules_required: tuple[str, ...] = ("A1", "A2", "A3")

    # Paths
    prompts_dir: Path = field(default_factory=lambda: BASE_DIR / "docs" / "prompts")
    fixtures_dir: Path = field(default_factory=lambda: BASE_DIR / "tests" / "fixtures")
    db_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("CARBONMATCH_DB_PATH", str(BASE_DIR / "data" / "carbonmatch.db"))
        )
    )
    local_uploads_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("CARBONMATCH_UPLOADS_DIR", str(BASE_DIR / "data" / "uploads"))
        )
    )
    epd_index_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("CARBONMATCH_EPD_CORPUS", str(BASE_DIR / "data" / "epd-index.json"))
        )
    )

    # S3-compatible object storage for uploaded IFC files
    s3_endpoint_url: str = field(
        default_factory=lambda: os.getenv("S3_ENDPOINT_URL", "").strip()
    )
    s3_region: str = field(
        default_factory=lambda: os.getenv("S3_REGION", "auto").strip() or "auto"
    )
    s3_bucket_name: str = field(
        default_factory=lambda: os.getenv("S3_BUCKET_NAME", "").strip()
    )
    s3_access_key_id: str = field(
        default_factory=lambda: os.getenv("S3_BUCKET_ACCESS_KEY_ID", "").strip()
    )
    s3_secret_access_key: str = field(
        default_factory=lambda: os.getenv("S3_BUCKET_SECRET_KEY", "").strip()
    )

    @property
    def s3_enabled(self) -> bool:
        if self.is_dev:
            return False
        return bool(
            self.s3_endpoint_url
            and self.s3_bucket_name
            and self.s3_access_key_id
            and self.s3_secret_access_key
        )

    # Cloud MySQL storage (optional; falls back to SQLite when unset)
    db_url: str = field(
        default_factory=lambda: (
            os.getenv("DATABASE_URL")
            or os.getenv("MYSQL_URL")
            or os.getenv("MYSQL_PUBLIC_URL")
            or ""
        ).strip()
    )
    db_host: str = field(
        default_factory=lambda: (
            os.getenv("DB_HOST") or os.getenv("MYSQLHOST") or ""
        ).strip()
    )
    db_port: int = field(
        default_factory=lambda: _env_int(
            "DB_PORT", _env_int("MYSQLPORT", 3306)
        )
    )
    db_name: str = field(
        default_factory=lambda: (
            os.getenv("DB_NAME") or os.getenv("MYSQLDATABASE") or "railway"
        ).strip()
    )
    db_username: str = field(
        default_factory=lambda: (
            os.getenv("DB_USERNAME") or os.getenv("MYSQLUSER") or ""
        ).strip()
    )
    db_password: str = field(
        default_factory=lambda: (
            os.getenv("DB_PASSWORD") or os.getenv("MYSQLPASSWORD") or ""
        ).strip()
    )

    @property
    def mysql_enabled(self) -> bool:
        if self.is_dev:
            return False
        if self.db_url and self.db_url.lower().startswith("mysql"):
            return True
        return bool(self.db_host and self.db_username and self.db_password)

    def model_for(self, agent_name: str) -> str:
        mapping = {
            "interpret": self.model_interpret,
            "match": self.model_match,
            "infer": self.model_infer,
            "verify": self.model_verify,
        }
        return mapping.get(agent_name, self.model_interpret)


cfg = Config()
