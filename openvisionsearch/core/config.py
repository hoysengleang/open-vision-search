from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from openvisionsearch import __version__
from openvisionsearch.core.constants import (
    MIME_TYPE_TO_EXTENSION,
    SUPPORTED_DISTANCE_METRICS,
    SUPPORTED_IMAGE_FRAMINGS,
)

#: Holds the bundled example catalogue, as ``catalogue/``.
DEMO_ROOT = Path(__file__).resolve().parent.parent / "demo"

#: Engines that can serve the /v1 API. "qdrant" is accepted so existing
#: deployments keep booting, but its /v1 adapter is not built yet.
SUPPORTED_SEARCH_ENGINES = frozenset({"native", "qdrant"})
MIN_BOOTSTRAP_KEY_LENGTH = 16


class Settings(BaseSettings):
    """Environment-driven application settings.

    Every field is read once at startup and cached by :func:`get_settings`.
    """

    app_name: str = Field(default="OpenVisionSearch", alias="APP_NAME")
    app_version: str = Field(default=__version__, alias="APP_VERSION")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT", ge=1, le=65535)
    api_prefix: str = Field(default="", alias="API_PREFIX")
    app_data_dir: Path = Field(default=Path("data"), alias="APP_DATA_DIR")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_json: bool = Field(default=True, alias="LOG_JSON")

    api_key: Optional[str] = Field(default=None, alias="API_KEY")
    # /v1 keys live in SQLite and belong to one tenant each. These two are the
    # only ones read from the environment; see app/services/bootstrap_service.py.
    admin_api_key: Optional[str] = Field(default=None, alias="ADMIN_API_KEY")
    demo_api_key: Optional[str] = Field(default=None, alias="DEMO_API_KEY")
    demo_source_path: str = Field(default="catalogue", alias="DEMO_SOURCE_PATH")
    cors_allow_origins: list[str] = Field(
        default_factory=lambda: ["*"],
        alias="CORS_ALLOW_ORIGINS",
    )

    # Serves the /v1 product API. The legacy /collections API always uses
    # Qdrant at QDRANT_URL, whatever this says.
    search_engine: str = Field(default="native", alias="SEARCH_ENGINE")
    qdrant_url: str = Field(default="http://qdrant:6333", alias="QDRANT_URL")
    qdrant_api_key: Optional[str] = Field(default=None, alias="QDRANT_API_KEY")
    collection_metadata_path: Path = Field(
        default=Path("data/collections.json"),
        alias="COLLECTION_METADATA_PATH",
    )

    default_embedding_provider: str = Field(
        default="openclip",
        alias="DEFAULT_EMBEDDING_PROVIDER",
    )
    default_model_name: str = Field(default="ViT-B-32", alias="DEFAULT_MODEL_NAME")
    default_model_pretrained: str = Field(
        default="laion2b_s34b_b79k",
        alias="DEFAULT_MODEL_PRETRAINED",
    )
    default_vector_size: int = Field(
        default=512,
        alias="DEFAULT_VECTOR_SIZE",
        ge=1,
    )
    default_distance: str = Field(default="cosine", alias="DEFAULT_DISTANCE")
    # "crop" is the stock CLIP centre crop; "pad" letterboxes the whole frame.
    # On synthetic shapes pad never lost, but on 28 real product photos crop
    # put the right product type first 82% of the time against pad's 64%
    # (benchmarks/product_relevance.py), so crop is the default.
    image_framing: str = Field(default="crop", alias="IMAGE_FRAMING")
    # Views averaged per image. 1 is fastest; 3 buys accuracy for ~2x the work.
    embed_views: int = Field(default=1, alias="EMBED_VIEWS", ge=1, le=3)
    embed_batch_size: int = Field(
        default=16,
        alias="EMBED_BATCH_SIZE",
        ge=1,
        le=256,
    )
    warmup_model_on_startup: bool = Field(
        default=False,
        alias="WARMUP_MODEL_ON_STARTUP",
    )

    # Read only when a collection uses the "onnx" provider. Build the files
    # with scripts/export_onnx.py. The text encoder is optional: without it
    # the provider serves image search only and refuses text queries.
    onnx_image_model_path: Optional[str] = Field(
        default=None,
        alias="ONNX_IMAGE_MODEL_PATH",
    )
    onnx_text_model_path: Optional[str] = Field(
        default=None,
        alias="ONNX_TEXT_MODEL_PATH",
    )
    onnx_tokenizer_path: Optional[str] = Field(
        default=None,
        alias="ONNX_TOKENIZER_PATH",
    )

    # Detection only crops the query image, so it can be switched on without
    # reindexing.
    detector_provider: str = Field(default="none", alias="DETECTOR_PROVIDER")
    detector_model_path: Optional[str] = Field(
        default=None,
        alias="DETECTOR_MODEL_PATH",
    )
    detector_tokenizer_path: Optional[str] = Field(
        default=None,
        alias="DETECTOR_TOKENIZER_PATH",
    )
    # Fallback when the caller does not say what to look for. OWL-ViT matches
    # prompts against CLIP text embeddings, so caption-like prompts work best:
    # on one cluttered photo "a photo of an object" scored 0.16, "an object"
    # found nothing, and "a handbag" scored 0.73.
    detector_prompts: list[str] = Field(
        default_factory=lambda: ["a photo of an object"],
        alias="DETECTOR_PROMPTS",
    )
    # Low, because generic prompts score low. Raise it if you see regions that
    # are not really there.
    detector_min_score: float = Field(
        default=0.05,
        alias="DETECTOR_MIN_SCORE",
        ge=0.0,
        le=1.0,
    )
    # Keep at 1 for single-product search. Extra regions can only raise scores:
    # with a bag next to a laptop, a weak second region (0.09) cut the bag's
    # lead over the laptop from 0.257 to 0.073.
    max_query_regions: int = Field(
        default=1,
        alias="MAX_QUERY_REGIONS",
        ge=1,
        le=10,
    )

    allowed_image_root: Path = Field(
        default=Path("/data/images"),
        alias="ALLOWED_IMAGE_ROOT",
    )
    # Catalogue sources (manifest folders) must live under this directory. The
    # default is the demo catalogue that ships inside the package.
    source_root: Path = Field(default=DEMO_ROOT, alias="SOURCE_ROOT")
    max_image_size_mb: int = Field(default=20, alias="MAX_IMAGE_SIZE_MB", ge=1)
    max_request_body_mb: int = Field(
        default=25,
        alias="MAX_REQUEST_BODY_MB",
        ge=1,
    )
    max_image_pixels: int = Field(
        default=40_000_000,
        alias="MAX_IMAGE_PIXELS",
        ge=1,
        description="Decoded width x height ceiling, guarding decompression bombs.",
    )
    allowed_image_types: list[str] = Field(
        default_factory=lambda: ["image/jpeg", "image/png", "image/webp"],
        alias="ALLOWED_IMAGE_TYPES",
    )
    url_download_timeout_seconds: int = Field(
        default=10,
        alias="URL_DOWNLOAD_TIMEOUT_SECONDS",
        ge=1,
    )
    max_redirects: int = Field(default=3, alias="MAX_REDIRECTS", ge=0, le=10)
    allow_private_urls: bool = Field(default=False, alias="ALLOW_PRIVATE_URLS")

    default_top_k: int = Field(default=10, alias="DEFAULT_TOP_K", ge=1)
    max_top_k: int = Field(default=100, alias="MAX_TOP_K", ge=1)
    # /v1 adds this many times the similarity between the photo and "a photo of
    # <product title>" to the visual score. 0 turns it off. On the relevance set
    # it raised top-1 accuracy from 0.82 to 0.89; gains flattened above 0.5.
    text_match_weight: float = Field(
        default=0.5,
        alias="TEXT_MATCH_WEIGHT",
        ge=0.0,
        le=2.0,
    )
    # Fetch more candidates than top_k because results are collapsed afterwards:
    # several regions can hit the same image, and a product has several images.
    search_candidate_multiplier: int = Field(
        default=4,
        alias="SEARCH_CANDIDATE_MULTIPLIER",
        ge=1,
        le=20,
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @property
    def allowed_image_extensions(self) -> frozenset:
        """Canonical file extensions derived from ``ALLOWED_IMAGE_TYPES``."""
        return frozenset(
            MIME_TYPE_TO_EXTENSION[mime_type]
            for mime_type in self.allowed_image_types
            if mime_type in MIME_TYPE_TO_EXTENSION
        )

    @property
    def database_path(self) -> Path:
        """SQLite lives under the data directory unless overridden."""
        return self.app_data_dir / "app.db"

    @property
    def max_image_size_bytes(self) -> int:
        return self.max_image_size_mb * 1024 * 1024

    @property
    def max_request_body_bytes(self) -> int:
        return self.max_request_body_mb * 1024 * 1024

    @field_validator(
        "api_key",
        "admin_api_key",
        "demo_api_key",
        "qdrant_api_key",
        "onnx_image_model_path",
        "onnx_text_model_path",
        "onnx_tokenizer_path",
        "detector_model_path",
        "detector_tokenizer_path",
        mode="before",
    )
    @classmethod
    def empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("image_framing")
    @classmethod
    def validate_image_framing(cls, value: str) -> str:
        if value not in SUPPORTED_IMAGE_FRAMINGS:
            raise ValueError(
                "IMAGE_FRAMING must be one of: "
                f"{', '.join(sorted(SUPPORTED_IMAGE_FRAMINGS))}"
            )
        return value

    @field_validator("search_engine")
    @classmethod
    def validate_search_engine(cls, value: str) -> str:
        if value not in SUPPORTED_SEARCH_ENGINES:
            raise ValueError(
                "SEARCH_ENGINE must be one of: "
                f"{', '.join(sorted(SUPPORTED_SEARCH_ENGINES))}"
            )
        return value

    @field_validator("admin_api_key", "demo_api_key")
    @classmethod
    def validate_bootstrap_key_length(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and len(value.strip()) < MIN_BOOTSTRAP_KEY_LENGTH:
            raise ValueError(
                f"API keys set in the environment need at least "
                f"{MIN_BOOTSTRAP_KEY_LENGTH} characters"
            )
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def refuse_demo_in_production(self) -> "Settings":
        # The demo key is documented in the README, so it is public knowledge.
        if self.demo_api_key and self.app_env == "production":
            raise ValueError(
                "DEMO_API_KEY is for local trials and is refused when "
                "APP_ENV=production; create tenants with ADMIN_API_KEY instead"
            )
        return self

    @field_validator(
        "app_env",
        "default_embedding_provider",
        "detector_provider",
        "default_distance",
        "search_engine",
        "image_framing",
        mode="before",
    )
    @classmethod
    def normalize_lowercase_strings(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("allowed_image_types")
    @classmethod
    def normalize_allowed_image_types(cls, value: list) -> list:
        normalized = sorted(
            {image_type.strip().lower() for image_type in value if image_type}
        )
        unsupported = [
            image_type
            for image_type in normalized
            if image_type not in MIME_TYPE_TO_EXTENSION
        ]
        if unsupported:
            supported = ", ".join(sorted(MIME_TYPE_TO_EXTENSION))
            raise ValueError(
                f"ALLOWED_IMAGE_TYPES contains unsupported types: "
                f"{', '.join(unsupported)}. Supported types are: {supported}"
            )
        if not normalized:
            raise ValueError("ALLOWED_IMAGE_TYPES must contain at least one MIME type")
        return normalized

    @field_validator("cors_allow_origins")
    @classmethod
    def normalize_cors_origins(cls, value: list) -> list:
        return [origin.strip() for origin in value if origin and origin.strip()]

    @field_validator("default_distance")
    @classmethod
    def validate_default_distance(cls, value: str) -> str:
        if value not in SUPPORTED_DISTANCE_METRICS:
            raise ValueError(
                "DEFAULT_DISTANCE must be one of: "
                f"{', '.join(sorted(SUPPORTED_DISTANCE_METRICS))}"
            )
        return value

    @model_validator(mode="after")
    def validate_search_limits(self) -> "Settings":
        if self.default_top_k > self.max_top_k:
            raise ValueError("DEFAULT_TOP_K must be less than or equal to MAX_TOP_K")
        return self

    @model_validator(mode="after")
    def validate_onnx_paths(self) -> "Settings":
        """A misconfigured default provider should fail at boot, not at search."""
        if self.default_embedding_provider == "onnx" and not self.onnx_image_model_path:
            raise ValueError(
                "DEFAULT_EMBEDDING_PROVIDER=onnx requires ONNX_IMAGE_MODEL_PATH; "
                "export one with scripts/export_onnx.py"
            )
        if self.onnx_text_model_path and not self.onnx_tokenizer_path:
            raise ValueError(
                "ONNX_TEXT_MODEL_PATH requires ONNX_TOKENIZER_PATH; the text "
                "encoder cannot run without the tokenizer it was exported with"
            )
        return self

    @property
    def detection_enabled(self) -> bool:
        """Whether a caller may ask the server to find the objects itself."""
        return self.detector_provider != "none"

    @model_validator(mode="after")
    def validate_detector_paths(self) -> "Settings":
        """A detector named but not supplied should fail at boot, not at search."""
        if self.detection_enabled and not (
            self.detector_model_path and self.detector_tokenizer_path
        ):
            raise ValueError(
                "DETECTOR_PROVIDER needs DETECTOR_MODEL_PATH and "
                "DETECTOR_TOKENIZER_PATH; export them with "
                "scripts/export_detector_onnx.py, or set DETECTOR_PROVIDER=none"
            )
        if not self.detector_prompts:
            raise ValueError(
                "DETECTOR_PROMPTS must name at least one thing to look for; an "
                "open-vocabulary detector has no class list of its own"
            )
        return self

    @model_validator(mode="after")
    def validate_body_limit(self) -> "Settings":
        # A body cap below the image cap would reject uploads the image rules
        # accept, which is impossible to debug from the outside.
        if self.max_request_body_mb < self.max_image_size_mb:
            raise ValueError(
                "MAX_REQUEST_BODY_MB must be greater than or equal to MAX_IMAGE_SIZE_MB"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
