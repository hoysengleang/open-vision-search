"""Request and response schema package."""

from openvisionsearch.schemas.collection import (
    CollectionCreateRequest,
    CollectionModelConfig,
    CollectionResponse,
    CollectionsListResponse,
    CollectionStatsResponse,
)
from openvisionsearch.schemas.common import ErrorResponse
from openvisionsearch.schemas.image import ImageSource
from openvisionsearch.schemas.image_record import (
    ImageDeleteResponse,
    ImageListResponse,
    ImageRecordResponse,
)
from openvisionsearch.schemas.index import (
    IndexFolderRequest,
    IndexImageItem,
    IndexImagesRequest,
    IndexRequest,
    IndexResponse,
)
from openvisionsearch.schemas.search import (
    BatchSearchGroup,
    BatchSearchImagesRequest,
    BatchSearchResponse,
    HybridSearchRequest,
    SearchImagesRequest,
    SearchRequest,
    SearchResponse,
    SearchResult,
    TextSearchRequest,
)
from openvisionsearch.schemas.system import (
    HealthResponse,
    ModelMetadataResponse,
    ModelsResponse,
)

__all__ = [
    "CollectionCreateRequest",
    "CollectionsListResponse",
    "CollectionModelConfig",
    "CollectionResponse",
    "CollectionStatsResponse",
    "ErrorResponse",
    "ImageSource",
    "ImageDeleteResponse",
    "ImageListResponse",
    "ImageRecordResponse",
    "IndexFolderRequest",
    "IndexImageItem",
    "IndexImagesRequest",
    "IndexRequest",
    "IndexResponse",
    "HealthResponse",
    "ModelMetadataResponse",
    "ModelsResponse",
    "SearchRequest",
    "SearchImagesRequest",
    "BatchSearchGroup",
    "BatchSearchImagesRequest",
    "BatchSearchResponse",
    "HybridSearchRequest",
    "SearchResponse",
    "SearchResult",
    "TextSearchRequest",
]
