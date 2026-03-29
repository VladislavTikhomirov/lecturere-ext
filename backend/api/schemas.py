from pydantic import BaseModel, Field, validator
from typing import List, Dict, Any, Optional
from enum import Enum

# Request Models
class FeatureFlags(BaseModel):
    enable_semantic_cache: bool = False
    enable_multi_hop: bool = False

class QueryRequest(BaseModel):
    text: str
    parameters: Optional[Dict[str, Any]] = None
    context: Optional[Dict[str, Any]] = None
    features: FeatureFlags = Field(default_factory=FeatureFlags)
    photo_ids: Optional[List[int]] = None

class IngestionRequest(BaseModel):
    documents: List[Dict[str, Any]]
    metadata: Optional[Dict[str, Any]] = None

class FeedbackRequest(BaseModel):
    query_text: str
    response_text: str
    rating: int
    comment: Optional[str] = None
    correction: Optional[str] = None

class BatchProcessingRequest(BaseModel):
    requests: List[Any]

class SearchParameters(BaseModel):
    top_k: int = 10
    filters: Optional[Dict[str, Any]] = None

class Subject(BaseModel):
    name: str

class ChatMessage(BaseModel):
    sender: str
    message: str

# Response Models
class UnifiedResponse(BaseModel):
    data: Any
    metadata: Dict[str, Any] = Field(default_factory=dict)
    errors: List[Dict[str, Any]] = Field(default_factory=list)

class StreamingResponseChunk(BaseModel):
    chunk: str
    is_final: bool = False

class ErrorResponse(BaseModel):
    code: int
    message: str
    details: Optional[str] = None

class PaginationMetadata(BaseModel):
    total_items: int
    total_pages: int
    current_page: int
    page_size: int

class HealthStatusResponse(BaseModel):
    status: str
    dependencies: Dict[str, str]

# Internal Models
class Document(BaseModel):
    id: str
    content: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    embeddings: Optional[List[float]] = None

class Entity(BaseModel):
    id: str
    name: str
    type: str
    properties: Dict[str, Any] = Field(default_factory=dict)

class Relationship(BaseModel):
    source: str
    target: str
    type: str
    weight: float = 1.0

class QueryContext(BaseModel):
    history: List[QueryRequest] = Field(default_factory=list)
    user_id: Optional[str] = None
    session_id: Optional[str] = None

class Feedback(BaseModel):
    query_id: str
    response_id: str
    rating: int
    comment: Optional[str] = None

# Enum Definitions
class QueryType(str, Enum):
    FACTUAL = "FACTUAL"
    EXPLORATORY = "EXPLORATORY"
    ANALYTICAL = "ANALYTICAL"

class ResponseFormat(str, Enum):
    TEXT = "TEXT"
    JSON = "JSON"
    STREAM = "STREAM"

class FeedbackType(str, Enum):
    EXPLICIT = "EXPLICIT"
    IMPLICIT = "IMPLICIT"

class ConfidenceLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"

class ContentCategory(str, Enum):
    GENERAL = "GENERAL"
    TECHNICAL = "TECHNICAL"
    FINANCIAL = "FINANCIAL"

# Configuration Models
class PipelineConfig(BaseModel):
    name: str
    version: str
    steps: List[Dict[str, Any]]

class ModelSettings(BaseModel):
    embedding_model: str
    generation_model: str
    reranking_model: Optional[str] = None

class CacheConfig(BaseModel):
    enabled: bool = True
    ttl: int = 3600

class RateLimitConfig(BaseModel):
    user_limit: int = 100
    ip_limit: int = 1000
